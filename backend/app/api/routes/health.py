from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def live() -> dict:
    """Process is up. Does not touch dependencies."""
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(request: Request) -> JSONResponse:
    """Dependencies reachable: database and the pgvector extension."""
    checks: dict[str, dict] = {}
    try:
        async with request.app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            checks["database"] = {"status": "ok"}
            version = await conn.scalar(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            )
            checks["pgvector"] = (
                {"status": "ok", "version": version}
                if version
                else {"status": "error", "detail": "vector extension not installed"}
            )
    except Exception as exc:  # noqa: BLE001 - report any DB failure as not ready
        checks["database"] = {"status": "error", "detail": type(exc).__name__}
    ok = all(c["status"] == "ok" for c in checks.values()) and "pgvector" in checks
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "checks": checks},
    )
