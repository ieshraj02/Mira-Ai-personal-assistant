"""Agent configuration: a small TOML file the user edits. Nothing outside it is reachable.

Location: %APPDATA%\\MIRA\\agent.toml on Windows, ~/.config/mira/agent.toml elsewhere
(override with MIRA_AGENT_CONFIG). Example:

    server = "http://localhost:8000"
    device_name = "Desk PC"
    allowed_folders = ["~/Documents/MIRA", "~/Desktop"]
    browser = true            # allow read_web_page (needs the "browser" extra)

    [apps]                    # name the assistant uses = program to start
    Notepad = "C:\\\\Windows\\\\System32\\\\notepad.exe"
    Calculator = "C:\\\\Windows\\\\System32\\\\calc.exe"
"""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT = """server = "http://localhost:8000"
device_name = "My computer"
# Only these folders (and what's inside them) can be read or changed.
allowed_folders = ["~/Documents/MIRA"]
# Let the assistant read web pages in a headless browser (needs: pip install mira-agent[browser]).
browser = false

[apps]
# Name = program path. Only apps listed here can be opened.
"""


def config_path() -> Path:
    if os.environ.get("MIRA_AGENT_CONFIG"):
        return Path(os.environ["MIRA_AGENT_CONFIG"])
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "MIRA" / "agent.toml"
    return Path.home() / ".config" / "mira" / "agent.toml"


@dataclass
class Config:
    server: str = "http://localhost:8000"
    device_name: str = "My computer"
    allowed_folders: list[Path] = field(default_factory=list)
    apps: dict[str, str] = field(default_factory=dict)
    browser: bool = False
    max_read_bytes: int = 200 * 1024

    @property
    def ws_url(self) -> str:
        base = self.server.rstrip("/")
        scheme = "wss" if base.startswith("https://") else "ws"
        return f"{scheme}://{base.split('://', 1)[1]}/api/v1/ws"


def parse(text: str) -> Config:
    data = tomllib.loads(text)
    server = str(data.get("server", "http://localhost:8000"))
    if not server.startswith(("http://", "https://")):
        raise ValueError("server must start with http:// or https://")
    folders = [
        Path(os.path.expandvars(str(f))).expanduser().resolve()
        for f in data.get("allowed_folders", [])
    ]
    apps = {str(k): str(v) for k, v in (data.get("apps") or {}).items()}
    return Config(
        server=server,
        device_name=str(data.get("device_name", "My computer"))[:100],
        allowed_folders=folders,
        apps=apps,
        browser=bool(data.get("browser", False)),
        max_read_bytes=int(data.get("max_read_kb", 200)) * 1024,
    )


def load() -> Config:
    p = config_path()
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(DEFAULT, encoding="utf-8")
    return parse(p.read_text(encoding="utf-8"))
