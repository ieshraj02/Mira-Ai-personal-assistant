# MIRA architecture

## Overview

```
 Windows (Tauri shell)     Android / iOS (Expo app)      Browser
          \                        |                       /
           \   REST /api/v1  +  authenticated WebSocket /api/v1/ws
            \                      |                     /
             +---------- MIRA server (FastAPI) ---------+
             |  auth · devices · audit · per-user keys  |
             |  router + providers (Claude, Gemini)     |
             |  personality · memory (pgvector, vault)  |
             |  voice (Piper/Whisper local, OpenAI,     |
             |    Gemini, ElevenLabs, voice packs)      |
             |  task engine · tools · approvals         |
             |  reminders · Google/Microsoft accounts   |
             |  built web app (served from /)           |
             +-------------------+----------------------+
                                 |
                      PostgreSQL 16 + pgvector

 Desktop agent (agent/): runs on the user's PC, connects OUT to the server over the WebSocket and
 runs only allowlisted tools (folders and apps the user chose). Wake word (openWakeWord) runs in
 the browser or desktop app; audio is not sent anywhere until it fires.
```

The server is the single source of truth. Clients keep nothing that isn't synced through it, so
conversations, memory, tasks, reminders and settings follow the person across devices. Every
change is announced on the WebSocket as `{"type":"sync","entity":…}` so other open clients
refresh live.

In production one process serves both the API (`/api/v1`) and the built web app (everything
else, via `MIRA_WEB_DIR`), so the browser, desktop shell and phone all use a single address.

## Backend modules (`backend/app`)

| Module | Responsibility |
|---|---|
| `core/` | Settings (`MIRA_*`), password hashing and tokens, Fernet `SecretBox`, rate limiter |
| `services/keys.py` | Each person's own AI keys, encrypted at rest, never returned after saving |
| `services/capabilities.py` | What works right now for this person (chat, tasks, voice, memory, …) and why not |
| `ai/` | Claude and Gemini providers behind one interface, router (auto / Claude / Gemini), fallback with backoff, usage and cost tracking (`pricing.py`, null when unknown) |
| `personality/engine.py` | One system prompt built from the person's persona sliders and assistant name, applied to every provider |
| `memory/` | Embeddings, recall, dedup, approval queue, optional two-way Obsidian vault sync |
| `voice/` | STT/TTS provider adapters, local Piper + faster-whisper, voice packs, sentence streaming, wake-word model hosting |
| `tasks/` | Task engine (Claude tool loop), tool registry with risk tiers, approvals, desktop agent hub |
| `reminders/` | Reminders stored in UTC with the IANA zone; DST-safe repeats; a background loop fires them |
| `integrations/` | Google and Microsoft OAuth (each person's own app, PKCE), Calendar and Mail adapters |
| `web.py` | Serves the built web app with client-side route fallback |
| `api/routes/` | `health`, `auth`, `me`, `assistant` (chat, settings, keys), `memory`, `voice`, `tasks`, `reminders`, `integrations`, `ws` |

## Task engine and permissions

A task is a Claude tool-use loop. Each tool declares a risk tier, enforced on the server:

| Tier | Examples | Asks first? |
|---|---|---|
| read | list files, read calendar, read email, recall memory | never |
| write | open an app or link, save a memory, create a reminder or event, draft an email | only if the person turns on "ask before every action" |
| consequential | write, move or delete a file, send an email | always |

Tool output that comes from outside (web pages, email bodies, file contents) is wrapped as
untrusted data before the model sees it, and can never grant permissions. Steps are logged with
their arguments and results, and a task's idempotency key stops duplicate runs.

## Clients

- **Web** (`frontend/`): React + Vite + Tailwind. The refresh token is in localStorage (web only).
- **Desktop** (`desktop/`): a Tauri 2 shell that loads the person's server address. Tray icon,
  Ctrl+Shift+Space to talk, start at login, single instance. The remote site gets no Tauri IPC;
  the hotkey reaches it only as a DOM event (`mira:talk`).
- **Desktop agent** (`agent/`): Python, outbound WebSocket only, allowlisted folders and apps.
- **Phone** (`mobile/`): Expo / React Native. Tokens in the OS keychain (expo-secure-store),
  reminders as local notifications, speech-to-text on the server, speech on the device.

## Database

Migration `0001` creates all tables from the spec: `users`, `devices`,
`conversations`, `messages`, `memories`, `tasks`, `approvals`, `integrations`, `audit_events`,
`model_usage`, plus `refresh_tokens`. `0002` adds assistant settings and API keys, `0003` task steps, `0004`
reminders and integration details.

Design choices beyond the spec's column list:

- UUID primary keys everywhere (safe to generate on clients for offline sync later).
- Case-insensitive unique indexes on username and email.
- Check constraints on every enum-like column (roles, statuses, platforms, categories) and on
  ranges (`importance` 0..1, non-negative token counts).
- `tasks.completed_at` must be set exactly when status is terminal, so a task can't be "completed"
  without a completion time, nor "requested" with one.
- `tasks.idempotency_key` with a per-user unique partial index for duplicate-execution protection.
- `memories.embedding` is `vector(1536)` with an HNSW cosine index. 1536 works with both Gemini
  embeddings (configurable output dimensionality) and OpenAI `text-embedding-3-small`. Changing
  the dimension needs a migration.
- `model_usage.estimated_cost` is nullable: when pricing for a model is unknown it stays null
  rather than being guessed.
- `devices.revoked_at` and `refresh_tokens` support per-device sign-out.
- Foreign keys cascade on user deletion, so deleting an account removes all of its data.

## Auth flow

1. `POST /auth/register` or `/auth/login` with optional `device {device_name, platform}` returns a
   15-minute JWT access token and a 30-day opaque refresh token. The device id is embedded in the
   access token (`did` claim).
2. Every request validates the token, the user, and that the device is not revoked, so revoking
   a device cuts it off immediately, not when its token expires.
3. `POST /auth/refresh` rotates the refresh token. Presenting an already-rotated token revokes the
   whole token family (theft detection), except within a 10-second grace window when the family
   still has a live token, which covers two tabs refreshing at once.
4. WebSocket clients connect to `/api/v1/ws` and send `{"type":"auth","token":…}` as the first
   frame (tokens never go in URLs). Close code 4401 means re-authenticate.
