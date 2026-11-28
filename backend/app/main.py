import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.factory import ProviderFactory
from app.ai.local_brain import LocalBrain
from app.ai.orchestrator import Orchestrator
from app.api.routes import (
    assistant,
    auth,
    health,
    integrations,
    me,
    memory,
    reminders,
    tasks,
    voice,
    ws,
)
from app.bootstrap import first_run
from app.core.config import Settings, get_settings
from app.core.ratelimit import SlidingWindowLimiter
from app.db.session import make_engine, make_sessionmaker
from app.integrations.oauth import IntegrationService
from app.memory.runtime import MemoryRuntime
from app.reminders.service import ReminderRuntime
from app.tasks.agents import AgentHub
from app.tasks.engine import TaskEngine
from app.voice.local import LocalVoice
from app.web import mount_web

log = logging.getLogger("mira")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.validate_secrets()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = make_engine(settings)
        app.state.sessionmaker = make_sessionmaker(app.state.engine)
        app.state.memory.sessionmaker = app.state.sessionmaker
        app.state.memory.start_polling()
        app.state.tasks.sessionmaker = app.state.sessionmaker
        await app.state.tasks.resume_interrupted()
        app.state.reminders.sessionmaker = app.state.sessionmaker
        reminder_loop = asyncio.create_task(app.state.reminders.run_forever())

        async def unload_idle_models() -> None:
            while True:
                await asyncio.sleep(60)
                app.state.local_voice.unload_idle()

        unloader = asyncio.create_task(unload_idle_models())
        background = [
            asyncio.create_task(first_run(settings, app.state.local_voice)),
            asyncio.create_task(app.state.local_brain.watch()),
        ]
        yield
        unloader.cancel()
        for task in background:
            task.cancel()
        reminder_loop.cancel()
        await app.state.tasks.drain()
        await app.state.memory.stop()
        await app.state.engine.dispose()

    app = FastAPI(title="MIRA API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.auth_limiter = SlidingWindowLimiter(settings.auth_rate_limit_per_minute)
    app.state.log = log
    app.state.hub = ws.Hub()
    app.state.local_brain = LocalBrain(settings)
    app.state.providers = ProviderFactory(app.state.local_brain)
    app.state.memory = MemoryRuntime(settings, lambda: app.state.orchestrator.factory)
    app.state.orchestrator = Orchestrator(
        settings,
        app.state.providers,
        memory_hook=app.state.memory.recall_hook,
        after_turn=app.state.memory.after_turn,
    )
    app.state.voice = voice.VoiceFactory()
    app.state.agents = AgentHub()
    app.state.integrations = IntegrationService(settings)
    app.state.reminders = ReminderRuntime(app.state.hub, settings.reminder_check_seconds)
    app.state.tasks = TaskEngine(
        settings,
        lambda: app.state.orchestrator.factory,
        app.state.agents,
        app.state.hub,
        app.state.memory,
        app.state.integrations,
    )
    app.state.local_voice = LocalVoice(settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422, content={"detail": "Validation failed.", "errors": errors}
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    api = "/api/v1"
    app.include_router(health.router, prefix=api)
    app.include_router(auth.router, prefix=api)
    app.include_router(me.router, prefix=api)
    app.include_router(assistant.router, prefix=api)
    app.include_router(memory.router, prefix=api)
    app.include_router(tasks.router, prefix=api)
    app.include_router(integrations.router, prefix=api)
    app.include_router(reminders.router, prefix=api)
    app.include_router(voice.router, prefix=api)
    app.include_router(ws.router, prefix=api)
    if settings.web_dir and not mount_web(app, settings.web_dir):
        log.warning("MIRA_WEB_DIR=%s has no index.html; not serving the web app", settings.web_dir)
    return app
