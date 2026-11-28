# Roadmap and feature status

Status legend:

- **Done**: built, covered by automated tests, and run for real where this build environment
  allowed it.
- **Done, untested live**: built and covered by tests with mocked services, but never run against
  the real service or device (no keys, account or hardware were available).
- **Not built**.

Test counts at the time of writing: backend 113 (pytest against real PostgreSQL + pgvector),
web 15 (vitest), desktop agent 6, phone 10 (jest), plus Docker build and container smoke test.

## Phase 1: Foundation (Done)

Monorepo, FastAPI backend, PostgreSQL + pgvector schema with Alembic, register and sign-in with
rotating refresh tokens, devices and revocation, audit log, rate limiting, encrypted credential
storage, authenticated WebSocket, React web shell.

## Phase 2: Multi-model intelligence

| Item | Status |
|---|---|
| Claude (official `anthropic` SDK) and Gemini (official `google-genai` SDK) providers | Done, untested live |
| Router: auto, Claude only, Gemini only; fallback with backoff | Done, untested live |
| Gemini-only mode (chat works without a Claude key; tasks need Claude) | Done, untested live |
| Usage, latency and cost tracking; model manager page | Done (cost is left empty when a price is unknown) |
| Per-person API keys page, keys encrypted, never shown again | Done |

## Since Phase 9: no keys needed, hands-free

| Item | Status |
|---|---|
| Free built-in model through Ollama when no keys are set (default llama3.2:3b), pulled automatically, labelled as less capable; also the last fallback when cloud providers fail | Done, untested with a real model (Ollama's model registry is blocked from the build environment; checked against a stand-in that speaks Ollama's API, including in the browser) |
| Free local voice is the default ("Automatic" voice); Piper voice and Whisper model download on first run | Done, untested live (Hugging Face blocked here) |
| Hands-free switch on Home, in chat and in the desktop tray; saved per person | Done, checked in the browser; wake word on real speech untested |
| One-click Windows installer (MIRA-Setup.exe): portable Python, PostgreSQL 17 + pgvector, server, web app, desktop app; optional Ollama download | Done: built by GitHub Actions, installed silently on a clean Windows runner, database created, server started and served the web app, wake word models downloaded on first run. Not yet tried by a person on a home PC (desktop window, microphone, Ollama install step) |

## Phase 3: Personality and memory

| Item | Status |
|---|---|
| Persona sliders and assistant name applied to every provider | Done |
| Long-term memory: embeddings, recall, dedup, importance, expiry, approve/edit/delete | Done, untested live (embeddings mocked) |
| Optional two-way Obsidian vault sync | Done (real files on disk) |

## Phase 4: Voice

| Item | Status |
|---|---|
| Free local voice: Piper TTS and faster-whisper STT (`local-voice` extra) | Done, untested live (model download blocked here) |
| OpenAI, Gemini and ElevenLabs voice adapters | Done, untested live |
| Browser speech fallback, voice picker showing only real voices, gender filter | Done |
| Custom voice packs (Piper `.onnx` + `.json`) upload | Done |
| Barge-in, sentence streaming, device selection | Done in the browser; not tried with a real microphone |

## Phase 5: Wake word

| Item | Status |
|---|---|
| openWakeWord in the browser and desktop shell; server hosts the models | Done; feature pipeline matches the Python package numerically |
| Detection on real speech | Untested (no microphone here) |
| "Hey MIRA" or "Hey &lt;name&gt;" | Needs a custom openWakeWord model (free to train). The pre-trained models are CC BY-NC-SA 4.0, non-commercial only. |
| Wake word on phones | Not built, on purpose (battery and OS limits). Use the Talk button. |

## Phase 6: Computer control

| Item | Status |
|---|---|
| Task engine: Claude tool loop, risk tiers, approvals, step log, idempotency | Done (Claude scripted in tests; untested with live Claude) |
| Desktop agent: allowlisted folders and apps, outbound WebSocket | Done, run for real on Linux; untested on Windows |
| Tauri desktop shell: tray, hotkey, autostart, no IPC for the remote site | Done, run for real on Linux; Windows build untested (CI job builds it) |
| Reading web pages on the PC with headless Chromium (`browser` extra) | Done, untested on Windows |
| Clicking and filling in web forms | Not built |

## Phase 7: Productivity integrations

| Item | Status |
|---|---|
| Reminders with repeats, DST-safe, alerts on every device, missed-while-offline | Done, run for real in the browser |
| Google and Microsoft sign-in with each person's own free OAuth app (PKCE) | Done, untested live (no Google or Microsoft account here) |
| Calendar and email task tools; sending email always asks first | Done, untested live |
| Documents | Not built separately; the desktop agent's file tools cover local documents |
| Password reset by email | Not built (needs an email service) |

## Phase 8: Mobile

| Item | Status |
|---|---|
| Expo app: Talk, Chat, Tasks with approvals, Reminders, Settings | Done; TypeScript, tests and Android/iOS bundles pass |
| Tokens in the OS keychain, live sync over the WebSocket | Done |
| Reminders as local notifications (work offline and with the app closed) | Done, untested on a device |
| Running on a real phone or simulator | Untested (no device here) |

## Phase 9: Testing and deployment

| Item | Status |
|---|---|
| CI: backend, web, agent (Linux and Windows), phone, Windows desktop build, Docker image | Running on GitHub |
| Docker image (API + web app on one port) and compose file | Done: built, started, migrated and signed in through Chromium |
| Security review | Done for the controls in [SECURITY.md](SECURITY.md); no external penetration test |
| Performance testing | Not done beyond the low-CPU choices (lazy-loaded local models, idle unload) |

## What would most improve confidence next

1. Add real keys (Claude, Gemini) and try chat, memory and a task end to end.
2. Build the Windows desktop app and agent on a Windows PC (or let the CI job do it).
3. Install the phone app on a real device with Expo Go and try a reminder with the app closed.
4. Connect a real Google or Microsoft account with your own OAuth app.
5. Train a free custom openWakeWord model for your assistant's name.
