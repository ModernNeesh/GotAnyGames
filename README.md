# GotAnyGames

Welcome to GotAnyGames! This is an open-source project that allows people to get recommendations for games to play with their groups of friends.

First, select the games that you've played and give each one a rating from 0 to 100. 
Next, create a group or have your friends add you to theirs. 
Then, add your preferences for how you want to play with this group (which platforms, and online or offline for each).
Finally, receive a recommendation for what to play!

The website is available [here](https://gotanygames.vercel.app/), but you can also set up your own server using your own data. 

## Stack
This project uses a Python/SQL backend, with FastAPI endpoints and SQLAlchemy ORMs that connect to a Supabase database. 
The frontend is build with React. Authentication is handled automatically by Supabase. 

## Project Structure

```text
backend/
  app/
    main.py              # Sets up the FastAPI app, routers, and CORS
    auth.py              # Authentication functions
    database.py          # SQLAlchemy engine/session initialization
    models/
      db.py              # SQLAlchemy models (Game, User, UserRating, Group, etc.)
      schemas.py         # Pydantic request/response models
    routers/
      auth.py            # Single function to handle user login/auth
      games.py           # Endpoints (and helper) for getting game data
      ratings.py         # Endpoints for sending and receiving rating data
      users.py           # Endpoints for user-specific changes
      groups.py          # Endpoints (and helpers) for data related to groups, membership, and per-group preferences
      recs.py            # Endpoint (and helper) for group recommendations
    group_preferences.py # Helper for aggregating group preferences
  pipeline/              # IGDB data ingestion scripts (extract -> transform -> load)

frontend/
  src/
    contexts/AuthContext.tsx   # Supabase auth state, signIn/signUp/signOut, /auth/sync call
    components/
      tsx/                     # Component source code
      css/                     # Component stylesheets
    pages/
      tsx/                     # Page source code
      css/                     # Page stylesheets
    lib/
      supabase.ts              # Supabase client initialization
      api.ts                   # Wrapper for requests
    types.ts                   # Shared TypeScript interfaces
```

## Running Locally

To build locally, execute the following instructions. 

First, the game data must exist in the database. Run the ETL pipeline to load it:

```bash
# Run from the repository root.
# Requires .env with:
# CLIENT_ID, CLIENT_SECRET, POSTGRES_URL, SUPABASE_URL, SUPABASE_ANON_KEY
python -m pip install -r backend/requirements-pipeline.txt
python backend/pipeline/extract.py
python backend/pipeline/transform.py
python backend/pipeline/load.py
```

Alternatively, on Windows, use the batch file to run all three ETL steps with the same `.env` configuration:

```powershell
# Run from the repository root.
python -m pip install -r backend/requirements-pipeline.txt
.\backend\pipeline\run_pipeline.bat
```

Then, the frontend and backend can be built with Docker. Run the following commands:

```bash
# Requires .env with:
# CLIENT_ID, CLIENT_SECRET, POSTGRES_URL, SUPABASE_URL, SUPABASE_ANON_KEY
docker compose up --build
```

Backend: http://localhost:8000 (Swagger UI at /docs)
Frontend: http://localhost:5173

If dependencies change, clear Docker's anonymous volume first:

```bash
docker compose down -v
docker compose up --build
