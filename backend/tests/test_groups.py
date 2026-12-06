"""
Run from backend: python.exe -m unittest discover -s tests -v
"""

import asyncio
import json
import sys
import unittest
from types import ModuleType
from unittest.mock import patch
from uuid import UUID
from abc import ABC

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user
from app.group_preferences import summarize_group_preferences
from app.models.db import Base, Group, GroupUserPreference, Platform, User, UserPref, group_membership


@compiles(PgUUID, "sqlite")
def sqlite_uuid_type(_type, _compiler, **_kwargs):
    # SQLite's UUID type acts numerically, while our Postgres UUIDs are interpreted like strings. So something like 001 would become 1
    return "CHAR(32)"


# Import the router without initializing or connecting to the production database
test_database = ModuleType("app.database")
test_database.Session = None # type: ignore
with patch.dict(sys.modules, {"app.database": test_database}):
    from app.routers import groups


async def get_response(app, query_string=b"", *, path="/my_groups/", method="GET", payload=None):
    """
    Simulate a request to the backend.

    Inputs:

    app: FastAPI app instance

    query_string (str): Request queries (stuff following ?)
    
    path (str): Endpoint

    method (str): Get, post, etc

    payload (str): Body of the request being sent
    """

    messages = []
    request_body = json.dumps(payload).encode() if payload is not None else b""

    async def receive():
        return {"type": "http.request", "body": request_body, "more_body": False}

    async def send(message):
        messages.append(message)

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": query_string,
            "root_path": "",
            "headers": [(b"content-type", b"application/json")] if payload is not None else [],
            "client": ("127.0.0.1", 12345),
            "server": ("test", 80),
        },
        receive,
        send,
    )
    status = next(message["status"] for message in messages if message["type"] == "http.response.start")
    body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
    return status, json.loads(body)




