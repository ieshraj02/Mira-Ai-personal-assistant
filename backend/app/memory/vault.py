"""Optional Obsidian vault as an editable memory store.

Each memory is a Markdown note with YAML frontmatter, under `<vault>/MIRA Memory/<Category>/`.
PostgreSQL + pgvector stays the search index; `sync()` reconciles both directions:

- a note edited in Obsidian updates the memory (and its embedding);
- a new note in the folder (no `mira_id` yet) becomes a memory, and gets an id written back;
- a note deleted in Obsidian deletes the memory; a memory deleted in MIRA deletes the note;
- memories added or changed in MIRA are written out as notes.

When both sides changed since the last sync, the most recent edit wins. Sync state (hashes of
what was last written/read) lives in `<vault>/MIRA Memory/.mira-sync.json`.

Cheap by design: a sync only runs when a file's mtime/size or the memory table changed, and
no file watcher thread is used (a periodic stat scan is enough for a personal vault).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.types import ProviderError
from app.memory import service
from app.memory.embeddings import Embedder
from app.models import Memory
from app.models.memory import MEMORY_CATEGORIES

FOLDER = "MIRA Memory"
STATE_FILE = ".mira-sync.json"
MAX_NOTE_BYTES = 20_000
MAX_NOTES = 5000


class VaultError(ValueError):
    pass


def resolve_vault(path: str | None, roots: list[Path], user_id: uuid.UUID) -> Path:
    """The vault directory for a user. Custom paths must sit inside a server-allowed root so a
    user can't point MIRA at arbitrary folders on the server."""
    if not roots:
        raise VaultError("No vault roots are configured on the server (MIRA_VAULT_ROOTS).")
    target = (Path(path).expanduser() if path else roots[0] / str(user_id)).resolve()
    for root in roots:
        r = root.resolve()
        if target == r or r in target.parents:
            return target
    raise VaultError(
        "That folder is outside the folders this server allows for vaults. "
        "Ask the server admin to add it to MIRA_VAULT_ROOTS."
    )


