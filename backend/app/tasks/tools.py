"""The tools MIRA may use for tasks, with their risk level and where they run.

Risk levels:
  read           looks at something; never needs approval
  write          small, easily undone change (open an app or a web page, save a memory, set a
                 reminder, add a calendar event, save an email draft); runs without asking
                 unless the user turned on "confirm every action"
  consequential  changes or removes the user's files, or sends something to other people;
                 always needs the user's approval

"agent" tools run on the user's own computer through the MIRA desktop agent, which enforces
its own allowlist (folders, apps) on top of these rules. Tools that need a connected Google or
Microsoft account are only offered once one is connected.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, model_validator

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


WHEN = "ISO 8601 with the user's UTC offset, e.g. 2026-12-01T09:00:00+01:00"


class ReminderArgs(_Args):
    text: str = Field(min_length=1, max_length=500, description="What to remind the user about.")
    due_at: AwareDatetime = Field(description=f"When to remind, {WHEN}.")
    repeat: Literal["daily", "weekdays", "weekly"] | None = Field(
        None, description="Repeat at the same local time. Omit for a one-off reminder."
    )


class ReminderIdArgs(_Args):
    reminder_id: uuid.UUID


class _AccountArgs(_Args):
    account: Literal["google", "microsoft"] | None = Field(
        None, description="Which connected account to use. Omit when only one is connected."
    )


class EventsArgs(_AccountArgs):
    start: AwareDatetime | None = Field(None, description=f"From when ({WHEN}); default now.")
    days: int = Field(7, ge=1, le=60, description="How many days to look ahead.")
    limit: int = Field(20, ge=1, le=50)


class EventArgs(_AccountArgs):
    title: str = Field(min_length=1, max_length=200)
    start: AwareDatetime = Field(description=WHEN)
    end: AwareDatetime = Field(description=WHEN)
    location: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=4000)

    @model_validator(mode="after")
    def _order(self) -> EventArgs:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if self.end - self.start > timedelta(days=14):
            raise ValueError("events can be at most 14 days long")
        return self


class MailSearchArgs(_AccountArgs):
    query: str = Field(
        "",
        max_length=300,
        description="Search words. For Google, Gmail search syntax works (from:, newer_than:2d). "
        "Empty: the latest messages.",
    )
    limit: int = Field(10, ge=1, le=20)


class MailIdArgs(_AccountArgs):
    message_id: str = Field(min_length=1, max_length=300)


class MailArgs(_AccountArgs):
    to: list[EmailStr] = Field(min_length=1, max_length=20)
    cc: list[EmailStr] = Field(default_factory=list, max_length=20)
    subject: str = Field(max_length=300)
    body: str = Field(min_length=1, max_length=50_000, description="Plain text.")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[_Args]
    risk: Risk
    where: Literal["server", "agent"]
    # "integration": only offered when a Google or Microsoft account is connected.
    requires: Literal["integration"] | None = None
    # Output written by other people (mail, invitations): wrapped as untrusted data.
    untrusted_output: bool = False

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
            "create_reminder",
            "Set a reminder. MIRA notifies the user on their devices at that time.",
            ReminderArgs,
            "write",
            "server",
        ),
        Tool("list_reminders", "List the user's upcoming reminders.", NoArgs, "read", "server"),
        Tool("cancel_reminder", "Cancel a reminder by id.", ReminderIdArgs, "write", "server"),
        Tool(
            "calendar_events",
            "List events on the user's primary calendar.",
            EventsArgs,
            "read",
            "server",
            requires="integration",
            untrusted_output=True,
        ),
        Tool(
            "create_event",
            "Add an event to the user's own calendar (no attendees are invited). "
            "Verified by reading it back.",
            EventArgs,
            "write",
            "server",
            requires="integration",
        ),
        Tool(
            "search_email",
            "Search the user's mailbox. Returns sender, subject, date and a short preview.",
            MailSearchArgs,
            "read",
            "server",
            requires="integration",
            untrusted_output=True,
        ),
        Tool(
            "read_email",
            "Read one email by id (from search_email).",
            MailIdArgs,
            "read",
            "server",
            requires="integration",
            untrusted_output=True,
        ),
        Tool(
            "draft_email",
            "Save an email as a draft in the user's mailbox without sending it.",
            MailArgs,
            "write",
            "server",
            requires="integration",
        ),
        Tool(
            "send_email",
            "Send an email from the user's account. Always shown to the user for approval first.",
            MailArgs,
            "consequential",
            "server",
            requires="integration",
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
        case "create_reminder":
            again = f", repeating {a['repeat']}" if a.get("repeat") else ""
            return f"Set a reminder for {_when(a.get('due_at'))}{again}: {a.get('text')}"
        case "cancel_reminder":
            return "Cancel a reminder"
        case "create_event":
            return (
                f"Add \u201c{a.get('title')}\u201d to your calendar, "
                f"{_when(a.get('start'))} to {_when(a.get('end'))}"
            )
        case "draft_email":
            return f"Save a draft to {', '.join(a.get('to') or [])}: {a.get('subject')}"
        case "send_email":
            cc = f" (cc {', '.join(a['cc'])})" if a.get("cc") else ""
            return f"Send an email to {', '.join(a.get('to') or [])}{cc}: {a.get('subject')}"
    return f"{tool.name} {args}"


def _when(value: object) -> str:
    """Readable time for approval cards, keeping the user's own offset."""
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return str(value)
    return dt.strftime("%a %d %b %Y, %H:%M") + (dt.strftime(" %z") if dt.utcoffset() else " UTC")
