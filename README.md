# MIRA

<p align="center">
  <a href="https://github.com/ieshraj02/Mira-Ai-personal-assistant/releases/latest/download/MIRA-Setup.exe">
    <img alt="Download MIRA for Windows" src="https://img.shields.io/badge/Download-MIRA%20for%20Windows-0891b2?style=for-the-badge&logo=windows&logoColor=white" height="56">
  </a>
  <br>
  <sub>Windows 10 or 11, 64-bit. Double-click <code>MIRA-Setup.exe</code>; no coding, Docker or API keys needed.
  <a href="https://github.com/ieshraj02/Mira-Ai-personal-assistant/releases/latest">All downloads</a></sub>
</p>

A voice-first personal AI assistant with its own personality, long-term memory, Claude and Gemini
behind one router, and tasks that act on your PC, calendar and email, always asking before
anything consequential. Runs on your own server, used from the browser, a Windows desktop app,
and Android or iOS.

Everything is free and self-hosted. **No API keys are needed to talk to it:** MIRA downloads a
small free model (through Ollama) plus free local voice (Piper and Whisper) on first run. Those
answers are basic, so each person can add their own Gemini or Claude key for much better ones;
tasks on your PC, calendar and email need a Claude key. Turn on **Hands-free** on the Home
screen (or from the desktop app's tray) to talk without touching anything.

> **Status:** all nine phases are built and tested with mocks and real local services. Several
> parts have never run against the real thing (live AI keys, Windows, a phone, a Google or
> Microsoft account). [docs/ROADMAP.md](docs/ROADMAP.md) lists exactly what is verified.

## What's in the box

| Part | Folder | What it is |
|---|---|---|
| Server | `backend/` | FastAPI + PostgreSQL/pgvector. Chat, memory, voice, tasks, reminders, integrations. Serves the web app too. |
| Web app | `frontend/` | React. Conversations, memory, tasks, reminders, connected services, model manager, API keys, assistant settings, voices. |
| Desktop app | `desktop/` | Tauri 2 shell for Windows: tray icon, Ctrl+Shift+Space to talk, start at login. |
| Desktop agent | `agent/` | Small Python program on your PC that lets tasks open apps and work with files in folders you allow. |
| Phone app | `mobile/` | Expo app for Android and iOS: talk, chat, approve tasks, reminders. |

Free local building blocks: Piper (speech), faster-whisper (speech to text), openWakeWord (wake
word), Obsidian (optional memory vault).

## Install on Windows (easiest)

1. Click **Download MIRA for Windows** above and run `MIRA-Setup.exe`.
2. If Windows says "Windows protected your PC", choose **More info**, then **Run anyway** (the
   installer isn't code-signed yet).
3. Keep "Install Ollama" ticked for the free built-in AI model. Setup installs for your account
   only, starts MIRA and opens it. Create an account and start talking.

The first start downloads free voice and AI models in the background (a few GB), so features
switch on over the next few minutes. Your data stays in `%LOCALAPPDATA%\MIRA` on your PC.
MIRA starts when you sign in to Windows; use **MIRA server (stop)** in the Start menu to stop it.

To get the source code instead, use the green **Code** button, then **Download ZIP**.

## Run it with Docker (servers, Linux, macOS)

```bash
cp .env.docker.example .env     # fill in the two secrets; commands are in the file
docker compose up -d
```

Open http://localhost:8000, create an account, then add your Gemini and/or Claude key on the API
keys page. To use MIRA from other devices, set `MIRA_PUBLIC_URL` to the address they will use,
and put it behind HTTPS for anything outside your home network.

Optional free local voice (bigger image): set `MIRA_EXTRAS=local-voice` in `.env`, then
`docker compose build && docker compose up -d`.

Then, if you want them:

- **Windows desktop app:** see [desktop/README.md](desktop/README.md).
- **Let tasks use your PC:** see [agent/README.md](agent/README.md).
- **Phone:** see [mobile/README.md](mobile/README.md).
- **Wake word:** `docker compose exec mira python -m app.cli fetch-wake-models`, then turn it on in
  Settings.
- **Calendar and email:** Connected services page; it walks you through creating your own free
  Google or Microsoft app.

## Develop

Prerequisites: Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node.js 22+, Docker (or your
own PostgreSQL 16 with pgvector).

```bash
docker compose up -d db                  # database only (also creates mira_test)

cd backend
cp .env.example .env                     # fill in the two secrets
uv sync                                  # add --extra local-voice for Piper + Whisper
uv run alembic upgrade head
uv run uvicorn app.asgi:app --reload --port 8000

cd frontend                              # new terminal
npm install
npm run dev                              # http://localhost:5173, proxies /api to :8000
```

## Tests

```bash
cd backend  && uv run pytest             # real PostgreSQL + pgvector (mira_test database)
cd frontend && npm test
cd agent    && uv run pytest
cd mobile   && npm run typecheck && npm test && npm run bundle-check
```

CI runs all of these, builds the Windows desktop installer and the Docker image
(`.github/workflows/ci.yml`).

## Maintenance

```bash
docker compose exec mira python -m app.cli purge   # retention policies; schedule daily
```

Back up the database volume and `MIRA_SECRET_ENCRYPTION_KEY`. Without that key, stored API keys
and account sign-ins can't be decrypted.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap and what's verified](docs/ROADMAP.md)
- [Security](docs/SECURITY.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
