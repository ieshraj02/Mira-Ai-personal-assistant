"""Agent safety rules. These run on any OS; Windows-specific behaviour (Recycle Bin, app
launching with real Windows programs) still needs a check on a Windows machine."""

import os
import sys

import pytest

from mira_agent.config import Config, parse
from mira_agent.main import Session
from mira_agent.tools import ToolError, Tools


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # send2trash's trash folder on Linux
    data_home = tmp_path / "home" / ".local" / "share"
    data_home.mkdir(parents=True)
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    root = tmp_path / "allowed"
    root.mkdir()
    outside = tmp_path / "secret"
    outside.mkdir()
    (outside / "passwords.txt").write_text("hunter2")
    cfg = Config(allowed_folders=[root.resolve()], apps={"Echo": sys.executable})
    return Tools(cfg), root, outside


def test_paths_must_stay_inside_allowed_folders(setup):
    tools, root, outside = setup
    for bad in (
        str(outside / "passwords.txt"),
        str(root / ".." / "secret" / "passwords.txt"),
        "/etc/passwd",
    ):
        with pytest.raises(ToolError, match="outside"):
            tools.call("read_file", {"path": bad})
    # A symlink inside the allowed folder that points outside is refused too.
    link = root / "sneaky.txt"
    try:
        link.symlink_to(outside / "passwords.txt")
    except OSError:
        pytest.skip("symlinks not permitted here")
    with pytest.raises(ToolError, match="outside"):
        tools.call("read_file", {"path": str(link)})
    with pytest.raises(ToolError, match="outside"):
        tools.call("write_file", {"path": str(outside / "new.txt"), "content": "x"})


def test_write_read_move_delete_with_verification(setup):
    tools, root, _ = setup
    r = tools.call("write_file", {"path": str(root / "todo.txt"), "content": "milk\n"})
    assert r["verified"] and r["bytes"] == 5
    with pytest.raises(ToolError, match="already exists"):
        tools.call("write_file", {"path": str(root / "todo.txt"), "content": "eggs"})
    tools.call("write_file", {"path": "todo.txt", "content": "eggs", "overwrite": True})  # relative
    assert tools.call("read_file", {"path": str(root / "todo.txt")})["text"] == "eggs"
    (root / "sub").mkdir()
    m = tools.call(
        "move_file", {"source": str(root / "todo.txt"), "destination": str(root / "sub")}
    )
    assert m["verified"] and (root / "sub" / "todo.txt").exists()
    listing = tools.call("list_files", {"path": str(root)})
    assert [e["name"] for e in listing["entries"]] == ["sub"]
    with pytest.raises(ToolError, match="not folders"):
        tools.call("delete_file", {"path": str(root / "sub")})
    d = tools.call("delete_file", {"path": str(root / "sub" / "todo.txt")})
    assert d["verified"] and not (root / "sub" / "todo.txt").exists()


def test_binary_and_size_limits(setup):
    tools, root, _ = setup
    (root / "img.bin").write_bytes(b"\x89PNG\x00\x00")
    with pytest.raises(ToolError, match="not a text file"):
        tools.call("read_file", {"path": str(root / "img.bin")})
    (root / "big.txt").write_text("x" * (300 * 1024))
    with pytest.raises(ToolError, match="limit"):
        tools.call("read_file", {"path": str(root / "big.txt")})


def test_apps_and_urls_are_allowlisted(setup):
    tools, _, _ = setup
    with pytest.raises(ToolError, match="allowed apps"):
        tools.call("open_app", {"name": "cmd"})
    with pytest.raises(ToolError, match="http"):
        tools.call("open_url", {"url": "file:///etc/passwd"})
    with pytest.raises(ToolError, match="isn't available"):
        tools.call("read_web_page", {"url": "https://example.com"})  # browser off
    with pytest.raises(ToolError, match="isn't available"):
        tools.call("run_shell", {"cmd": "rm -rf /"})
    with pytest.raises(ToolError, match="Bad arguments"):
        tools.call("read_file", {"path": "a", "evil": True})


def test_config_parsing(tmp_path):
    cfg = parse(
        f'server = "https://mira.example.com"\nallowed_folders = ["{tmp_path.as_posix()}"]\n'
        'browser = true\n[apps]\nNotepad = "C:/Windows/notepad.exe"\n'
    )
    assert cfg.ws_url == "wss://mira.example.com/api/v1/ws"
    assert cfg.allowed_folders == [tmp_path.resolve()] and cfg.apps == {
        "Notepad": "C:/Windows/notepad.exe"
    }
    with pytest.raises(ValueError):
        parse('server = "ftp://x"')


async def test_session_protocol(setup):
    tools, root, outside = setup
    sent = []

    async def send(m):
        sent.append(m)

    s = Session(tools, send)
    hello = s.hello("Desk PC")
    assert hello["type"] == "agent.hello" and "write_file" in hello["tools"]
    assert hello["info"]["folders"] == [str(root.resolve())]
    await s.handle({"type": "agent.call", "call_id": "c1", "tool": "list_allowed", "args": {}})
    await s.handle(
        {
            "type": "agent.call",
            "call_id": "c2",
            "tool": "read_file",
            "args": {"path": str(outside / "passwords.txt")},
        }
    )
    assert sent[0] == {
        "type": "agent.result",
        "call_id": "c1",
        "ok": True,
        "result": tools.list_allowed(),
    }
    assert (
        sent[1]["ok"] is False and "outside" in sent[1]["error"] and "hunter2" not in str(sent[1])
    )
    assert os.path.exists(outside / "passwords.txt")
