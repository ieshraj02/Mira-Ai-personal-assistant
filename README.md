# MIRA

A voice-first personal AI assistant with its own personality, persistent memory, multi-model
intelligence (Claude + Gemini) and permissioned task execution, across Windows, Android and iOS.

**Status: Phase 1 (Foundation) complete.** The backend, database schema, authentication,
realtime channel and web UI shell run and are tested. AI providers, voice, wake word, desktop
agent and mobile apps are later phases; see [docs/ROADMAP.md](docs/ROADMAP.md) for exactly what
works today and what each phase needs.

## Repository layout

```
backend/    FastAPI + SQLAlchemy 2 (async) + Alembic + PostgreSQL/pgvector
frontend/   React + TypeScript + Vite + Tailwind (shared by web and, later, the Tauri desktop app)
docs/       Architecture, security, roadmap, troubleshooting
desktop/    (Phase 6) Tauri shell + Windows local agent
mobile/     (Phase 8) Expo / React Native app
```

## Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Node.js 22+
- Docker Desktop (for PostgreSQL with pgvector), or your own PostgreSQL 16 with pgvector installed

## Quick start

```bash
# 1. Database (PostgreSQL 16 + pgvector, plus an empty mira_test database for the test suite)
docker compose up -d db

# 2. Backend
cd backend
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
# Fill MIRA_JWT_SECRET and MIRA_SECRET_ENCRYPTION_KEY in .env (commands are in the file)
uv sync
uv run alembic upgrade head
uv run uvicorn app.asgi:app --reload --port 8000

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173
```

Open http://localhost:5173, create an account, and the home screen shows the realtime link,
database and vector store status. The Vite dev server proxies `/api` (REST and WebSocket) to the
backend on port 8000. API docs are at http://localhost:8000/docs.

## Tests

```bash
cd backend && uv run pytest        # needs the database from step 1 (uses the mira_test DB)
cd frontend && npm test
```

Backend tests run against a real PostgreSQL with pgvector, not mocks: they migrate the test
database with Alembic, then exercise the API. Point them elsewhere with
`MIRA_TEST_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/dbname`. CI runs both suites
(`.github/workflows/ci.yml`).

## Maintenance

```bash
cd backend && uv run python -m app.cli purge   # apply retention policies; schedule daily
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap and feature status](docs/ROADMAP.md), including required credentials per phase
- [Security](docs/SECURITY.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
