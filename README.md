# ChatSphere API

A secure, scalable, real-time messaging backend built with **FastAPI**,
**PostgreSQL**, **Redis** and **WebSockets**.

> Status: Phase 5 — Conversations & Messaging complete. Feature development is ongoing.

## Overview

ChatSphere API is an API-only backend for real-time messaging. It is designed to
be consumed by any frontend (web, mobile, desktop) through documented REST
endpoints and WebSocket events.

Planned capabilities include one-to-one and group conversations, real-time
delivery, presence, typing indicators, read receipts, reactions, replies, file
sharing, notifications and message search.

The relational model (11 tables, constraints, indexes, migrations) is documented
in [docs/database-schema.md](docs/database-schema.md). Authentication flows and
security decisions are documented in
[docs/authentication.md](docs/authentication.md); the real-time transport is
documented in
[docs/realtime-websocket.md](docs/realtime-websocket.md); conversations and
messaging are documented in [docs/messaging.md](docs/messaging.md).

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12+ |
| Web framework | FastAPI |
| Database | PostgreSQL 16 |
| ORM | SQLAlchemy 2.0 (async) |
| Validation | Pydantic v2 + pydantic-settings |
| Cache / Pub/Sub | Redis 7 |
| Tests | Pytest, HTTPX, Ruff |

## Project Structure

```text
app/
  core/        configuration, logging, errors, health checks
  database/    engine, session factory, declarative base, transactions
  modules/     feature modules (auth, users, conversations, messages, ...)
  redis/       shared Redis client
  websocket/   real-time layer (later phases)
  background/  background workers (later phases)
  services/    cross-cutting services
tests/         unit, integration, websocket and security tests
docs/          architecture and API documentation
```

## Getting Started

### 1. Requirements

- Python 3.12+
- Docker Desktop (for PostgreSQL and Redis)

### 2. Environment

```bash
cp .env.example .env
# Generate a strong secret key and put it in SECRET_KEY
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

### 3. Start infrastructure

```bash
docker compose up -d db redis
```

PostgreSQL is exposed on host port **5433** by default to avoid clashing with a
locally installed PostgreSQL instance on 5432. Inside the Compose network the
API still connects to `db:5432`. Adjust `POSTGRES_HOST`/`POSTGRES_PORT` in
`.env` if you change the mapping.

### 4. Install dependencies

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements-dev.txt
```

### 5. Run the API

```bash
uvicorn app.main:app --reload
```

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Liveness: http://localhost:8000/health
- Readiness: http://localhost:8000/health/ready

## Running with Docker

```bash
docker compose up --build
```

## Authentication

- **JWT access tokens** carry the user id (`sub`) and expire after 15 minutes.
- **Opaque refresh tokens** are stored as SHA-256 hashes in `refresh_sessions`
  and rotated on every refresh. Presenting an already-revoked token is treated
  as reuse and revokes *every* session for that user.
- **Passwords** are hashed with Argon2 (`pwdlib[argon2]`).
- **Email verification** and **password reset** use single-use, hashed tokens
  with configurable expiry.
- **Rate limiting** for sensitive endpoints is enforced in Redis using a fixed
  window per client IP (fails open if Redis is unavailable).

All endpoints live under `/api/v1/auth`: `register`, `login`, `refresh`,
`logout`, `logout-all`, `me`, `password/forgot`, `password/reset`,
`verify-email`, `ws-ticket`. See
[docs/authentication.md](docs/authentication.md) for details.

## Real-time (WebSocket)

Clients connect to `/api/v1/ws?ticket=<ticket>` using a single-use ticket from
`POST /api/v1/auth/ws-ticket`. The server multiplexes typed JSON events
(`connected`, `ping`/`pong`, `presence`, application events), tracks presence in
Redis, and fans events out across instances through Redis pub/sub. See
[docs/realtime-websocket.md](docs/realtime-websocket.md).

## Messaging

Authenticated users create direct or group conversations, send, edit and
soft-delete text messages, paginate history with keyset cursors, and track
per-member unread counts. Role-aware membership rules (owner/admin/member) govern
group changes, while blocking prevents new direct conversations and direct
messages. See [docs/messaging.md](docs/messaging.md).

## Database

Migrations are managed with Alembic:

```bash
alembic upgrade head            # apply migrations
alembic revision --autogenerate -m "change description"
alembic check                   # verify models match the database
```

## Testing

```bash
pytest
ruff check .
```

## License

MIT — see [LICENSE](LICENSE).
