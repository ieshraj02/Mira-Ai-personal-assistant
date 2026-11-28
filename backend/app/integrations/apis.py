"""Calendar and mail calls for Google (Calendar v3, Gmail v1) and Microsoft (Graph v1.0).

Both adapters return the same plain shapes so the task engine doesn't care which account it
talks to. Mail bodies are trimmed and handed to Claude as untrusted data by the engine.
"""

from __future__ import annotations

import base64
import html
import re
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any, Protocol

import httpx

from app.integrations.oauth import IntegrationError

MAX_BODY = 20_000
GOOGLE_CAL = "https://www.googleapis.com/calendar/v3"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GRAPH = "https://graph.microsoft.com/v1.0"


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", s)).strip()


def _check(r: httpx.Response, what: str) -> Any:
    if r.status_code == 401:
        raise IntegrationError("Access was removed or expired. Connect again.", reconnect=True)
    if r.status_code == 403:
        raise IntegrationError(
            f"Permission denied for {what}. Reconnect and allow the requested access."
        )
    if r.status_code == 404:
        raise IntegrationError(f"{what} not found.")
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {})
            msg = msg.get("message") if isinstance(msg, dict) else msg
        except ValueError:
            msg = r.text[:200]
        raise IntegrationError(f"{what} failed: {msg or r.status_code}")
    if r.status_code in (202, 204) or not r.content:
        return {}
    return r.json()


class MailCalendar(Protocol):
    async def list_events(self, start: datetime, end: datetime, limit: int) -> list[dict]: ...
    async def create_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        location: str | None,
        description: str | None,
        timezone: str | None,
    ) -> dict: ...
    async def search_mail(self, query: str, limit: int) -> list[dict]: ...
    async def read_mail(self, message_id: str) -> dict: ...
    async def create_draft(self, to: list[str], subject: str, body: str, cc: list[str]) -> dict: ...
    async def send_mail(self, to: list[str], subject: str, body: str, cc: list[str]) -> dict: ...


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


# ---- Google ------------------------------------------------------------------------------------


