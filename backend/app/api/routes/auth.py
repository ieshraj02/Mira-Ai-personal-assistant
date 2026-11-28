from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import SessionDep, SettingsDep
from app.core.ratelimit import enforce
from app.schemas.auth import LoginIn, RefreshIn, RegisterIn, TokenPair
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _limiter(request: Request):
    return request.app.state.auth_limiter


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, request: Request, session: SessionDep, settings: SettingsDep):
    enforce(_limiter(request), request, "register")
    try:
        _, tokens = await auth_service.register(
            session, settings, body.username, body.email, body.password, body.device
        )
    except auth_service.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return tokens


@router.post("/login", response_model=TokenPair)
async def login(body: LoginIn, request: Request, session: SessionDep, settings: SettingsDep):
    enforce(_limiter(request), request, "login")
    try:
        return await auth_service.login(
            session, settings, body.identifier, body.password, body.device
        )
    except auth_service.AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshIn, request: Request, session: SessionDep, settings: SettingsDep):
    enforce(_limiter(request), request, "refresh")
    try:
        return await auth_service.refresh(session, settings, body.refresh_token)
    except auth_service.AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshIn, session: SessionDep) -> Response:
    await auth_service.logout(session, body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
