# Roadmap and feature status

Status legend: **Done** = implemented and covered by automated tests. **Interface only** = code
exists but has not run against the real service. **Not started**.

## Phase 1: Foundation (Done)

| Item | Status | Verified by |
|---|---|---|
| Monorepo layout, CI workflow | Done | `.github/workflows/ci.yml` |
| FastAPI backend, config, health checks | Done | `tests/test_platform.py` |
| PostgreSQL + pgvector, full schema, Alembic migration | Done | Upgrade, downgrade and drift check pass; vector search test |
| Auth: register, login, JWT, rotating refresh tokens, logout | Done | `tests/test_auth.py` |
| Device registration, listing, revocation | Done | `tests/test_auth.py` |
| Audit log, rate limiting, encrypted credential storage, retention purge | Done | backend tests |
| Authenticated WebSocket | Done | backend tests + browser run |
| React/Vite/Tailwind shell: login/register, home, devices, security | Done | `npm test`, manual browser run |

Known Phase 1 limitations:
- Rate limiting is per-process. Move it to Redis before running multiple backend workers.
- The web build keeps the refresh token in localStorage. The desktop and mobile apps should use
  the OS keychain (Tauri plugin / Expo SecureStore).
- No password reset or email verification yet (needs an email provider; Phase 7).

## Phase 2: Multi-model intelligence (Not started)

Claude via the official `anthropic` SDK; Gemini via the official `google-genai` SDK with Google
Search grounding; router (auto / Claude-only / Gemini-only); fallback with backoff; usage, latency
and cost tracking into `model_usage`; conversation API; model manager dashboard.
Model identifiers will be read from configuration and checked against each provider's model list
at startup, not hardcoded.

**Needs:** `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`. Without them, providers report "not configured"
and automated tests use recorded/mocked responses only. Real-API tests are a separate, opt-in suite.

## Phase 3: Personality and memory (Not started)

Central personality engine (adjustable humour, formality, friendliness, assertiveness, length,
style) applied to every provider; conversation context; long-term memory with embeddings,
semantic retrieval, dedup, importance, expiry, edit/delete UI.

**Needs:** an embedding provider key (Gemini or OpenAI).

## Phase 4: Voice (Not started)

Provider abstraction for STT/TTS/speech-to-speech; evaluate Gemini Live and OpenAI Realtime;
streaming, VAD, barge-in, device selection, voice picker showing only voices the provider offers.

**Needs:** `GEMINI_API_KEY` and/or `OPENAI_API_KEY`. Verifying audio quality and interruption
needs a real machine with a microphone.

## Phase 5: Wake word (Not started)

Picovoice Porcupine locally on each device; custom "Hey MIRA" keyword; hands-free mode; clear
messaging where the OS prevents background listening (iOS in particular).

**Needs:** `PICOVOICE_ACCESS_KEY` and a custom "Hey MIRA" keyword file trained in the Picovoice
console for each target platform.

## Phase 6: Computer control (Not started)

Tauri desktop app; Windows local agent; allowlisted tools (apps, files, Playwright browser), permission tiers, approval workflow, execution log, result verification, idempotency.

**Needs:** a Windows machine to build and test on.

## Phase 7: Productivity integrations (Not started)

Calendar, email, reminders, documents; Google and Microsoft OAuth with credentials encrypted in
`integrations`.

**Needs:** OAuth client IDs for Google Cloud and/or Microsoft Entra.

## Phase 8: Mobile (Not started)

Expo / React Native app for Android and iOS with shared auth and sync.

**Needs:** Android device or emulator; for iOS, a Mac with Xcode and an Apple developer account.

## Phase 9: Testing and deployment (Not started)

Security testing, performance testing, production deployment guide.
