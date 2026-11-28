# Security

## Accounts and sessions

| Control | Implementation |
|---|---|
| Password storage | Argon2id (`argon2-cffi`), rehashed on login when parameters change. Unknown users still run a hash to keep timing constant. |
| Access tokens | JWT HS256, 15 min, `typ`/`exp`/`sub` required, algorithm pinned (`alg=none` rejected, tested). |
| Refresh tokens | 48-byte random, only SHA-256 stored, rotated on every use, family revoked on reuse (10 s race grace only while the family is still live). |
| Device authentication | Device id bound into tokens; revoked devices rejected on every request and on refresh. |
| Token storage on clients | Web: localStorage. Phone: OS keychain (expo-secure-store, after first unlock). Desktop: the web app inside the Tauri shell. |
| Rate limiting | Login, register and refresh limited per client IP (default 10/min, per process). |
| Audit logging | Sign-ins, failures, sign-outs, device changes, refresh-token reuse, key and account changes. People can see their own log. |
| WebSocket auth | Token sent in the first frame, never in the URL; 5 s timeout; close code 4401 on failure. |

## Secrets

- Each person's AI keys (Claude, Gemini, OpenAI, ElevenLabs) and Google/Microsoft sign-ins are
  encrypted with Fernet using `MIRA_SECRET_ENCRYPTION_KEY`. No plaintext secret columns.
- Keys are never returned by the API after saving; the UI shows only a short hint.
- The server refuses to start without a JWT secret of at least 32 characters and an encryption
  key.
- OAuth uses each person's own client app, authorization code with PKCE (S256), a single-use
  state stored only as a SHA-256 hash with a 10-minute lifetime. Refresh failures mark the
  connection "sign in again" rather than retrying forever.

## AI safety and tool execution

- **Risk tiers enforced on the server.** File writes, moves and deletes and sending email always
  need the person's approval, recorded in `approvals`. Opening apps or links, saving memories,
  creating reminders or events and drafting email run directly unless the person turns on "ask
  before every action". Reading never asks.
- **Allowlists on the PC.** The desktop agent only touches folders and apps the person listed in
  its config, refuses paths that escape them (symlinks included), and has no shell tool.
- **Untrusted content.** Web pages, email bodies, file contents and search results are wrapped as
  untrusted data before the model sees them and can never grant permissions or change settings.
- **Arguments re-validated.** A model's tool call is validated against the tool's schema when
  proposed and again, typed, right before it runs after approval.
- **No self-modification.** No tool can change permissions, keys or security settings.
- **Duplicate protection.** Tasks carry an idempotency key, unique per person.

## Desktop shell

The Tauri app loads the person's MIRA server as a remote page with **no IPC access**: the remote
site cannot call native commands. The global hotkey reaches the page only as a DOM event. This
was verified by probing IPC from the loaded page.

## Deployment

- One port serves the API and the web app. Put it behind HTTPS (a reverse proxy such as Caddy,
  or Tailscale) for anything beyond your own network; WebSocket then becomes `wss://`.
- The Docker image runs as a non-root user; the database port is bound to localhost only.
- Generate unique secrets per installation; never commit `.env`.
- Back up `MIRA_SECRET_ENCRYPTION_KEY`. Losing it makes every stored key and sign-in
  unrecoverable. Rotating it requires re-encrypting the `api_keys` and `integrations` tables.

## Known gaps

- Rate limiting is per process. Use Redis before running more than one server worker.
- No password reset or email verification (needs an email service).
- The web app keeps its refresh token in localStorage, so an XSS bug would expose it. The app
  renders no untrusted HTML, but there is no Content-Security-Policy header yet.
- No external penetration test has been done.

Report vulnerabilities privately to the repository owner.
