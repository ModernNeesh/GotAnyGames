"""
Run from backend: python.exe -m unittest discover -s tests -v
"""

import asyncio
import sys
import unittest
from types import ModuleType
from unittest.mock import patch
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user
from app.models.db import (
    Base, Game, Group, GroupUserPreference, MultiplayerMode, Platform, User,
    UserRating,
)
from app.models.schemas import FullGameData
from test_groups import get_response  # Also runs the UUID compiler change from test_groups.

# Import the router without initializing or connecting to the production database
test_database = ModuleType("app.database")
test_database.Session = None
with patch.dict(sys.modules, {"app.database": test_database}):
    from app import main
    from app.routers import recs


class RecommendationTestCase(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.addCleanup(self.engine.dispose)
        self.Session = sessionmaker(bind=self.engine)
        self.user_id, self.friend_id, self.outsider_id = [UUID(int=i) for i in (1, 2, 3)]
        with self.Session() as session:
            member = User(id=self.user_id, name="Member")
            friend = User(id=self.friend_id, name="Friend")
            outsider = User(id=self.outsider_id, name="Outsider")
            session.add_all([
                Group(id=10, name="Friends", users=[member, friend]),
                Group(id=20, name="Private", users=[outsider]),
                Group(id=30, name="Empty"),
                Group(id=40, name="Solo", users=[member]),
                *[Platform(id=i, name=f"Platform {i}") for i in range(1, 6)],
            ])
            session.commit()

    #Add preferences to database given row data of these preferences
    def preferences(self, *rows, group_id=10):
        with self.Session() as session:
            session.add_all([
                GroupUserPreference(
                    group_id=group_id, user_id=user_id, platform_id=platform_id,
                    online=online, offline=offline,
                )
                for user_id, platform_id, online, offline in rows
            ])
            session.commit()

    #Create a game with specified game_id, platforms, and modes.
    #Also add ratings for that game for our 3 dummy users
    def game(self, game_id, *, ratings={}, platform_ids=(1,), modes=None):
        if modes is None:
            modes = [{"platform": platform_ids[0], "onlinecoopmax": 4}]
        assert all([mode["platform"] in platform_ids for mode in modes])
        with self.Session() as session:
            session.add(Game(
                id=game_id, name=f"Game {game_id}",
                platforms=[session.get(Platform, platform_id) for platform_id in platform_ids],
                multiplayer_modes=[MultiplayerMode(**{
                    "dropin": False, "campaigncoop": False, "splitscreen": False,
                    "onlinecoopmax": 0, "onlinepvpmax": 0,
                    "offlinecoopmax": 0, "offlinepvpmax": 0, **mode,
                }) for mode in modes],
            ))
            session.add_all([
                UserRating(user_id=user_id, game_id=game_id, rating=rating)
                for user_id, rating in ratings.items()
                if rating is not None
            ])
            session.commit()

    #Gets recommendations
    def recommend(self, group_id=10, num_games=1):
        with self.Session() as session:
            return recs.get_recommendations_for_group(session, group_id, num_games)


    @staticmethod
    def full_game(game_id=1, platform="Platform 1"):
        return FullGameData(
            id=game_id, name=f"Game {game_id}", total_rating=80.0,
            total_rating_count=10, summary="A multiplayer game.",
            cover_url="https://example.com/cover.jpg", dropin=False,
            campaigncoop=True, offlinecoopmax=0, offlinepvpmax=0,
            onlinecoopmax=4, onlinepvpmax=0, splitscreen=False,
            platforms=[platform], genres=["Adventure"], game_modes=["Co-operative"],
        )


#Tests only the helper function in recs.py
class RecommendationHelperTests(RecommendationTestCase):
    def test_ranks_by_total_rating_limits_results_and_breaks_ties_by_game_id(self):
        self.preferences((self.user_id, 1, True, False))
        self.game(4, ratings={self.user_id : 8, 
                              self.friend_id : 9})
        self.game(1, ratings={self.user_id : 9, 
                              self.friend_id : 10})
        self.game(2, ratings={self.user_id : 10, 
                              self.friend_id : None})
        self.game(3, ratings={self.user_id : 8, 
                              self.friend_id : 9})
        self.assertEqual(self.recommend(), (10, [1], [19.0], [2], [1]))
        self.assertEqual(self.recommend(num_games=3), (10, [1, 3, 4], [19.0, 17.0, 17.0], [2, 2, 2], [1]))

    def test_accepts_half_the_members_and_ignores_outsider_ratings(self):
        self.preferences((self.user_id, 1, True, False))
        self.game(1, ratings={self.user_id : 8, 
                              self.friend_id : 9,
                              self.outsider_id : 1})
        self.game(2, ratings={self.user_id : 10, 
                              self.friend_id : None,
                              self.outsider_id : 10})
        self.game(3, ratings={self.user_id : None, 
                              self.friend_id : None,
                              self.outsider_id : 10})
        self.assertEqual(self.recommend(num_games=3), (10, [1, 2], [17.0, 10.0], [2, 1], [1]))


    def test_chooses_three_most_popular_platforms(self):
        self.preferences(
            (self.user_id, 1, True, False),
            (self.user_id, 2, True, False),
            (self.user_id, 3, True, False),
            (self.user_id, 4, True, False),
            (self.friend_id, 4, True, False),
        )
        self.game(1, platform_ids=(4,) , ratings = {self.user_id : 8, 
                                                    self.friend_id : 9})
        self.assertEqual(self.recommend(), (10, [1], [17.0], [2], [4, 1, 2]))

    def test_platform_ties_prioritize_stronger_play_mode_agreement(self):
        self.preferences(
            (self.user_id, 1, True, False), (self.friend_id, 1, False, True),
            *[(member, platform, True, False)
              for platform in (2, 3, 4) for member in (self.user_id, self.friend_id)],
        )
        self.game(1, platform_ids=(1,), ratings={self.user_id : 10, 
                                                    self.friend_id : 10})
        self.game(2, platform_ids=(4,), ratings = {self.user_id : 8, 
                                                    self.friend_id : 9})
        self.assertEqual(self.recommend(num_games=3), (10, [2], [17.0], [2], [2, 3, 4]))


    def test_excludes_platforms_outside_top_three(self):
        self.preferences(
            *[(member, platform, True, False)
              for platform in (1, 2, 3) for member in (self.user_id, self.friend_id)],
            (self.user_id, 4, True, False)
        )
        self.game(1, platform_ids=(4,), ratings={self.user_id : 10, 
                                                    self.friend_id : 10})
        self.game(2, platform_ids=(1,), ratings = {self.user_id : 8, 
                                                    self.friend_id : 9})
        self.assertEqual(self.recommend(num_games=3), (10, [2], [17.0], [2], [1, 2, 3]))





#Tests the get_recs route function overall
class RecommendationRouteTests(RecommendationTestCase):
    def setUp(self):
        super().setUp()
        session_patch = patch.object(recs, "Session", self.Session)
        session_patch.start()
        self.addCleanup(session_patch.stop)
        self.app = main.app
        self.app.dependency_overrides[get_current_user] = lambda: self.user_id
        self.addCleanup(self.app.dependency_overrides.clear)
        loader_patch = patch.object(recs, "pull_game_data") #Don't get the pull_game_data function
        self.loader = loader_patch.start()
        self.addCleanup(loader_patch.stop)

    def request(self, group_id=10, query_string=b""):
        return asyncio.run(get_response(
            self.app, query_string, path=f"/get_recs/{group_id}",
        ))

    def test_route_is_registered_in_the_production_app(self):
        schema = self.app.openapi()
        self.assertIn("/get_recs/{group_id}", schema["paths"])
        response_schema = schema["components"]["schemas"]["GroupRecommendationsModel"]
        self.assertEqual(set(response_schema["required"]), {
            "group_id", "game_modes", "ratings", "users_rated",
        })
        self.assertNotIn("games", response_schema["properties"])








if __name__ == "__main__":
    unittest.main()