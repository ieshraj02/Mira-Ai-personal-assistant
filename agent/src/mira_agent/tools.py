"""What the agent can do on this computer. Every call is checked against the local config,
whatever the server asks: paths must be inside an allowed folder, apps must be listed.

Each tool returns a JSON-safe dict. Tools that change something verify the result afterwards
(read the file back, check the move happened) and report what they checked.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

from send2trash import send2trash

from mira_agent.config import Config

MAX_ENTRIES = 500
MAX_WRITE_BYTES = 200 * 1024
MAX_PAGE_CHARS = 20_000


class ToolError(Exception):
    """A refusal or failure explained in plain words (sent back to the assistant)."""


class Tools:
    def __init__(self, config: Config) -> None:
        self.config = config

    # ---- safety ---------------------------------------------------------------------------

    def _resolve(self, raw: str, must_exist: bool = True) -> Path:
        if not self.config.allowed_folders:
            raise ToolError("No folders are allowed in the agent's config.")
        p = Path(os.path.expandvars(raw)).expanduser()
        if not p.is_absolute():
            p = self.config.allowed_folders[0] / p
        # resolve() follows symlinks and junctions, so a link can't lead outside a root.
        resolved = p.resolve(strict=False)
        for root in self.config.allowed_folders:
            if resolved == root or root in resolved.parents:
                if must_exist and not resolved.exists():
                    raise ToolError(f"{raw} doesn't exist.")
                return resolved
        raise ToolError(f"{raw} is outside the folders you allow.")

    def _is_root(self, p: Path) -> bool:
        return p in self.config.allowed_folders

    @staticmethod
    def _sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    # ---- tools ----------------------------------------------------------------------------

    def list_allowed(self) -> dict:
        return {
            "folders": [str(f) for f in self.config.allowed_folders],
            "apps": sorted(self.config.apps),
            "browser": self.config.browser,
        }

    def list_files(self, path: str) -> dict:
        p = self._resolve(path)
        if not p.is_dir():
            raise ToolError(f"{path} is not a folder.")
        entries = []
        for i, child in enumerate(sorted(p.iterdir(), key=lambda c: c.name.lower())):
            if i >= MAX_ENTRIES:
                break
            try:
                st = child.stat()
            except OSError:
                continue
            entries.append(
                {
                    "name": child.name,
                    "type": "folder" if child.is_dir() else "file",
                    "size": st.st_size if child.is_file() else None,
                    "modified": datetime.fromtimestamp(st.st_mtime, UTC).isoformat(
                        timespec="seconds"
                    ),
                }
            )
        return {"path": str(p), "entries": entries, "truncated": len(entries) >= MAX_ENTRIES}

    def read_file(self, path: str) -> dict:
        p = self._resolve(path)
        if not p.is_file():
            raise ToolError(f"{path} is not a file.")
        size = p.stat().st_size
        if size > self.config.max_read_bytes:
            raise ToolError(
                f"{path} is {size // 1024} KB; the limit is {self.config.max_read_bytes // 1024} KB."
            )
        data = p.read_bytes()
        if b"\0" in data[:4096]:
            raise ToolError(f"{path} is not a text file.")
        return {"path": str(p), "size": size, "text": data.decode("utf-8", errors="replace")}

    def write_file(self, path: str, content: str, overwrite: bool = False) -> dict:
        p = self._resolve(path, must_exist=False)
        if p.is_dir():
            raise ToolError(f"{path} is a folder.")
        if not p.parent.is_dir():
            raise ToolError(f"The folder {p.parent} doesn't exist.")
        if p.exists() and not overwrite:
            raise ToolError(f"{path} already exists. Ask before replacing it.")
        data = content.encode("utf-8")
        if len(data) > MAX_WRITE_BYTES:
            raise ToolError("That's more than 200 KB of text.")
        tmp = p.with_name(f".{p.name}.mira-tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)
        expected = hashlib.sha256(data).hexdigest()
        verified = self._sha(p) == expected
        if not verified:
            raise ToolError("The file was written but reading it back didn't match.")
        return {"path": str(p), "bytes": len(data), "verified": True, "sha256": expected}

    def move_file(self, source: str, destination: str) -> dict:
        src = self._resolve(source)
        dst = self._resolve(destination, must_exist=False)
        if not src.is_file():
            raise ToolError(f"{source} is not a file.")
        if dst.is_dir():
            dst = dst / src.name
            dst = self._resolve(str(dst), must_exist=False)
        if dst.exists():
            raise ToolError(f"{dst} already exists.")
        if not dst.parent.is_dir():
            raise ToolError(f"The folder {dst.parent} doesn't exist.")
        digest = self._sha(src)
        shutil.move(src, dst)
        if src.exists() or not dst.exists() or self._sha(dst) != digest:
            raise ToolError("The move didn't complete as expected.")
        return {"from": str(src), "to": str(dst), "verified": True}

    def delete_file(self, path: str) -> dict:
        p = self._resolve(path)
        if self._is_root(p) or p.is_dir():
            raise ToolError("Only single files can be deleted, not folders.")
        send2trash(str(p))
        if p.exists():
            raise ToolError("The file is still there after deleting.")
        return {"path": str(p), "moved_to": "Recycle Bin", "verified": True}

    def open_app(self, name: str) -> dict:
        match = next((k for k in self.config.apps if k.lower() == name.strip().lower()), None)
        if match is None:
            raise ToolError(f"{name} isn't in your list of allowed apps.")
        program = self.config.apps[match]
        if not Path(program).exists():
            raise ToolError(f"{program} wasn't found on this computer.")
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        proc = subprocess.Popen(
            [program],
            close_fds=True,
            creationflags=flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {
            "app": match,
            "pid": proc.pid,
            "started": proc.poll() is None or proc.returncode == 0,
        }

    def open_url(self, url: str) -> dict:
        if not url.startswith(("http://", "https://")):
            raise ToolError("Only http and https links can be opened.")
        return {"url": url, "opened": bool(webbrowser.open(url, new=2))}

    def read_web_page(self, url: str) -> dict:
        if not self.config.browser:
            raise ToolError("Web page reading is turned off in the agent's config.")
        if not url.startswith(("http://", "https://")):
            raise ToolError("Only http and https pages can be read.")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise ToolError(
                "The browser extra isn't installed (pip install mira-agent[browser])."
            ) from exc
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(java_script_enabled=True)
                page.goto(url, timeout=20_000, wait_until="domcontentloaded")
                title = page.title()
                text = page.inner_text("body")[:MAX_PAGE_CHARS]
                final_url = page.url
            finally:
                browser.close()
        return {"url": final_url, "title": title, "text": text}

    # ---- dispatch -------------------------------------------------------------------------

    NAMES = (
        "list_allowed",
        "list_files",
        "read_file",
        "write_file",
        "move_file",
        "delete_file",
        "open_app",
        "open_url",
        "read_web_page",
    )

    def available(self) -> list[str]:
        names = list(self.NAMES)
        if not self.config.browser:
            names.remove("read_web_page")
        return names

    def call(self, name: str, args: dict) -> dict:
        if name not in self.available():
            raise ToolError(f"{name} isn't available on this computer.")
        fn = getattr(self, name)
        try:
            return fn(**args)
        except TypeError as exc:
            raise ToolError(f"Bad arguments for {name}.") from exc
        except PermissionError as exc:
            raise ToolError(f"Windows denied access: {exc.filename or ''}".strip()) from exc
        except OSError as exc:
            raise ToolError(f"{type(exc).__name__}: {exc.strerror or exc}") from exc
