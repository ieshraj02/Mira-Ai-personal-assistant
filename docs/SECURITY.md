# Security

## Implemented (Phase 1)

| Control | Implementation |
|---|---|
| Password storage | Argon2id (`argon2-cffi`), rehashed on login when parameters change. Unknown users still run a hash to keep timing constant. |
| Access tokens | JWT HS256, 15 min, `typ`/`exp`/`sub` required, algorithm pinned (`alg=none` rejected, tested). |
| Refresh tokens | 48-byte random, only SHA-256 stored, rotated on every use, family revoked on reuse (10 s race grace only while the family is still live). |
| Device authentication | Device id bound into tokens; revoked devices rejected on every request and on refresh. |
| Secrets at rest | Third-party credentials encrypted with Fernet (`MIRA_SECRET_ENCRYPTION_KEY`); no plaintext secret columns. |
| Startup checks | Backend refuses to start without a ≥32-char JWT secret and an encryption key. |
| Rate limiting | Login, register and refresh limited per client IP (default 10/min). |
| Audit logging | Registration, sign-in, failed sign-in, sign-out, device registration/revocation, refresh-token reuse. Users can view their own log. |
| WebSocket auth | Token sent in the first frame, not the URL; 5 s timeout; 4401 close on failure. |
| Errors | Generic messages for auth failures; unhandled errors return a generic 500 and are logged server-side. |
| CORS | Explicit origin allowlist, no credentials mode. |
| Data deletion | All user data cascades on account deletion. Retention purge for expired memories, tokens and old logs. |

## Planned controls (later phases)

- **Prompt injection (Phase 2/3/6):** web pages, documents, search results and tool output are
  passed to models as clearly delimited untrusted data, never merged into system instructions.
  Tool calls proposed by a model are validated against the tool's schema and the user's
  permissions server-side; retrieved content can never grant permissions.
- **Tool execution (Phase 6):** allowlisted tools only, no arbitrary shell. Each tool declares a
  risk tier; sending messages, deleting files, purchases, sharing private data and system changes
  always require an explicit approval recorded in `approvals`.
- **Self-modification:** security rules and permissions live in code and user-controlled
  settings; no model-callable tool can modify them.
- **Token storage on clients:** OS keychain on desktop and mobile.
- **Rate limiting across workers:** Redis.

## Operating guidance

- Generate unique secrets per environment; never commit `.env`.
- Back up `MIRA_SECRET_ENCRYPTION_KEY` securely: losing it makes stored integration credentials
  unrecoverable. Rotating it requires re-encrypting the `integrations` table.
- Serve the backend behind HTTPS in any non-local deployment (WebSocket becomes `wss://`).
- Report vulnerabilities privately to the repository owner.