#Base class for group test cases
class GroupTestCase(ABC, unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(
            self.engine,
            tables=[User.__table__, Group.__table__, group_membership],
        )
        self.Session = sessionmaker(bind=self.engine)
        self.addCleanup(self.engine.dispose) #Close engine when tests are done
        self.session_patch = patch.object(groups, "Session", self.Session) #references to Session in groups router become self.Session
        self.session_patch.start()
        self.addCleanup(self.session_patch.stop) #Stop patching when tests are done

        self.user_id = UUID("00000000-0000-0000-0000-000000000001") #All requests are treated as coming from this user
        self.other_user_id = UUID("00000000-0000-0000-0000-000000000002")
        with self.Session() as session:
            user = User(id=self.user_id, name="User")
            other = User(id=self.other_user_id, name="Other")
            session.add_all([
                Group(id=30, name="Weekend", users=[user]),
                Group(id=20, name="Friends", users=[user, other]),
                Group(id=10, name="Friends", users=[user]),
                Group(id=40, name="Private", users=[other]),
            ])
            session.commit()

        self.app = FastAPI()
        self.app.include_router(groups.router)
        self.app.dependency_overrides[get_current_user] = lambda: self.user_id #Just get user_id instead of trying to fetch from JWT

    #Sends a simulated request
    def request(self, path="/my_groups/", method="GET", payload=None, query_string=b""):
        return asyncio.run(get_response(
            self.app, query_string, path=path, method=method, payload=payload,
        ))

    #Adds data for group preferences
    def _set_up_preference_data(self):
        Base.metadata.create_all(
            self.engine,
            tables=[Platform.__table__, GroupUserPreference.__table__, UserPref.__table__],
        )
        self.third_user_id = UUID(int=3)
        with self.Session() as session:
            session.add_all([
                Platform(id=1, name="PC"),
                Platform(id=2, name="Nintendo Switch"),
                User(id=self.third_user_id, name="Third Friend"),
            ])
            session.commit()


class MyGroupsTests(GroupTestCase):
    """
    Test cases for group viewing and access

    1. Ensure that the groups are returned in the same order every time

    2. Ensure that users can't access otehr users' groups

    3. Ensure that users with no groups receive an empty list

    4. Ensure that a user that hasn't been created yet has no groups

    5. Ensure that users must be authenticated to see groups
    
    """

    def test_returns_only_memberships_in_stable_name_and_id_order(self):
        status, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(body, [
            {"id": 10, "name": "Friends"},
            {"id": 20, "name": "Friends"},
            {"id": 30, "name": "Weekend"},
        ])

    def test_query_parameter_cannot_select_another_users_groups(self):
        status, body = self.request(query_string=f"user_id={self.other_user_id}".encode())
        self.assertEqual(status, 200)
        self.assertEqual([group["id"] for group in body], [10, 20, 30])

    def test_user_without_memberships_receives_empty_list(self):
        with self.Session() as session:
            session.execute(
                group_membership.delete().where(group_membership.c.user_id == self.user_id)
            )
            session.commit()
        self.assertEqual(self.request(), (200, []))

    def test_user_not_yet_created_receives_empty_list(self):
        self.app.dependency_overrides[get_current_user] = lambda: UUID(int=3)
        self.assertEqual(self.request(), (200, []))

    def test_missing_authentication_is_rejected(self):
        self.app.dependency_overrides.clear()
        status, _ = self.request()
        self.assertIn(status, (401, 403))


class GroupDetailTests(GroupTestCase):
    """
    Test cases for group details like members, preference summaries, etc.

    1. The group members are returned in the same order every time
    2. Groups that the user isn't in are treated as missing
    3. Group creation trims names with leading/following whitespace and adds the creator to the group
    4. Users can't be created with empty names or names that are too long, 
        and ensure that users can't create groups on behalf of other users
    5. Unregistered users can't create groups
    6. New member search is case-insensitive and doesn't show current members
    7. New member search query can't be too long or too short, and can't contain an invalid name
    8. 

    """

    def setUp(self):
        super().setUp()
        self._set_up_preference_data()

    def test_group_detail_has_members_in_stable_name_order(self):
        self.assertEqual(self.request("/groups/20"), (200, {
            "id": 20,
            "name": "Friends",
            "members": [
                {"id": str(self.other_user_id), "name": "Other"},
                {"id": str(self.user_id), "name": "User"},
            ],
        }))

    def test_missing_and_nonmember_groups_have_identical_responses(self):
        self.assertEqual(self.request("/groups/40"), self.request("/groups/999"))
        self.assertEqual(self.request("/groups/40")[0], 404)
        self.assertEqual(self.request("/groups/40/preferences/summary"),
                         self.request("/groups/999/preferences/summary"))
        self.assertEqual(self.request("/groups/40/preferences/summary")[0], 404)

    def test_create_trims_name_and_adds_creator(self):
        status, body = self.request("/create_group/", "POST", {"name": "  Game night  "})
        self.assertEqual(status, 200)
        self.assertEqual(body["name"], "Game night")
        detail = self.request(f"/groups/{body['id']}")[1]
        self.assertEqual(detail["members"], [{"id": str(self.user_id), "name": "User"}])

    def test_create_rejects_empty_long_and_forged_identity(self):
        for payload in [
            {"name": "   "}, {"name": ""}, {"name": "x" * 101},
            {"name": "Friends", "user_id": str(self.other_user_id)},
        ]:
            with self.subTest(payload=payload):
                self.assertEqual(self.request("/create_group/", "POST", payload)[0], 422)

    def test_unsynced_creator_is_rejected_without_creating_group(self):
        self.app.dependency_overrides[get_current_user] = lambda: UUID(int=999)
        self.assertEqual(self.request("/create_group/", "POST", {"name": "New"})[0], 404)
        with self.Session() as session:
            self.assertEqual(session.query(Group).count(), 4)

    def test_user_search_matches_display_name_and_excludes_members(self):
        status, users = self.request("/groups/20/users", query_string=b"query=tH")
        self.assertEqual(status, 200)
        self.assertEqual(users, [{"id": str(self.third_user_id), "name": "Third Friend"}])

    def test_search_bounds_and_wildcards(self):
        for query in [b"query=a", b"query=++", b"query=" + b"x" * 101]:
            with self.subTest(query=query):
                self.assertEqual(self.request("/groups/20/users", query_string=query)[0], 422)
        self.assertEqual(self.request("/groups/20/users", query_string=b"query=%25%25"), (200, []))
        with self.Session() as session:
            session.add_all([User(id=UUID(int=i + 100), name=f"Player {i:02}") for i in range(25)])
            session.commit()
        status, users = self.request("/groups/20/users", query_string=b"query=Player")
        self.assertEqual(status, 200)
        self.assertEqual(len(users), 20)
        self.assertEqual(users[0]["name"], "Player 00")

    





if __name__ == "__main__":
    unittest.main()
