"""Phase 7: reminders (API, delivery loop, repeats across daylight saving, task tool)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.models import Reminder
from app.reminders.service import next_occurrence
from tests.conftest import add_key, bearer
from tests.fakes import final, tool_use

API = "/api/v1"


def iso(dt: datetime) -> str:
    return dt.isoformat()


def test_daily_repeat_keeps_local_time_across_dst():
    # London leaves summer time on 2026-10-25: 09:00 BST is 08:00 UTC, 09:00 GMT is 09:00 UTC.
    first = datetime(2026, 10, 24, 8, 0, tzinfo=UTC)
    nxt = next_occurrence(first, "daily", "Europe/London", first)
    assert nxt == datetime(2026, 10, 25, 9, 0, tzinfo=UTC)


def test_weekday_and_weekly_repeats():
    friday = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
    assert next_occurrence(friday, "weekdays", "UTC", friday).weekday() == 0  # Monday
    assert next_occurrence(friday, "weekly", "UTC", friday) == friday + timedelta(days=7)
    # Long downtime: skips to the first repeat in the future, not one per missed day.
    later = friday + timedelta(days=10, hours=1)
    assert next_occurrence(friday, "daily", "UTC", later) == friday + timedelta(days=11)


async def test_create_list_validate_cancel(client, registered):
    h = bearer(registered)
    soon = datetime.now(UTC) + timedelta(hours=2)
    r = await client.post(
        f"{API}/reminders",
        json={"text": "  Call   the dentist ", "due_at": iso(soon), "timezone": "Europe/Paris"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    rem = r.json()
    assert rem["text"] == "Call the dentist" and rem["status"] == "scheduled"

    bad_zone = await client.post(
        f"{API}/reminders",
        json={"text": "x", "due_at": iso(soon), "timezone": "Mars/Base"},
        headers=h,
    )
    assert bad_zone.status_code == 400 and "time zone" in bad_zone.json()["detail"]
    past = await client.post(
        f"{API}/reminders",
        json={"text": "x", "due_at": iso(datetime.now(UTC) - timedelta(hours=1))},
        headers=h,
    )
    assert past.status_code == 400 and "passed" in past.json()["detail"]
    naive = await client.post(
        f"{API}/reminders", json={"text": "x", "due_at": "2030-01-01T09:00:00"}, headers=h
    )
    assert naive.status_code == 422  # a time without an offset is ambiguous

    listed = (await client.get(f"{API}/reminders", headers=h)).json()
    assert [x["id"] for x in listed] == [rem["id"]]
    gone = await client.delete(f"{API}/reminders/{rem['id']}", headers=h)
    assert gone.json()["status"] == "cancelled"
    assert (await client.get(f"{API}/reminders", headers=h)).json() == []


async def test_delivery_alert_ack_and_repeat(client, registered, app, db, monkeypatch):
    h = bearer(registered)
    soon = datetime.now(UTC) + timedelta(minutes=5)
    one = (
        await client.post(
            f"{API}/reminders", json={"text": "Stretch", "due_at": iso(soon)}, headers=h
        )
    ).json()
    daily = (
        await client.post(
            f"{API}/reminders",
            json={"text": "Pills", "due_at": iso(soon), "timezone": "UTC", "repeat": "daily"},
            headers=h,
        )
    ).json()
    old = (
        await client.post(f"{API}/reminders", json={"text": "Old", "due_at": iso(soon)}, headers=h)
    ).json()

    # Make them due: two a minute ago, one a day ago (server was off).
    await db.execute(
        update(Reminder)
        .where(Reminder.id.in_([one["id"], daily["id"]]))
        .values(due_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db.execute(
        update(Reminder)
        .where(Reminder.id == old["id"])
        .values(due_at=datetime.now(UTC) - timedelta(days=1))
    )
    await db.commit()

    sent = []

    async def capture(user_id, event, exclude=None):
        sent.append(event)

    monkeypatch.setattr(app.state.hub, "publish", capture)
    assert await app.state.reminders.tick() == 3
    assert await app.state.reminders.tick() == 0  # delivered once only

    fired = {e["text"]: e for e in sent if e["type"] == "reminder"}
    assert set(fired) == {"Stretch", "Pills", "Old"}
    assert fired["Old"]["late"] is True and fired["Stretch"]["late"] is False
    assert {"type": "sync", "entity": "reminders"} in sent

    db.expire_all()
    rows = {r.text: r for r in await db.scalars(select(Reminder))}
    assert rows["Stretch"].status == "done"
    assert rows["Old"].status == "missed"
    assert rows["Pills"].status == "scheduled" and rows["Pills"].due_at > datetime.now(UTC)

    alerts = (await client.get(f"{API}/reminders/alerts", headers=h)).json()
    assert {a["text"] for a in alerts} == {"Stretch", "Pills", "Old"}
    await client.post(f"{API}/reminders/{one['id']}/ack", headers=h)
    alerts = (await client.get(f"{API}/reminders/alerts", headers=h)).json()
    assert {a["text"] for a in alerts} == {"Pills", "Old"}
    assert {"type": "reminder.ack", "id": one["id"]} in sent


async def test_other_users_reminders_are_invisible(client, registered):
    soon = datetime.now(UTC) + timedelta(hours=1)
    mine = (
        await client.post(
            f"{API}/reminders",
            json={"text": "Mine", "due_at": iso(soon)},
            headers=bearer(registered),
        )
    ).json()
    other = (
        await client.post(
            f"{API}/auth/register",
            json={"username": "kim", "email": "kim@example.com", "password": "another long pass"},
        )
    ).json()
    assert (await client.get(f"{API}/reminders", headers=bearer(other))).json() == []
    r = await client.delete(f"{API}/reminders/{mine['id']}", headers=bearer(other))
    assert r.status_code == 404


async def test_task_sets_reminder_in_users_time_zone(client, registered, fake, app, db):
    await add_key(client, registered, "anthropic")
    when = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    local = when.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    fake.tool_turns = [
        tool_use("create_reminder", {"text": "Submit the report", "due_at": local.isoformat()}),
        final("Reminder set for tomorrow."),
    ]
    r = await client.post(
        f"{API}/tasks",
        json={"request": "remind me tomorrow to submit the report", "timezone": "Asia/Kolkata"},
        headers=bearer(registered),
    )
    await app.state.tasks.drain()
    t = (await client.get(f"{API}/tasks/{r.json()['id']}", headers=bearer(registered))).json()
    assert t["status"] == "completed", t
    assert t["approvals"] == []  # a reminder is a small, undoable change
    step = t["steps"][0]
    assert step["status"] == "succeeded" and step["result"]["result"]["verified"] is True

    rem = await db.scalar(select(Reminder))
    assert rem.source == "task" and rem.timezone == "Asia/Kolkata" and rem.due_at == when
    # The planner was told the user's zone.
    assert "Asia/Kolkata" in fake.tool_calls[0]["system"]
    # Without a connected account, no calendar or mail tools are offered.
    offered = {t["name"] for t in fake.tool_calls[0]["tools"]}
    assert "create_reminder" in offered and "send_email" not in offered


def test_legacy_zone_names_from_browsers_are_accepted():
    # Chromium reports India as "Asia/Calcutta"; it needs the tzdata package's alias links.
    from app.reminders.service import zone

    noon = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert noon.astimezone(zone("Asia/Calcutta")).utcoffset() == timedelta(hours=5, minutes=30)
