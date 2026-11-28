# MIRA architecture

## Overview

```
 Windows (Tauri)      Android / iOS (Expo)      Browser
        \                   |                    /
         \   REST /api/v1 + authenticated WebSocket /api/v1/ws
          \                 |                  /
           +------------- FastAPI backend ----+
           |  auth · devices · audit          |  Phase 1
           |  router · providers (Claude,     |  Phase 2
           |    Gemini, …) · usage tracking   |
           |  personality · memory (pgvector) |  Phase 3
           |  voice provider abstraction      |  Phase 4
           |  tool registry · approvals       |  Phase 6
           +----------------+-----------------+
                            |
                PostgreSQL 16 + pgvector  (Redis added when >1 backend worker)

 Windows local agent (Phase 6): runs on the user's PC, connects *out* to the backend over the
 WebSocket, and executes only allowlisted, permission-checked tools. Wake-word detection runs
 locally on each device (Phase 5); audio is not streamed until the wake word fires.
```

The backend is the single source of truth. Clients hold no state that isn't synced through it, so
conversations, memory and settings follow the user across devices.

## Backend modules (`backend/app`)

| Module | Responsibility |
|---|---|
| `core/config.py` | Typed settings from `MIRA_*` env vars; refuses to start with missing/weak secrets |
| `core/security.py` | Argon2id password hashing, JWT access tokens, opaque refresh tokens |
| `core/crypto.py` | `SecretBox` (Fernet) for third-party credentials at rest |
| `core/ratelimit.py` | Sliding-window limiter for auth endpoints (in-process; Redis later) |
| `models/` | SQLAlchemy models for every table in the spec, plus `refresh_tokens` |
| `services/auth.py` | Register, login, refresh rotation with reuse detection, logout, device revocation |
| `services/audit.py` | Audit events written in the same transaction as the action |
| `services/retention.py` | Retention policies (`python -m app.cli purge`) |
| `api/routes/` | `health`, `auth`, `me` (account, devices, audit), `ws` (realtime) |

Planned modules, each behind an interface so implementations can be swapped:
`providers/` (one adapter per AI vendor), `router/` (model selection), `personality/` (central
system-prompt composition applied to every provider), `memory/` (embedding + retrieval),
`voice/` (STT/TTS/speech-to-speech adapters), `tools/` (registry, permissions, approvals,
execution log).

## Database

One Alembic migration (`0001`) creates all tables from the spec: `users`, `devices`,
`conversations`, `messages`, `memories`, `tasks`, `approvals`, `integrations`, `audit_events`,
`model_usage`, plus `refresh_tokens`.

Design choices beyond the spec's column list:

- UUID primary keys everywhere (safe to generate on clients for offline sync later).
- Case-insensitive unique indexes on username and email.
- Check constraints on every enum-like column (roles, statuses, platforms, categories) and on
  ranges (`importance` 0..1, non-negative token counts).
- `tasks.completed_at` must be set exactly when status is terminal, so a task can't be "completed"
  without a completion time, nor "requested" with one.
- `tasks.idempotency_key` with a per-user unique partial index for duplicate-execution protection.
- `memories.embedding` is `vector(1536)` with an HNSW cosine index. 1536 works with both Gemini
  embeddings (configurable output dimensionality) and OpenAI `text-embedding-3-small`. The
  embedding provider is chosen and verified in Phase 3; changing the dimension needs a migration.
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

## Frontend (`frontend/src`)

- `lib/api.ts`: typed client; access token in memory, refresh token behind a `TokenStore`
  interface (localStorage on web; OS keychain on desktop/mobile later); single-flight refresh.
- `lib/realtime.ts`: WebSocket with exponential backoff and jitter, heartbeat, re-auth on 4401.
- `components/Orb.tsx`: the assistant presence, driven by the seven assistant states from the
  spec. Audio level input is wired for Phase 4.
- Navigation shows sections from later phases as disabled with their phase number, rather than as
  links to empty screens.