class GoogleApi:
    def __init__(self, http: httpx.AsyncClient, token: str, account: str | None) -> None:
        self.http = http
        self.h = {"Authorization": f"Bearer {token}"}
        self.account = account

    async def list_events(self, start: datetime, end: datetime, limit: int) -> list[dict]:
        r = await self.http.get(
            f"{GOOGLE_CAL}/calendars/primary/events",
            headers=self.h,
            params={
                "timeMin": _iso(start),
                "timeMax": _iso(end),
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": limit,
            },
        )
        items = _check(r, "Reading your calendar").get("items", [])
        return [
            {
                "id": e.get("id"),
                "title": e.get("summary") or "(no title)",
                "start": (e.get("start") or {}).get("dateTime")
                or (e.get("start") or {}).get("date"),
                "end": (e.get("end") or {}).get("dateTime") or (e.get("end") or {}).get("date"),
                "location": e.get("location"),
                "link": e.get("htmlLink"),
            }
            for e in items
        ]

    async def create_event(self, title, start, end, location, description, timezone) -> dict:
        body: dict[str, Any] = {
            "summary": title,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
        }
        if timezone:
            body["start"]["timeZone"] = body["end"]["timeZone"] = timezone
        if location:
            body["location"] = location
        if description:
            body["description"] = description
        r = await self.http.post(
            f"{GOOGLE_CAL}/calendars/primary/events", headers=self.h, json=body
        )
        e = _check(r, "Adding the event")
        # Verify: read it back.
        check = await self.http.get(
            f"{GOOGLE_CAL}/calendars/primary/events/{e['id']}", headers=self.h
        )
        verified = check.status_code == 200 and check.json().get("summary") == title
        return {"id": e["id"], "link": e.get("htmlLink"), "verified": verified}

    async def search_mail(self, query: str, limit: int) -> list[dict]:
        r = await self.http.get(
            f"{GMAIL}/messages", headers=self.h, params={"q": query, "maxResults": limit}
        )
        ids = [m["id"] for m in _check(r, "Searching mail").get("messages", [])]
        out = []
        for mid in ids:
            m = _check(
                await self.http.get(
                    f"{GMAIL}/messages/{mid}",
                    headers=self.h,
                    params=[
                        ("format", "metadata"),
                        ("metadataHeaders", "From"),
                        ("metadataHeaders", "Subject"),
                        ("metadataHeaders", "Date"),
                    ],
                ),
                "Reading a message",
            )
            hdr = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
            out.append(
                {
                    "id": mid,
                    "from": hdr.get("from"),
                    "subject": hdr.get("subject"),
                    "date": hdr.get("date"),
                    "snippet": html.unescape(m.get("snippet", "")),
                }
            )
        return out

    @staticmethod
    def _body(part: dict) -> tuple[str, str]:
        """Depth-first: prefer text/plain, fall back to text/html."""
        plain, rich = "", ""
        stack = [part]
        while stack:
            p = stack.pop(0)
            data = (p.get("body") or {}).get("data")
            mime = p.get("mimeType", "")
            if data and mime == "text/plain" and not plain:
                plain = base64.urlsafe_b64decode(data + "===").decode("utf-8", "replace")
            elif data and mime == "text/html" and not rich:
                rich = base64.urlsafe_b64decode(data + "===").decode("utf-8", "replace")
            stack.extend(p.get("parts", []) or [])
        return plain, rich

    async def read_mail(self, message_id: str) -> dict:
        m = _check(
            await self.http.get(
                f"{GMAIL}/messages/{message_id}", headers=self.h, params={"format": "full"}
            ),
            "That message",
        )
        payload = m.get("payload", {})
        hdr = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        plain, rich = self._body(payload)
        text = plain or _strip_html(rich)
        return {
            "id": message_id,
            "from": hdr.get("from"),
            "to": hdr.get("to"),
            "subject": hdr.get("subject"),
            "date": hdr.get("date"),
            "text": text[:MAX_BODY],
            "truncated": len(text) > MAX_BODY,
        }

    def _raw(self, to: list[str], subject: str, body: str, cc: list[str]) -> str:
        msg = EmailMessage()
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = subject
        msg.set_content(body)
        return base64.urlsafe_b64encode(msg.as_bytes()).decode()

    async def create_draft(self, to, subject, body, cc) -> dict:
        r = await self.http.post(
            f"{GMAIL}/drafts",
            headers=self.h,
            json={"message": {"raw": self._raw(to, subject, body, cc)}},
        )
        d = _check(r, "Saving the draft")
        return {"draft_id": d.get("id"), "saved_in": "Gmail drafts", "verified": bool(d.get("id"))}

    async def send_mail(self, to, subject, body, cc) -> dict:
        r = await self.http.post(
            f"{GMAIL}/messages/send", headers=self.h, json={"raw": self._raw(to, subject, body, cc)}
        )
        m = _check(r, "Sending the email")
        return {
            "message_id": m.get("id"),
            "verified": "SENT" in (m.get("labelIds") or []),
        }


# ---- Microsoft ---------------------------------------------------------------------------------


def _people(addresses: list[str]) -> list[dict]:
    return [{"emailAddress": {"address": a}} for a in addresses]


def _addr(x: dict | None) -> str | None:
    if not x:
        return None
    e = x.get("emailAddress") or {}
    name, addr = e.get("name"), e.get("address")
    return f"{name} <{addr}>" if name and addr and name != addr else addr or name


