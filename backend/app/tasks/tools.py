"""The tools MIRA may use for tasks, with their risk level and where they run.

Risk levels:
  read           looks at something; never needs approval
  write          small, easily undone change (open an app or a web page, save a memory);
                 runs without asking unless the user turned on "confirm every action"
  consequential  changes or removes the user's files; always needs the user's approval

"agent" tools run on the user's own computer through the MIRA desktop agent, which enforces
its own allowlist (folders, apps) on top of these rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Risk = Literal["read", "write", "consequential"]


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_Args):
    pass


class RememberArgs(_Args):
    content: str = Field(min_length=2, max_length=500, description="Short third-person fact.")
    category: Literal["preference", "project", "fact", "plan", "command", "style"] = "fact"


class AppArgs(_Args):
    name: str = Field(
        min_length=1, max_length=60, description="App name from the agent's allowlist."
    )


class PathArgs(_Args):
    path: str = Field(min_length=1, max_length=500, description="Path inside an allowed folder.")


class WriteArgs(_Args):
    path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=200_000)
    overwrite: bool = Field(False, description="Replace the file if it exists.")


class MoveArgs(_Args):
    source: str = Field(min_length=1, max_length=500)
    destination: str = Field(min_length=1, max_length=500)


class UrlArgs(_Args):
    url: str = Field(pattern=r"^https?://", max_length=2000)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[_Args]
    risk: Risk
    where: Literal["server", "agent"]

    def schema(self) -> dict:
        s = self.args.model_json_schema()
        s.pop("title", None)
        for prop in s.get("properties", {}).values():
            prop.pop("title", None)
        return s

    def api_definition(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.schema(),
            # Streamed requests: inputs arrive unbuffered, so the engine validates every input.
            "eager_input_streaming": True,
        }


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool(
            "current_time", "Current date and time on the server (UTC).", NoArgs, "read", "server"
        ),
        Tool(
            "remember",
            "Save a durable fact about the user to long-term memory.",
            RememberArgs,
            "write",
            "server",
        ),
        Tool(
            "list_allowed",
            "List the folders and apps the user allows on their computer, and whether a "
            "browser is available.",
            NoArgs,
            "read",
            "agent",
        ),
        Tool("open_app", "Launch an app from the user's allowlist.", AppArgs, "write", "agent"),
        Tool(
            "list_files",
            "List a folder's contents (names, sizes, dates).",
            PathArgs,
            "read",
            "agent",
        ),
        Tool("read_file", "Read a text file (up to 200 KB).", PathArgs, "read", "agent"),
        Tool(
            "write_file",
            "Create a text file, or replace one when overwrite is true. "
            "Verified by reading it back.",
            WriteArgs,
            "consequential",
            "agent",
        ),
        Tool(
            "move_file",
            "Move or rename a file inside the allowed folders.",
            MoveArgs,
            "consequential",
            "agent",
        ),
        Tool("delete_file", "Move a file to the Recycle Bin.", PathArgs, "consequential", "agent"),
        Tool(
            "open_url", "Open a web page in the user's default browser.", UrlArgs, "write", "agent"
        ),
        Tool(
            "read_web_page",
            "Load a web page in a headless browser on the user's computer and return its text.",
            UrlArgs,
            "read",
            "agent",
        ),
    ]
}


def needs_approval(tool: Tool, confirm_everything: bool) -> bool:
    if tool.risk == "consequential":
        return True
    return tool.risk == "write" and confirm_everything


def describe(tool: Tool, args: dict) -> str:
    """Plain-language description shown on the approval card."""
    a = args
    match tool.name:
        case "write_file":
            verb = "Replace" if a.get("overwrite") else "Create"
            return f"{verb} the file {a.get('path')} ({len(a.get('content', ''))} characters)"
        case "move_file":
            return f"Move {a.get('source')} to {a.get('destination')}"
        case "delete_file":
            return f"Move {a.get('path')} to the Recycle Bin"
        case "open_app":
            return f"Open the app {a.get('name')}"
        case "open_url":
            return f"Open {a.get('url')} in your browser"
        case "remember":
            return f"Remember: {a.get('content')}"
    return f"{tool.name} {args}"
