"""OAuth 2.0 sign-in (authorization code + PKCE) and token storage for Google and Microsoft.

Each user brings their own OAuth client (client ID and secret) from Google Cloud or Microsoft
Entra, so the app needs no shared credentials and nothing is paid. The client secret and the
tokens are kept only inside the Fernet-encrypted `encrypted_credentials` column.

Sign-in: /authorize returns the provider URL with a random `state` and a PKCE challenge. The
provider sends the browser back to /callback, which has no MIRA session, so the user is found
by the sha256 of `state` (stored on the row, valid for 10 minutes, usable once).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import time
import uuid
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import SecretBox
from app.models import Integration
from app.services import audit

PENDING_TTL = 600  # seconds a sign-in may take
REFRESH_MARGIN = 120  # refresh access tokens this many seconds before they expire


class IntegrationError(Exception):
    """A problem explained in plain words. `reconnect` means the user must sign in again."""

    def __init__(self, message: str, reconnect: bool = False) -> None:
        super().__init__(message)
        self.reconnect = reconnect


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    authorize_url: str
    token_url: str
    revoke_url: str | None
    userinfo_url: str
    scopes: tuple[str, ...]
    extra_params: dict = field(default_factory=dict)
    console_url: str = ""
    features: tuple[str, ...] = ()
    # Microsoft's token endpoint wants the scopes repeated.
    scope_in_token_request: bool = False


GOOGLE = ProviderSpec(
    id="google",
    label="Google (Gmail and Google Calendar)",
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",  # noqa: S106 - a URL, not a secret
    revoke_url="https://oauth2.googleapis.com/revoke",
    userinfo_url="https://openidconnect.googleapis.com/v1/userinfo",
    scopes=(
        "openid",
        "email",
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.compose",
    ),
    # offline + consent: Google only returns a refresh token on a fresh consent.
    extra_params={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
    console_url="https://console.cloud.google.com/apis/credentials",
    features=("calendar", "mail"),
)

MICROSOFT = ProviderSpec(
    id="microsoft",
    label="Microsoft (Outlook mail and calendar)",
    authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",  # noqa: S106
    revoke_url=None,  # Microsoft has no token revocation endpoint for this flow
    userinfo_url="https://graph.microsoft.com/v1.0/me",
    scopes=(
        "openid",
        "email",
        "offline_access",
        "User.Read",
        "Calendars.ReadWrite",
        "Mail.ReadWrite",
        "Mail.Send",
    ),
    extra_params={"response_mode": "query", "prompt": "select_account"},
    console_url="https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade",
    features=("calendar", "mail"),
    scope_in_token_request=True,
)

PROVIDERS: dict[str, ProviderSpec] = {p.id: p for p in (GOOGLE, MICROSOFT)}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pkce_pair() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(48))
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def _token_error(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return f"HTTP {r.status_code}"
    return str(body.get("error_description") or body.get("error") or r.status_code)[:300]


class IntegrationService:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.box = SecretBox(settings)
        # Tests pass an httpx.MockTransport; production uses the network.
        self.transport = transport
        self._refresh_locks: dict[tuple[uuid.UUID, str], asyncio.Lock] = {}

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport, timeout=20)

    def redirect_uri(self, provider: str) -> str:
        return f"{self.settings.public_url.rstrip('/')}/api/v1/integrations/{provider}/callback"

    # ---- rows and credentials ---------------------------------------------------------------

    @staticmethod
    def spec(provider: str) -> ProviderSpec:
        spec = PROVIDERS.get(provider)
        if spec is None:
            raise IntegrationError(f"Unknown service: {provider}")
        return spec

    async def row(
        self, session: AsyncSession, user_id: uuid.UUID, provider: str, create: bool = False
    ) -> Integration | None:
        self.spec(provider)
        row = await session.scalar(
            select(Integration).where(
                Integration.user_id == user_id, Integration.provider == provider
            )
        )
        if row is None and create:
            row = Integration(user_id=user_id, provider=provider, connection_status="disconnected")
            session.add(row)
            await session.flush()
        return row

    def creds(self, row: Integration | None) -> dict:
        if row is None or not row.encrypted_credentials:
            return {}
        return self.box.decrypt(row.encrypted_credentials)

    def _store(self, row: Integration, creds: dict) -> None:
        row.encrypted_credentials = self.box.encrypt(creds)

    # ---- status -----------------------------------------------------------------------------

    async def status(self, session: AsyncSession, user_id: uuid.UUID) -> list[dict]:
        rows = {
            r.provider: r
            for r in await session.scalars(
                select(Integration).where(Integration.user_id == user_id)
            )
        }
        out = []
        for spec in PROVIDERS.values():
            row = rows.get(spec.id)
            creds = self.creds(row)
            out.append(
                {
                    "provider": spec.id,
                    "label": spec.label,
                    "features": list(spec.features),
                    "client_configured": bool(creds.get("client_id")),
                    "client_id_hint": (creds.get("client_id") or "")[:12] or None,
                    "status": row.connection_status if row else "disconnected",
                    "account": row.account if row else None,
                    "scopes": row.scopes.split() if row and row.scopes else [],
                    "last_error": row.last_error if row else None,
                    "redirect_uri": self.redirect_uri(spec.id),
                    "console_url": spec.console_url,
                    "requested_scopes": list(spec.scopes),
                }
            )
        return out

    async def connected(self, session: AsyncSession, user_id: uuid.UUID) -> list[str]:
        rows = await session.scalars(
            select(Integration.provider).where(
                Integration.user_id == user_id, Integration.connection_status == "connected"
            )
        )
        return sorted(rows)

    # ---- client setup -----------------------------------------------------------------------

    async def save_client(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        provider: str,
        client_id: str,
        client_secret: str,
    ) -> Integration:
        client_id, client_secret = client_id.strip(), client_secret.strip()
        if len(client_id) < 8 or len(client_secret) < 8:
            raise IntegrationError("Paste both the client ID and the client secret.")
        row = await self.row(session, user_id, provider, create=True)
        assert row is not None
        old = self.creds(row)
        if old.get("client_id") != client_id:
            # A different app: tokens from the old one won't work with it.
            await self._revoke(provider, old)
            row.connection_status = "disconnected"
            row.account = None
            row.scopes = None
            old = {}
        self._store(row, {**old, "client_id": client_id, "client_secret": client_secret})
        row.last_error = None
        audit.record(session, "integration.client_saved", f"{provider} app details saved", user_id)
        await session.flush()
        return row

    # ---- sign-in ----------------------------------------------------------------------------

    async def authorize_url(self, session: AsyncSession, user_id: uuid.UUID, provider: str) -> str:
        spec = self.spec(provider)
        row = await self.row(session, user_id, provider)
        creds = self.creds(row)
        if row is None or not creds.get("client_id"):
            raise IntegrationError("Add your app's client ID and secret first.")
        state = secrets.token_urlsafe(32)
        verifier, challenge = pkce_pair()
        creds["pending"] = {"verifier": verifier, "created": time.time()}
        self._store(row, creds)
        row.oauth_state_hash = _hash(state)
        await session.flush()
        params = {
            "client_id": creds["client_id"],
            "redirect_uri": self.redirect_uri(provider),
            "response_type": "code",
            "scope": " ".join(spec.scopes),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            **spec.extra_params,
        }
        return f"{spec.authorize_url}?{urlencode(params)}"

    async def finish(
        self,
        session: AsyncSession,
        provider: str,
        state: str | None,
        code: str | None,
        error: str | None = None,
    ) -> Integration:
        """Handle the provider's redirect. Raises IntegrationError with a user-facing reason."""
        spec = self.spec(provider)
        if not state:
            raise IntegrationError("The sign-in link was incomplete. Try connecting again.")
        row = await session.scalar(
            select(Integration).where(
                Integration.provider == provider, Integration.oauth_state_hash == _hash(state)
            )
        )
        if row is None:
            raise IntegrationError("This sign-in link has already been used or isn't valid.")
        creds = self.creds(row)
        pending = creds.pop("pending", None)
        row.oauth_state_hash = None  # single use
        self._store(row, creds)
        if error:
            row.last_error = "Sign-in was cancelled." if error == "access_denied" else error[:300]
            await session.flush()
            raise IntegrationError(row.last_error)
        if not pending or time.time() - pending["created"] > PENDING_TTL:
            row.last_error = "The sign-in took too long. Try again."
            await session.flush()
            raise IntegrationError(row.last_error)
        if not code:
            raise IntegrationError("The provider didn't return a sign-in code.")

        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri(provider),
            "client_id": creds["client_id"],
            "client_secret": creds["client_secret"],
            "code_verifier": pending["verifier"],
        }
        if spec.scope_in_token_request:
            data["scope"] = " ".join(spec.scopes)
        async with self.client() as http:
            r = await http.post(spec.token_url, data=data)
            if r.status_code != 200:
                row.connection_status = "error"
                row.last_error = f"Sign-in failed: {_token_error(r)}"
                await session.flush()
                raise IntegrationError(row.last_error)
            tokens = r.json()
            if not tokens.get("refresh_token"):
                row.connection_status = "error"
                row.last_error = (
                    "No refresh token was returned, so MIRA couldn't stay signed in. "
                    "Remove MIRA's access in your account settings and connect again."
                )
                await session.flush()
                raise IntegrationError(row.last_error)
            me = await http.get(
                spec.userinfo_url, headers={"Authorization": f"Bearer {tokens['access_token']}"}
            )
        account = None
        if me.status_code == 200:
            info = me.json()
            account = info.get("email") or info.get("mail") or info.get("userPrincipalName")
        creds.update(
            access_token=tokens["access_token"],
            refresh_token=tokens["refresh_token"],
            expires_at=time.time() + int(tokens.get("expires_in", 3600)),
        )
        self._store(row, creds)
        row.connection_status = "connected"
        row.account = (account or "")[:320] or None
        row.scopes = tokens.get("scope") or " ".join(spec.scopes)
        row.last_error = None
        audit.record(session, "integration.connected", f"{spec.label} connected", row.user_id)
        await session.flush()
        return row

    # ---- tokens -----------------------------------------------------------------------------

    async def access_token(self, session: AsyncSession, user_id: uuid.UUID, provider: str) -> str:
        lock = self._refresh_locks.setdefault((user_id, provider), asyncio.Lock())
        async with lock:
            row = await self.row(session, user_id, provider)
            if row is None or row.connection_status not in ("connected", "error"):
                label = PROVIDERS[provider].label.split(" (")[0]
                raise IntegrationError(f"{label} isn't connected.", reconnect=True)
            creds = self.creds(row)
            if not creds.get("refresh_token"):
                raise IntegrationError("Connect the account again.", reconnect=True)
            if (
                creds.get("access_token")
                and creds.get("expires_at", 0) - REFRESH_MARGIN > time.time()
            ):
                return creds["access_token"]
            spec = self.spec(provider)
            data = {
                "grant_type": "refresh_token",
                "refresh_token": creds["refresh_token"],
                "client_id": creds["client_id"],
                "client_secret": creds["client_secret"],
            }
            if spec.scope_in_token_request:
                data["scope"] = " ".join(spec.scopes)
            async with self.client() as http:
                r = await http.post(spec.token_url, data=data)
            if r.status_code != 200:
                reason = _token_error(r)
                expired = r.status_code in (400, 401) and "invalid_grant" in r.text
                row.connection_status = "expired" if expired else "error"
                row.last_error = (
                    "Access was removed or expired. Connect again."
                    if expired
                    else f"Couldn't refresh access: {reason}"
                )
                await session.commit()
                raise IntegrationError(row.last_error, reconnect=expired)
            tokens = r.json()
            creds["access_token"] = tokens["access_token"]
            creds["expires_at"] = time.time() + int(tokens.get("expires_in", 3600))
            if tokens.get("refresh_token"):  # Microsoft rotates refresh tokens
                creds["refresh_token"] = tokens["refresh_token"]
            self._store(row, creds)
            row.connection_status = "connected"
            row.last_error = None
            await session.commit()
            return creds["access_token"]

    # ---- disconnect -------------------------------------------------------------------------

    async def _revoke(self, provider: str, creds: dict) -> None:
        spec = PROVIDERS[provider]
        token = creds.get("refresh_token") or creds.get("access_token")
        if not spec.revoke_url or not token:
            return
        try:
            async with self.client() as http:
                await http.post(spec.revoke_url, data={"token": token})
        except httpx.HTTPError:
            pass  # best effort; the tokens are deleted here either way

    async def disconnect(
        self, session: AsyncSession, user_id: uuid.UUID, provider: str, forget_app: bool = False
    ) -> None:
        row = await self.row(session, user_id, provider)
        if row is None:
            return
        creds = self.creds(row)
        await self._revoke(provider, creds)
        keep = (
            {}
            if forget_app
            else {k: creds[k] for k in ("client_id", "client_secret") if k in creds}
        )
        self._store(row, keep)
        row.connection_status = "disconnected"
        row.account = None
        row.scopes = None
        row.last_error = None
        row.oauth_state_hash = None
        audit.record(
            session,
            "integration.disconnected",
            f"{PROVIDERS[provider].label} disconnected",
            user_id,
        )
        await session.flush()