class MicrosoftApi:
    def __init__(self, http: httpx.AsyncClient, token: str, account: str | None) -> None:
        self.http = http
        self.h = {"Authorization": f"Bearer {token}"}
        self.account = account

    async def list_events(self, start: datetime, end: datetime, limit: int) -> list[dict]:
        r = await self.http.get(
            f"{GRAPH}/me/calendarView",
            headers={**self.h, "Prefer": 'outlook.timezone="UTC"'},
            params={
                "startDateTime": _iso(start),
                "endDateTime": _iso(end),
                "$top": limit,
                "$orderby": "start/dateTime",
                "$select": "id,subject,start,end,location,webLink",
            },
        )
        items = _check(r, "Reading your calendar").get("value", [])
        return [
            {
                "id": e.get("id"),
                "title": e.get("subject") or "(no title)",
                "start": (e.get("start") or {}).get("dateTime", "") + "Z",
                "end": (e.get("end") or {}).get("dateTime", "") + "Z",
                "location": (e.get("location") or {}).get("displayName") or None,
                "link": e.get("webLink"),
            }
            for e in items
        ]

    async def create_event(self, title, start, end, location, description, timezone) -> dict:
        # Sent in UTC, which Graph always accepts; Outlook shows it in the user's own zone.
        fmt = "%Y-%m-%dT%H:%M:%S"
        body: dict[str, Any] = {
            "subject": title,
            "start": {"dateTime": start.astimezone(UTC).strftime(fmt), "timeZone": "UTC"},
            "end": {"dateTime": end.astimezone(UTC).strftime(fmt), "timeZone": "UTC"},
        }
        if location:
            body["location"] = {"displayName": location}
        if description:
            body["body"] = {"contentType": "text", "content": description}
        e = _check(
            await self.http.post(f"{GRAPH}/me/events", headers=self.h, json=body),
            "Adding the event",
        )
        check = await self.http.get(
            f"{GRAPH}/me/events/{e['id']}", headers=self.h, params={"$select": "subject"}
        )
        verified = check.status_code == 200 and check.json().get("subject") == title
        return {"id": e["id"], "link": e.get("webLink"), "verified": verified}

    async def search_mail(self, query: str, limit: int) -> list[dict]:
        params: dict[str, Any] = {
            "$top": limit,
            "$select": "id,subject,from,receivedDateTime,bodyPreview",
        }
        if query.strip():
            params["$search"] = '"' + query.replace('"', " ") + '"'
        else:
            params["$orderby"] = "receivedDateTime desc"
        r = await self.http.get(f"{GRAPH}/me/messages", headers=self.h, params=params)
        return [
            {
                "id": m.get("id"),
                "from": _addr(m.get("from")),
                "subject": m.get("subject"),
                "date": m.get("receivedDateTime"),
                "snippet": m.get("bodyPreview"),
            }
            for m in _check(r, "Searching mail").get("value", [])
        ]

    async def read_mail(self, message_id: str) -> dict:
        m = _check(
            await self.http.get(
                f"{GRAPH}/me/messages/{message_id}",
                headers={**self.h, "Prefer": 'outlook.body-content-type="text"'},
                params={"$select": "subject,from,toRecipients,receivedDateTime,body"},
            ),
            "That message",
        )
        body = m.get("body") or {}
        text = body.get("content") or ""
        if body.get("contentType", "").lower() == "html":
            text = _strip_html(text)
        return {
            "id": message_id,
            "from": _addr(m.get("from")),
            "to": ", ".join(filter(None, (_addr(x) for x in m.get("toRecipients") or []))),
            "subject": m.get("subject"),
            "date": m.get("receivedDateTime"),
            "text": text[:MAX_BODY],
            "truncated": len(text) > MAX_BODY,
        }

    def _message(self, to, subject, body, cc) -> dict:
        msg = {
            "subject": subject,
            "body": {"contentType": "Text", "content": body},
            "toRecipients": _people(to),
        }
        if cc:
            msg["ccRecipients"] = _people(cc)
        return msg

    async def create_draft(self, to, subject, body, cc) -> dict:
        d = _check(
            await self.http.post(
                f"{GRAPH}/me/messages", headers=self.h, json=self._message(to, subject, body, cc)
            ),
            "Saving the draft",
        )
        return {
            "draft_id": d.get("id"),
            "saved_in": "Outlook drafts",
            "verified": bool(d.get("id")),
        }

    async def send_mail(self, to, subject, body, cc) -> dict:
        r = await self.http.post(
            f"{GRAPH}/me/sendMail",
            headers=self.h,
            json={"message": self._message(to, subject, body, cc), "saveToSentItems": True},
        )
        _check(r, "Sending the email")
        # Graph answers 202 Accepted: queued for delivery, with no message id to read back.
        return {"accepted": r.status_code == 202, "verified": r.status_code == 202}


def api_for(
    provider: str, http: httpx.AsyncClient, token: str, account: str | None
) -> MailCalendar:
    return (GoogleApi if provider == "google" else MicrosoftApi)(http, token, account)