def _slug(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    s = re.sub(r"[\s_]+", "-", s)[:50].strip("-")
    return s or "memory"


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat(timespec="seconds") if dt else None


def _stamp(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat() if dt else None


def _parse_dt(v) -> datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=UTC)
    try:
        d = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def render(m: Memory) -> str:
    front = {
        "mira_id": str(m.id),
        "category": m.category,
        "importance": round(float(m.importance), 2),
        "status": m.status,
        "source": m.source,
        "created": _iso(m.created_at),
        "updated": _iso(m.updated_at),
        "expires": _iso(m.expires_at),
        "tags": ["mira", f"mira/{m.category}"],
    }
    return (
        "---\n"
        + yaml.safe_dump(front, sort_keys=False, allow_unicode=True)
        + "---\n\n"
        + m.content
        + "\n"
    )


@dataclass
class Note:
    path: Path
    text: str
    meta: dict
    body: str

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def parse(path: Path, text: str) -> Note:
    meta: dict = {}
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            try:
                loaded = yaml.safe_load(text[3:end])
                meta = loaded if isinstance(loaded, dict) else {}
            except yaml.YAMLError:
                meta = {}
            body = text[end + 4 :]
    return Note(path, text, meta, " ".join(body.split()))


def _fields(note: Note) -> dict:
    cat = note.meta.get("category")
    if cat not in MEMORY_CATEGORIES:
        # A new note dropped into a category folder takes that folder's category.
        folder = note.path.parent.name.lower()
        cat = folder if folder in MEMORY_CATEGORIES else "fact"
    try:
        imp = max(0.0, min(1.0, float(note.meta.get("importance", 0.6))))
    except (TypeError, ValueError):
        imp = 0.6
    status = (
        note.meta.get("status") if note.meta.get("status") in ("active", "pending") else "active"
    )
    return {
        "content": note.body[:1000],
        "category": cat,
        "importance": imp,
        "status": status,
        "expires_at": _parse_dt(note.meta.get("expires")),
    }


@dataclass
class SyncResult:
    written: int = 0
    imported: int = 0
    updated: int = 0
    deleted_notes: int = 0
    deleted_memories: int = 0
    skipped: list[str] = field(default_factory=list)

    def changed(self) -> bool:
        return any(
            (self.written, self.imported, self.updated, self.deleted_notes, self.deleted_memories)
        )


def fingerprint(vault: Path) -> tuple[int, int, float]:
    """(number of notes, total size, newest mtime): cheap change detection without reading."""
    base = vault / FOLDER
    n = size = 0
    newest = 0.0
    if not base.is_dir():
        return (0, 0, 0.0)
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for f in filenames:
            if f.endswith(".md"):
                st = os.stat(os.path.join(dirpath, f), follow_symlinks=False)
                n += 1
                size += st.st_size
                newest = max(newest, st.st_mtime)
    return (n, size, newest)


async def db_fingerprint(session: AsyncSession, user_id: uuid.UUID) -> tuple[int, str | None]:
    row = (
        await session.execute(
            select(func.count(), func.max(Memory.updated_at)).where(Memory.user_id == user_id)
        )
    ).one()
    return (row[0], _stamp(row[1]))


def _scan(base: Path) -> tuple[list[Note], list[str]]:
    notes: list[Note] = []
    skipped: list[str] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for f in sorted(filenames):
            if not f.endswith(".md"):
                continue
            p = Path(dirpath) / f
            if p.is_symlink() or base.resolve() not in p.resolve().parents:
                skipped.append(f"{f}: symlinks are ignored")
                continue
            if p.stat().st_size > MAX_NOTE_BYTES:
                skipped.append(f"{f}: larger than {MAX_NOTE_BYTES // 1000} KB")
                continue
            try:
                notes.append(parse(p, p.read_text(encoding="utf-8")))
            except UnicodeDecodeError:
                skipped.append(f"{f}: not UTF-8 text")
            if len(notes) >= MAX_NOTES:
                return notes, skipped
    return notes, skipped


def _write(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return hashlib.sha256(text.encode()).hexdigest()


def _path_for(base: Path, m: Memory, taken: set[Path]) -> Path:
    folder = base / m.category.capitalize()
    p = folder / f"{_slug(m.content)}.md"
    if p in taken or p.exists():
        p = folder / f"{_slug(m.content)}-{str(m.id)[:8]}.md"
    return p


async def sync(
    session: AsyncSession, embedder: Embedder | None, user_id: uuid.UUID, vault: Path
) -> SyncResult:
    base = vault / FOLDER
    base.mkdir(parents=True, exist_ok=True)
    state_path = base / STATE_FILE
    try:
        state: dict = json.loads(state_path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    known: dict[str, dict] = state.get("notes", {})
    res = SyncResult()
    notes, res.skipped = _scan(base)

    memories = {
        str(m.id): m
        for m in await session.scalars(
            select(Memory).where(Memory.user_id == user_id).limit(MAX_NOTES)
        )
    }
    by_id: dict[str, Note] = {}
    new_notes: list[Note] = []
    for n in notes:
        mid = str(n.meta.get("mira_id") or "")
        if mid and mid not in by_id:
            by_id[mid] = n
        else:
            new_notes.append(n)

    new_state: dict[str, dict] = {}
    taken = {n.path for n in notes}

    async def embed(text: str):
        if embedder is None:
            return None, None
        try:
            return (await embedder.embed([text]))[0], embedder.model
        except ProviderError:
            return None, None

    # Notes that carry an id.
    for mid, note in by_id.items():
        m = memories.get(mid)
        prev = known.get(mid)
        if m is None:
            if prev is not None:
                # Deleted in MIRA since the last sync: remove the note too.
                note.path.unlink(missing_ok=True)
                res.deleted_notes += 1
            else:
                new_notes.append(note)  # id from elsewhere (copied note): import as new
            continue
        file_changed = prev is None or prev.get("hash") != note.digest
        db_changed = prev is None or prev.get("db_updated") != _stamp(m.updated_at)
        file_time = datetime.fromtimestamp(note.path.stat().st_mtime, UTC)
        if file_changed and (not db_changed or file_time >= m.updated_at):
            f = _fields(note)
            if not f["content"]:
                res.skipped.append(f"{note.path.name}: empty note")
            else:
                if f["content"] != m.content:
                    m.embedding, m.embedding_model = await embed(f["content"])
                for k, v in f.items():
                    setattr(m, k, v)
                m.updated_at = datetime.now(UTC)
                res.updated += 1
            await session.flush()
            digest = _write(note.path, render(m))
        elif db_changed:
            digest = _write(note.path, render(m))
            res.written += 1
        else:
            digest = note.digest
        new_state[mid] = {
            "path": str(note.path.relative_to(base)),
            "hash": digest,
            "db_updated": _stamp(m.updated_at),
        }

    # Memories without a note.
    for mid, m in memories.items():
        if mid in by_id:
            continue
        prev = known.get(mid)
        if prev is not None and prev.get("db_updated") == _stamp(m.updated_at):
            # The user deleted the note in Obsidian and the memory hasn't changed since.
            await session.delete(m)
            res.deleted_memories += 1
            continue
        p = _path_for(base, m, taken)
        taken.add(p)
        new_state[mid] = {
            "path": str(p.relative_to(base)),
            "hash": _write(p, render(m)),
            "db_updated": _stamp(m.updated_at),
        }
        res.written += 1

    # New notes written by the user.
    for note in new_notes:
        f = _fields(note)
        if len(f["content"]) < 2:
            continue
        now = datetime.now(UTC)
        saved = await service.save(
            session,
            embedder,
            user_id,
            f["content"],
            f["category"],
            f["importance"],
            (f["expires_at"] - now) if f["expires_at"] and f["expires_at"] > now else None,
            source="manual",
            status=f["status"],
        )
        await session.flush()
        await session.refresh(saved.memory)
        m = saved.memory
        mid = str(m.id)
        if saved.merged and mid in new_state:
            # Duplicate of an existing memory: fold the new note into the existing one.
            note.path.unlink(missing_ok=True)
            p = base / new_state[mid]["path"]
        else:
            p = note.path
            res.imported += 1
        new_state[mid] = {
            "path": str(p.relative_to(base)),
            "hash": _write(p, render(m)),
            "db_updated": _stamp(m.updated_at),
        }

    await session.commit()
    state_path.write_text(
        json.dumps(
            {"version": 1, "synced_at": _iso(datetime.now(UTC)), "notes": new_state}, indent=1
        )
    )
    return res
