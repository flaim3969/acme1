# Acme Corp Event Management API

Backend API for Acme Corp's internal event system. Employees can create and manage
events, register for them and cancel registrations.

**Stack:** FastAPI · PostgreSQL · SQLAlchemy 2.0 (async, `asyncpg`) · Pydantic v2 · JWT · pytest

## Project structure

| File | Responsibility |
|---|---|
| `db.py` | Async engine, session factory, `get_db` dependency, table creation |
| `models.py` | SQLAlchemy models: `User`, `Event`, `Registration` |
| `schemas.py` | Pydantic request/response schemas and input validation |
| `auth.py` | Password hashing (bcrypt) and JWT creation/decoding |
| `services.py` | Business logic and all database operations (no HTTP code) |
| `main.py` | FastAPI app, routes, authentication dependency, error handling |
| `tests/` | pytest suite (runs on in-memory SQLite, no PostgreSQL needed) |

Routes only describe the HTTP contract and call into `services.py`. Services raise
`ServiceError` subclasses (`NotFoundError`, `ConflictError`, ...) and `main.py` maps
them to HTTP status codes in one place.

## Installation

Requires Python 3.11+ and a running PostgreSQL server.

```bash
git clone <your-repository-url>
cd <repository-folder>

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Database configuration

1. Create an empty database:

   ```bash
   createdb event_db                # or, inside psql:  CREATE DATABASE event_db;
   ```

2. Tell the app how to connect through environment variables (see `.env.example`):

   | Variable | Meaning | Default |
   |---|---|---|
   | `DATABASE_URL` | Async SQLAlchemy URL, must start with `postgresql+asyncpg://` | `postgresql+asyncpg://postgres:postgres@localhost:5432/event_db` |
   | `SECRET_KEY` | Key used to sign JWTs. **Set your own** | insecure development value |
   | `ACCESS_TOKEN_EXPIRE_MINUTES` | Token lifetime | `60` |

   ```bash
   export DATABASE_URL="postgresql+asyncpg://postgres:YOUR_PASSWORD@localhost:5432/event_db"
   export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
   ```

The tables are created automatically the first time the app starts.

## Running the API

```bash
uvicorn main:app --reload
```

Open **http://127.0.0.1:8000/docs** for the interactive Swagger UI
(`/redoc` and `/openapi.json` are available too).

To call protected endpoints in Swagger UI: create an account with `POST /auth/register`,
click **Authorize**, and log in with your e-mail as the *username*.

Quick example with curl:

```bash
curl -X POST localhost:8000/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"me@acme.com","full_name":"Me","password":"password123"}'

TOKEN=$(curl -s -X POST localhost:8000/auth/login \
  -d 'username=me@acme.com&password=password123' | python -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

curl -X POST localhost:8000/events -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title":"Python Workshop","event_date":"2027-03-01T10:00:00Z","location":"Room 1","max_capacity":20}'

curl 'localhost:8000/events?title=python&date=2027-03-01'
```

## Endpoints

| Method | Endpoint | Description | Auth | Success |
|---|---|---|---|---|
| POST | `/auth/register` | Create an account | – | 201 |
| POST | `/auth/login` | Get an access token | – | 200 |
| POST | `/events` | Create an event | required | 201 |
| GET | `/events` | List events (`skip`, `limit`, `title`, `date`) | public | 200 |
| GET | `/events/{id}` | Get one event | public | 200 |
| PUT | `/events/{id}` | Update an event (creator only) | required | 200 |
| DELETE | `/events/{id}` | Delete an event (creator only) | required | 204 |
| POST | `/events/{id}/registrations` | Register the logged-in user | required | 201 |
| GET | `/events/{id}/registrations` | List an event's registrations | required | 200 |
| DELETE | `/registrations/{id}` | Cancel (attendee or event creator) | required | 204 |

`GET /events` examples: `?skip=0&limit=10`, `?title=Python`, `?date=2026-11-20`
(title is a case-insensitive "contains" match, the date is a UTC calendar day).

Error codes: `401` missing/invalid token, `403` not allowed (not the owner),
`404` event or registration not found, `409` duplicate registration / event full,
`422` invalid request data.

## Business rules

- An employee cannot register for the same event twice (`409`, also enforced by a unique constraint).
- An event cannot accept more registrations than `max_capacity` (`409`). The event row is locked while registering, so simultaneous requests cannot oversell the last seat.
- Registering for or listing the registrations of a non-existent event returns `404`.
- Capacity cannot be lowered below the number of existing registrations (`409`).
- Event title and location cannot be empty, `max_capacity` must be greater than zero, and `event_date` must be a valid date in the future (`422`).

## Running the tests

```bash
pytest -v
```

The tests use an in-memory SQLite database through `aiosqlite`, so they need neither
PostgreSQL nor any environment variables. They cover successful operations and expected
failures: authentication, event CRUD, validation, pagination, search/filtering,
registration, duplicate registration, capacity limits and permissions.

## Git workflow

`main` is the stable branch. Each feature was developed on its own branch and merged
into `main`: `feature/jwt-auth`, `feature/event-crud`, `feature/event-search`,
`feature/registrations` and `docs/readme-and-ai-usage`.

## Bonus features implemented

- [x] Pagination (`skip`, `limit`)
- [x] Search and filtering (`title`, `date`)
- [x] JWT authentication
- [x] Asynchronous database operations (SQLAlchemy 2.0 async engine)
- [x] Unit tests with pytest

## AI usage

See [AI_USAGE.md](AI_USAGE.md).
