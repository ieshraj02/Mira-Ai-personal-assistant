# Troubleshooting

**Backend exits with `Invalid configuration: MIRA_JWT_SECRET must be set…`**
Create `backend/.env` from `.env.example` and fill both secrets using the commands in that file.

**`MIRA_DATABASE_URL must start with postgresql+asyncpg://`**
The backend uses the asyncpg driver. Write `postgresql+asyncpg://user:pass@host:5432/db`.

**`alembic upgrade` fails with `extension "vector" is not available`**
Your PostgreSQL has no pgvector. Use the `pgvector/pgvector:pg16` image from `docker-compose.yml`,
or install pgvector for your PostgreSQL version (https://github.com/pgvector/pgvector#installation).

**Home screen shows "Vector memory store: error"**
The database is reachable but the `vector` extension isn't installed in it. Run
`uv run alembic upgrade head`, which creates it.

**Tests fail with `connection refused` or `database "mira_test" does not exist`**
Start the database with `docker compose up -d db`. The compose file creates `mira_test` on first
start only; if your volume predates that, run
`docker compose exec db createdb -U mira mira_test`.

**Port 5432 already in use**
Another PostgreSQL is running. Stop it, or change the compose port mapping to `"5433:5432"` and
update `MIRA_DATABASE_URL` and `MIRA_TEST_DATABASE_URL`.

**Frontend says "Cannot reach the MIRA server"**
The backend isn't running on port 8000, or the Vite proxy target is different. Set
`MIRA_API_PROXY=http://host:port` before `npm run dev`.

**Realtime link stays "offline" / "connecting"**
Check that the backend is up (`/api/v1/health/live`) and that any reverse proxy forwards
WebSocket upgrades for `/api/v1/ws`.

**Signed out unexpectedly on every device of one browser profile**
A refresh token was reused outside the 10-second grace window, which MIRA treats as theft and
revokes that session. Sign in again; the event appears under Privacy & security as
`auth.refresh_reuse`.

**`429 Too many attempts`**
Auth endpoints are rate limited per IP. Wait a minute, or raise
`MIRA_AUTH_RATE_LIMIT_PER_MINUTE` for development.
