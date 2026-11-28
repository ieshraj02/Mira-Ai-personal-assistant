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
Another PostgreSQL is running. Stop it, or set `MIRA_DB_PORT=5433` in the root `.env` (compose
uses it) and update `MIRA_DATABASE_URL` and `MIRA_TEST_DATABASE_URL` for local development.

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

## Windows installer

**MIRA doesn't open after installing, or the desktop app keeps showing the server address page**
The server may still be starting the first time (it creates its database). Wait a minute. If it
still doesn't connect, open the Start menu, run **MIRA server (start)**, and look at
`%LOCALAPPDATA%\MIRA\logs\launcher.log` and `server.log`.

**Port 8000 is already used by another program**
Stop that program, or set a user environment variable `MIRA_PORT` (for example 8010) and
start the server again; then enter `http://localhost:8010` in the desktop app.

**The built-in model never becomes available**
Check that Ollama is installed and running (its icon is in the tray). If not, install it from
ollama.com; MIRA notices it within a minute and downloads the model.

**Uninstalling**
Settings > Apps > MIRA > Uninstall. Your conversations and settings stay in
`%LOCALAPPDATA%\MIRA`; delete that folder to remove them too.

## Docker

**`docker compose up` fails with `Invalid configuration: MIRA_JWT_SECRET…`**
Copy `.env.docker.example` to `.env` next to `docker-compose.yml` and fill in both secrets.

**Web page loads but "Connect Google" says the redirect URI doesn't match**
`MIRA_PUBLIC_URL` must be the exact address you open MIRA at (scheme, host and port), and the same
redirect URI must be registered in your Google or Microsoft app. The Connected services page shows
the URI to copy.

**Building the image behind a company proxy fails with certificate errors**
Pass your proxy settings as build args (`--build-arg HTTPS_PROXY=…`) and add your proxy's CA
certificate in an early layer of a local copy of the Dockerfile.

## Chat, keys and tasks

**"Chat needs an API key" or a feature shows as unavailable**
Each person adds their own keys on the API keys page. Gemini alone is enough for chat and voice;
tasks (computer control, calendar, email) need a Claude key. Settings on the phone and the
Connected services page show exactly what's missing.

**A task waits forever on "Needs you"**
It is waiting for approval of a file change or an email. Approve or decline it on the Tasks page
or the phone's Tasks tab.

**Tasks can't touch my PC**
The desktop agent must be running and signed in (see `agent/README.md`), and the folder or app
must be in its allowlist.

## Voice and wake word

**Local voice says "not installed"**
Install the extra: `uv sync --extra local-voice` (or build the image with
`MIRA_EXTRAS=local-voice`). The first use downloads the Whisper model from Hugging Face, so the
server needs internet access once.

**Wake word never triggers**
Run `uv run python -m app.cli fetch-wake-models` on the server once and allow the microphone. The
Home screen orb reacts to sound, which shows whether the microphone is picked up. Browsers stop the microphone in background tabs; the
desktop app keeps listening while minimised to the tray.

## Phone app

**The phone can't reach `http://192.168.x.x:8000`**
The phone and server must be on the same network, and the server must listen on `0.0.0.0` (the
Docker image does). iOS release builds need an HTTPS address.

**Reminders don't pop up on the phone**
Allow notifications in the app's Settings tab. Some Android phones delay notifications from
battery-optimised apps; turning optimisation off for MIRA helps.

