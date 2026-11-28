"""MIRA desktop agent: `mira-agent login` once, then `mira-agent run` (or start it at login).

It keeps a connection to your MIRA server and carries out tool calls for tasks you started.
Changes to files only reach it after you approved them in MIRA, and it still refuses anything
outside the folders and apps in its config file.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import logging
import platform
import random
import sys

import httpx
import keyring
import websockets

from mira_agent import __version__
from mira_agent.config import Config, config_path, load
from mira_agent.tools import ToolError, Tools

log = logging.getLogger("mira-agent")
KEYRING_SERVICE = "mira-agent"
MAX_PARALLEL = 2
CALL_TIMEOUT = 75


def _platform() -> str:
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


# ---- auth (refresh token kept in the OS credential store, e.g. Windows Credential Manager) --


def login(cfg: Config) -> None:
    ident = input("MIRA username or email: ").strip()
    password = getpass.getpass("Password: ")
    r = httpx.post(
        f"{cfg.server.rstrip('/')}/api/v1/auth/login",
        json={
            "identifier": ident,
            "password": password,
            "device": {"device_name": f"{cfg.device_name} (agent)", "platform": _platform()},
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise SystemExit(f"Sign-in failed: {r.json().get('detail', r.status_code)}")
    keyring.set_password(KEYRING_SERVICE, cfg.server, r.json()["refresh_token"])
    print(
        f"Signed in. This computer now appears under Devices in MIRA as '{cfg.device_name} (agent)'."
    )


async def access_token(cfg: Config) -> str:
    refresh = keyring.get_password(KEYRING_SERVICE, cfg.server)
    if not refresh:
        raise SystemExit("Not signed in. Run: mira-agent login")
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            f"{cfg.server.rstrip('/')}/api/v1/auth/refresh", json={"refresh_token": refresh}
        )
    if r.status_code == 401:
        keyring.delete_password(KEYRING_SERVICE, cfg.server)
        raise SystemExit("Your sign-in expired or was revoked. Run: mira-agent login")
    r.raise_for_status()
    tokens = r.json()
    keyring.set_password(KEYRING_SERVICE, cfg.server, tokens["refresh_token"])  # rotated
    return tokens["access_token"]


# ---- protocol --------------------------------------------------------------------------------


class Session:
    """Handles one connection. Separate from the socket so it can be tested with a fake."""

    def __init__(self, tools: Tools, send) -> None:
        self.tools = tools
        self.send = send
        self.slots = asyncio.Semaphore(MAX_PARALLEL)

    def hello(self, name: str) -> dict:
        return {
            "type": "agent.hello",
            "name": name,
            "tools": self.tools.available(),
            "info": {
                **self.tools.list_allowed(),
                "version": __version__,
                "os": platform.platform(),
            },
        }

    async def handle(self, msg: dict) -> None:
        if msg.get("type") != "agent.call":
            return
        call_id, tool, args = msg.get("call_id"), str(msg.get("tool")), msg.get("args") or {}
        async with self.slots:
            try:
                result = await asyncio.wait_for(
                    asyncio.to_thread(self.tools.call, tool, args), CALL_TIMEOUT
                )
                reply = {"ok": True, "result": result}
                log.info("%s: done", tool)
            except ToolError as exc:
                reply = {"ok": False, "error": str(exc)}
                log.info("%s: refused/failed: %s", tool, exc)
            except TimeoutError:
                reply = {"ok": False, "error": f"{tool} took too long."}
            except Exception as exc:
                log.exception("%s crashed", tool)
                reply = {"ok": False, "error": f"Unexpected error: {type(exc).__name__}"}
        await self.send({"type": "agent.result", "call_id": call_id, **reply})


async def run_forever(cfg: Config) -> None:
    tools = Tools(cfg)
    delay = 1.0
    while True:
        try:
            token = await access_token(cfg)
            async with websockets.connect(cfg.ws_url, max_size=4 * 1024 * 1024) as ws:
                lock = asyncio.Lock()

                async def send(obj: dict, lock=lock, ws=ws) -> None:
                    async with lock:
                        await ws.send(json.dumps(obj))

                await send({"type": "auth", "token": token})
                ready = json.loads(await ws.recv())
                if ready.get("type") != "ready":
                    raise ConnectionError("server refused the connection")
                session = Session(tools, send)
                await send(session.hello(cfg.device_name))
                log.info(
                    "Connected to %s as '%s'. Allowed folders: %s",
                    cfg.server,
                    cfg.device_name,
                    ", ".join(map(str, cfg.allowed_folders)) or "none",
                )
                delay = 1.0
                pending: set[asyncio.Task] = set()
                async for raw in ws:
                    msg = json.loads(raw)
                    t = asyncio.create_task(session.handle(msg))
                    pending.add(t)
                    t.add_done_callback(pending.discard)
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001 - reconnect with backoff
            log.warning("Disconnected (%s). Retrying in %.0f s.", exc, delay)
        await asyncio.sleep(delay + random.random())
        delay = min(delay * 2, 60)


def cli() -> None:
    parser = argparse.ArgumentParser(prog="mira-agent", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="Sign in to your MIRA server (once).")
    sub.add_parser("run", help="Connect and carry out approved tasks.")
    sub.add_parser("config", help="Show where the config file is.")
    sub.add_parser("logout", help="Forget the saved sign-in.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cfg = load()
    if args.cmd == "config":
        print(config_path())
    elif args.cmd == "login":
        login(cfg)
    elif args.cmd == "logout":
        try:
            keyring.delete_password(KEYRING_SERVICE, cfg.server)
        except keyring.errors.PasswordDeleteError:
            pass
        print("Signed out.")
    else:
        asyncio.run(run_forever(cfg))


if __name__ == "__main__":
    cli()
