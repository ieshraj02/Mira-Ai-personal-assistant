"""Connected services: the user's own Google or Microsoft account for calendar and mail."""

from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import PrincipalDep, SessionDep
from app.core.ratelimit import enforce
from app.integrations.oauth import IntegrationError

router = APIRouter(prefix="/integrations", tags=["integrations"])

Provider = Literal["google", "microsoft"]


class ClientIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=8, max_length=300)
    client_secret: str = Field(min_length=8, max_length=300)


def _svc(request: Request):
    return request.app.state.integrations


async def _changed(request: Request, user_id) -> None:
    await request.app.state.hub.publish(user_id, {"type": "sync", "entity": "integrations"})


@router.get("")
async def list_integrations(request: Request, principal: PrincipalDep, session: SessionDep):
    return await _svc(request).status(session, principal.user.id)


@router.put("/{provider}/client")
async def save_client(
    provider: Provider,
    body: ClientIn,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
):
    try:
        await _svc(request).save_client(
            session, principal.user.id, provider, body.client_id, body.client_secret
        )
    except IntegrationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await session.commit()
    await _changed(request, principal.user.id)
    return await _svc(request).status(session, principal.user.id)


@router.post("/{provider}/authorize")
async def authorize(
    provider: Provider, request: Request, principal: PrincipalDep, session: SessionDep
):
    try:
        url = await _svc(request).authorize_url(session, principal.user.id, provider)
    except IntegrationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await session.commit()
    return {"url": url}


@router.get("/{provider}/callback", include_in_schema=False)
async def callback(
    provider: Provider,
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    """Where Google or Microsoft send the browser back. No MIRA session here: see oauth.py."""
    enforce(request.app.state.auth_limiter, request, "oauth-callback")
    base = request.app.state.settings.public_url.rstrip("/") + "/services?"
    try:
        row = await _svc(request).finish(session, provider, state, code, error)
    except IntegrationError as exc:
        await session.commit()  # keep last_error for the page to show
        return RedirectResponse(base + urlencode({"provider": provider, "error": str(exc)}), 303)
    await session.commit()
    await _changed(request, row.user_id)
    return RedirectResponse(base + urlencode({"provider": provider, "connected": "1"}), 303)


@router.delete("/{provider}")
async def disconnect(
    provider: Provider,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    forget_app: bool = False,
):
    await _svc(request).disconnect(session, principal.user.id, provider, forget_app)
    await session.commit()
    await _changed(request, principal.user.id)
    return await _svc(request).status(session, principal.user.id)
