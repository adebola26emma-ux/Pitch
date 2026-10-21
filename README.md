# Pitch

Pitch is an independent music streaming MVP. The browser client is plain HTML, CSS, and ES modules; the API is FastAPI with SQLAlchemy 2 and PostgreSQL support. Uploaded audio is stored outside the frontend tree and streamed with HTTP byte-range support.

## Features

- Listener and artist registration, Argon2id password hashing, expiring HttpOnly session cookies, CSRF checks, and login throttling.
- Artist MP3 upload with a rights confirmation, byte-size and signature checks, generated storage keys, and metadata extraction.
- Public catalog, artist profiles, albums, case-insensitive search, listening history, liked tracks, and private/public playlists with create, rename, and delete controls.
- Browser audio playback with persistent navigation, queue cycling, shuffle, repeat, seek, and volume controls.
- PostgreSQL via Docker Compose, SQLite for a zero-service local start, and Alembic schema migrations.

## Requirements

- Python 3.12 or newer and `pip` are required for the application.
- No database server is required for the SQLite quick start. Python includes the SQLite runtime (`sqlite3` module).
- PostgreSQL 16 is optional. To use the Compose setup, install Docker Engine/Desktop and the Docker Compose v2 plugin (`docker compose`).
- The `sqlite3` shell command is optional and is only useful for inspecting the local database manually; Pitch does not need it to run.
- Node.js is optional and is only needed to run frontend syntax checks such as `node --check frontend/js/app.js`.
- No other system media packages are required for MP3 metadata extraction; the Python dependency is Mutagen.

`requirements.txt` contains Python packages only. It includes the PostgreSQL driver and test tools as well as application packages; Docker and the SQLite command-line tool are external system tools and must not be installed with `pip`.

## Quick Start (SQLite)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m alembic upgrade head
python -m uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000. The default development database is `./pitch.db`; audio and cover files live in `./storage`, outside `frontend/`. The SQLite database is created automatically when needed. Running Alembic first records the schema revision and applies any pending migrations.

To use SQLite's optional command-line inspector on Debian/Ubuntu, install the system package with `sudo apt install sqlite3`. The application itself continues to work without this executable.

Set a unique `SECRET_KEY` before using the app beyond local development. For production, set `COOKIE_SECURE=true`, serve over HTTPS, and configure `FRONTEND_ORIGIN` to the trusted application origin.

## PostgreSQL

Start the database and configure the URL before running migrations:

```bash
docker compose up -d postgres
```

Docker Compose v2 and a running Docker daemon are required for this option. Set `DATABASE_URL=postgresql+psycopg://pitch:pitch_dev@localhost:5432/pitch` in `.env`, then run:

```bash
python -m alembic upgrade head
python -m uvicorn backend.main:app --reload
```

`docker-compose.yml` credentials are for local development only. Choose production credentials and a secret-managed `SECRET_KEY` for deployment.

Stop the local PostgreSQL service when finished with `docker compose down`. This preserves the named database volume. To also delete its database files, explicitly remove the volume with `docker compose down --volumes`.

## Tests

```bash
python -m pytest -q
```

The integration tests use an isolated in-memory SQLite database and temporary media storage. They cover account creation and login, duplicate accounts, logout, upload permissions, MP3 signatures, byte-range streaming, playlists, likes, search, and ownership checks.

## Manual End-to-End Checklist

**Status:** User confirmed completing the manual checklist on 2026-10-21. During the assisted run, registration/login/logout, upload and catalog listing, artist profile navigation, playback/seek, likes, playlist creation/addition/rename, session persistence, and responsive UI were checked. The edit dialog was opened and its fields verified; the assisted run did not submit a metadata edit. The session also identified and fixed the history endpoint error, stale post-submit refreshes, and browser-incompatible prompt-based controls.

- [x] Register a listener, sign out, sign back in, and confirm the session survives page navigation.
- [x] Browse the catalog and verify Pitch shows a real empty state when there are no published tracks.
- [x] Register an artist account, open Artist Studio, and upload an MP3 with rights confirmation and artwork.
- [x] Search for the new song and artist, open the artist profile, and play the uploaded track.
- [x] Seek within the track and confirm playback continues from the requested position.
- [x] Like the track, create a playlist, add the track from its actions menu, and verify both views.
- [x] Reload and sign back in; confirm the playlist and liked song persist.
- [x] Verify private playlist ownership restrictions.
- [x] Edit a release and verify the update in the catalog (user-confirmed; the assisted browser run did not submit an edit).
- [x] Check responsive layouts and keyboard operation for navigation, dialogs, and player controls.

## Architecture Notes

- `backend/main.py` contains the REST routes and response shaping; `models.py` defines normalized SQLAlchemy tables; `security.py` handles password/session/CSRF primitives; `storage.py` validates and stores uploaded media.
- SQLAlchemy's metadata is also initialized at app startup to keep a fresh SQLite quick start runnable. Alembic is the schema migration workflow; run `python -m alembic upgrade head` before starting the application after upgrades and in deployment.
- Storage currently targets local disk behind helper functions. The generated storage keys keep filesystem paths private and provide a small boundary for a future S3-compatible implementation.
- The initial upload format is MP3. MP3 duration extraction uses Mutagen. Artist-owned album records can be created through `POST /api/albums` and selected in Artist Studio before upload.
- Authentication rate limiting is an in-process per-IP throttle for this single-process MVP. A multi-worker deployment should move this state to a shared store.

## API Overview

The API is rooted at `/api`. OpenAPI docs are available at `/docs`. Key route groups are `/auth`, `/songs`, `/artists`, `/albums`, `/playlists`, `/library`, `/search`, and `/studio`.