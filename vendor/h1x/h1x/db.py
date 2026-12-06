"""SQLite cache for programs, scopes, weaknesses, and change history."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .api import CONFIG_DIR

DB_FILE = CONFIG_DIR / "h1x.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS programs (
    id TEXT PRIMARY KEY,
    handle TEXT UNIQUE,
    name TEXT,
    url TEXT,
    state TEXT,
    submission_state TEXT,
    offers_bounties INTEGER,
    offers_swag INTEGER,
    managed INTEGER,
    currency TEXT,
    started_at TEXT,
    resolved_report_count INTEGER,
    minimum_bounty REAL,
    average_bounty REAL,
    top_bounty_range TEXT,
    bookmarked INTEGER,
    open_scope INTEGER,
    triage_active INTEGER,
    fast_payments INTEGER,
    gold_standard_safe_harbor INTEGER,
    allows_bounty_splitting INTEGER,
    user_reports INTEGER,
    user_valid_reports INTEGER,
    user_bounty_earned REAL,
    started_accepting_at TEXT,
    last_invitation_accepted_at TEXT,
    policy TEXT,
    raw TEXT,
    synced_at TEXT
);
CREATE TABLE IF NOT EXISTS structured_scopes (
    id TEXT PRIMARY KEY,
    program_id TEXT,
    handle TEXT,
    asset_type TEXT,
    asset_identifier TEXT,
    eligible_for_bounty INTEGER,
    eligible_for_submission INTEGER,
    max_severity TEXT,
    instruction TEXT,
    confidentiality_requirement TEXT,
    integrity_requirement TEXT,
    availability_requirement TEXT,
    reference TEXT,
    created_at TEXT,
    updated_at TEXT,
    raw TEXT,
    synced_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_scope_handle ON structured_scopes(handle);
CREATE INDEX IF NOT EXISTS idx_scope_type ON structured_scopes(asset_type);
CREATE TABLE IF NOT EXISTS weaknesses (
    program_id TEXT,
    handle TEXT,
    weakness_id TEXT,
    name TEXT,
    description TEXT,
    external_id TEXT,
    PRIMARY KEY (program_id, weakness_id)
);
CREATE TABLE IF NOT EXISTS scope_exclusions (
    id TEXT PRIMARY KEY,
    program_id TEXT,
    handle TEXT,
    raw TEXT
);
CREATE TABLE IF NOT EXISTS syncs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT,
    started_at TEXT,
    finished_at TEXT,
    program_count INTEGER DEFAULT 0,
    scope_count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS scope_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handle TEXT,
    asset_type TEXT,
    asset_identifier TEXT,
    event TEXT,
    detail TEXT,
    detected_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_handle ON scope_events(handle);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""

SCOPE_FIELDS = [
    "asset_type", "asset_identifier", "eligible_for_bounty", "eligible_for_submission",
    "max_severity", "instruction", "confidentiality_requirement",
    "integrity_requirement", "availability_requirement", "reference",
]

PROGRAM_ATTRS = {
    "handle": "handle", "name": "name", "url": "url", "state": "state",
    "submission_state": "submission_state", "currency": "currency",
    "started_at": "started_at", "policy": "policy",
    "started_accepting_at": "started_accepting_at",
    "last_invitation_accepted_at": "last_invitation_accepted_at_for_user",
    "user_reports": "number_of_reports_for_user",
    "user_valid_reports": "number_of_valid_reports_for_user",
    "user_bounty_earned": "bounty_earned_for_user",
}

PROGRAM_BOOLS = [
    "offers_bounties", "offers_swag", "managed", "bookmarked", "open_scope",
    "triage_active", "fast_payments", "gold_standard_safe_harbor",
    "allows_bounty_splitting",
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path = DB_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(path, timeout=30)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA synchronous=NORMAL")
        self.con.executescript(SCHEMA)
        for col in ("bookmarked INTEGER", "open_scope INTEGER", "triage_active INTEGER",
                    "fast_payments INTEGER", "gold_standard_safe_harbor INTEGER",
                    "allows_bounty_splitting INTEGER", "user_reports INTEGER",
                    "user_valid_reports INTEGER", "user_bounty_earned REAL",
                    "started_accepting_at TEXT", "last_invitation_accepted_at TEXT"):
            try:
                self.con.execute(f"ALTER TABLE programs ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass  # column already exists
        try:
            self.con.execute("ALTER TABLE weaknesses ADD COLUMN external_id TEXT")
        except sqlite3.OperationalError:
            pass

    def close(self):
        self.con.close()

    # ---- programs ----------------------------------------------------------

    def upsert_program(self, obj: dict) -> None:
        a = obj.get("attributes") or {}
        row = {"id": obj.get("id"), "raw": json.dumps(obj), "synced_at": now()}
        for col, key in PROGRAM_ATTRS.items():
            row[col] = a.get(key)
        for b in PROGRAM_BOOLS:
            row[b] = int(bool(a.get(b)))
        cols = ", ".join(row)
        self.con.execute(
            f"INSERT INTO programs ({cols}) VALUES ({', '.join('?' * len(row))}) "
            f"ON CONFLICT(id) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in row)}",
            list(row.values()),
        )

    def get_program(self, handle: str) -> dict | None:
        r = self.con.execute("SELECT * FROM programs WHERE handle = ?", (handle,)).fetchone()
        return dict(r) if r else None

    def get_kv(self, key: str) -> str | None:
        r = self.con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return r["value"] if r else None

    def set_kv(self, key: str, value: str) -> None:
        self.con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, value))

    def list_programs(self, search=None, bounty=None, swag=None, managed=None,
                      state=None, sort="name", limit=None, bookmarked=None,
                      submitted=None) -> list[dict]:
        q = ("SELECT p.*, (SELECT COUNT(*) FROM structured_scopes s WHERE s.handle = p.handle"
             " AND s.eligible_for_submission = 1) AS scope_count FROM programs p WHERE 1=1")
        args = []
        if search:
            q += " AND (name LIKE ? OR handle LIKE ?)"
            args += [f"%{search}%", f"%{search}%"]
        if bounty is not None:
            q += " AND offers_bounties = ?"; args.append(int(bounty))
        if swag is not None:
            q += " AND offers_swag = ?"; args.append(int(swag))
        if managed is not None:
            q += " AND managed = ?"; args.append(int(managed))
        if bookmarked is not None:
            q += " AND bookmarked = ?"; args.append(int(bookmarked))
        if submitted is not None:
            q += " AND user_reports > 0"
        if state:
            q += " AND (state = ? OR submission_state = ?)"; args += [state, state]
        if sort == "subs":
            q += " ORDER BY user_reports DESC NULLS LAST"
        elif sort == "earned":
            q += " ORDER BY user_bounty_earned DESC NULLS LAST"
        elif sort == "new":
            q += " ORDER BY started_accepting_at DESC NULLS LAST"
        elif sort == "scopes":
            q += " ORDER BY scope_count DESC"
        else:
            q += " ORDER BY name COLLATE NOCASE"
        if limit:
            q += " LIMIT ?"; args.append(limit)
        return [dict(r) for r in self.con.execute(q, args)]

    # ---- scopes ------------------------------------------------------------

    def upsert_scopes(self, handle: str, program_id: str, scopes: list[dict],
                      merge: bool = False) -> list[dict]:
        """Replace (or merge, for partial fetches) a program's scopes, recording events."""
        existing = {
            r["id"]: dict(r)
            for r in self.con.execute("SELECT * FROM structured_scopes WHERE handle = ?", (handle,))
        }
        # first-ever sync of a program is a baseline, not a "change" — suppress
        # 'added' events unless rows or a prior sync timestamp exist
        baseline = not existing and not self.get_kv(f"scope_ts:{handle}")
        events, seen, ts = [], set(), now()
        for obj in scopes:
            a = obj.get("attributes") or {}
            sid = obj.get("id")
            seen.add(sid)
            row = {
                "id": sid, "program_id": program_id, "handle": handle,
                "asset_type": a.get("asset_type"), "asset_identifier": a.get("asset_identifier"),
                "eligible_for_bounty": int(bool(a.get("eligible_for_bounty"))),
                "eligible_for_submission": int(bool(a.get("eligible_for_submission"))),
                "max_severity": a.get("max_severity"), "instruction": a.get("instruction"),
                "confidentiality_requirement": a.get("confidentiality_requirement"),
                "integrity_requirement": a.get("integrity_requirement"),
                "availability_requirement": a.get("availability_requirement"),
                "reference": a.get("reference"),
                "created_at": a.get("created_at"), "updated_at": a.get("updated_at"),
                "raw": json.dumps(obj), "synced_at": ts,
            }
            old = existing.get(sid)
            if old is None:
                if not baseline:
                    events.append(("added", row, None))
            else:
                diff = {f: {"old": old.get(f), "new": row[f]}
                        for f in SCOPE_FIELDS if old.get(f) != row[f]}
                if diff:
                    events.append(("changed", row, diff))
            cols = ", ".join(row)
            self.con.execute(
                f"INSERT INTO structured_scopes ({cols}) VALUES ({', '.join('?' * len(row))}) "
                f"ON CONFLICT(id) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in row)}",
                list(row.values()),
            )
        if not merge:
            for sid, old in existing.items():
                if sid not in seen:
                    events.append(("removed", old, None))
                    self.con.execute("DELETE FROM structured_scopes WHERE id = ?", (sid,))
        for event, row, diff in events:
            self.con.execute(
                "INSERT INTO scope_events (handle, asset_type, asset_identifier, event, detail, detected_at)"
                " VALUES (?,?,?,?,?,?)",
                (handle, row.get("asset_type"), row.get("asset_identifier"),
                 event, json.dumps(diff) if diff else None, ts),
            )
        return events

    def get_scopes(self, handle: str, bounty_only=False, in_scope_only=False,
                   asset_type=None) -> list[dict]:
        q, args = "SELECT * FROM structured_scopes WHERE handle = ?", [handle]
        if bounty_only:
            q += " AND eligible_for_bounty = 1"
        if in_scope_only:
            q += " AND eligible_for_submission = 1"
        if asset_type:
            q += " AND asset_type = ?"; args.append(asset_type.upper())
        q += " ORDER BY eligible_for_submission DESC, asset_type, asset_identifier"
        return [dict(r) for r in self.con.execute(q, args)]

    def all_assets(self, bounty_only=False, asset_type=None, search=None,
                   in_scope=None) -> list[dict]:
        q, args = ("SELECT s.*, p.name AS program_name FROM structured_scopes s "
                   "LEFT JOIN programs p ON p.handle = s.handle WHERE 1=1"), []
        if bounty_only:
            q += " AND s.eligible_for_bounty = 1"
        if in_scope is not None:
            q += " AND s.eligible_for_submission = ?"; args.append(int(in_scope))
        if asset_type:
            q += " AND s.asset_type = ?"; args.append(asset_type.upper())
        if search:
            q += " AND s.asset_identifier LIKE ?"; args.append(f"%{search}%")
        q += " ORDER BY s.asset_type, s.handle, s.asset_identifier"
        return [dict(r) for r in self.con.execute(q, args)]

    # ---- weaknesses ----------------------------------------------------------

    def upsert_weaknesses(self, handle: str, program_id: str, items: list[dict]) -> None:
        self.con.execute("DELETE FROM weaknesses WHERE program_id = ?", (program_id,))
        for o in items:
            a = o.get("attributes") or {}
            self.con.execute(
                "INSERT OR REPLACE INTO weaknesses VALUES (?,?,?,?,?,?)",
                (program_id, handle, str(o.get("id")), a.get("name"),
                 a.get("description"), a.get("external_id")),
            )

    def get_weaknesses(self, handle: str) -> list[dict]:
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM weaknesses WHERE handle = ? ORDER BY name", (handle,))]

    def upsert_exclusions(self, handle: str, program_id: str, items: list[dict]) -> None:
        self.con.execute("DELETE FROM scope_exclusions WHERE handle = ?", (handle,))
        for o in items:
            self.con.execute(
                "INSERT OR REPLACE INTO scope_exclusions VALUES (?,?,?,?)",
                (str(o.get("id")), program_id, handle, json.dumps(o)))

    def get_exclusions(self, handle: str) -> list[dict]:
        return [json.loads(r["raw"]) for r in self.con.execute(
            "SELECT raw FROM scope_exclusions WHERE handle = ?", (handle,))]

    # ---- events / syncs / search ----------------------------------------------

    def scope_events(self, handle=None, limit=50, event=None, since=None) -> list[dict]:
        q, args = "SELECT * FROM scope_events WHERE 1=1", []
        if handle:
            q += " AND handle = ?"; args.append(handle)
        if event:
            q += " AND event = ?"; args.append(event)
        if since:
            q += " AND detected_at >= ?"; args.append(since)
        q += " ORDER BY detected_at DESC, id DESC LIMIT ?"; args.append(limit)
        return [dict(r) for r in self.con.execute(q, args)]

    def begin_sync(self, kind: str) -> int:
        # mark any previously-killed sync as interrupted (finished_at = 'interrupted')
        self.con.execute(
            "UPDATE syncs SET finished_at = 'interrupted' WHERE finished_at IS NULL")
        cur = self.con.execute(
            "INSERT INTO syncs (kind, started_at) VALUES (?,?)", (kind, now()))
        self.con.commit()
        return cur.lastrowid

    def end_sync(self, sync_id: int, programs=0, scopes=0) -> None:
        self.con.execute(
            "UPDATE syncs SET finished_at=?, program_count=?, scope_count=? WHERE id=?",
            (now(), programs, scopes, sync_id))
        self.con.commit()

    def last_sync(self) -> dict | None:
        r = self.con.execute("SELECT * FROM syncs ORDER BY id DESC LIMIT 1").fetchone()
        return dict(r) if r else None

    def search(self, term: str) -> dict:
        like = f"%{term}%"
        return {
            "programs": [dict(r) for r in self.con.execute(
                "SELECT * FROM programs WHERE name LIKE ? OR handle LIKE ?", (like, like))],
            "scopes": [dict(r) for r in self.con.execute(
                "SELECT * FROM structured_scopes WHERE asset_identifier LIKE ? LIMIT 200", (like,))],
        }

    def stats(self) -> dict:
        one = lambda q, *a: self.con.execute(q, a).fetchone()[0]
        return {
            "programs": one("SELECT COUNT(*) FROM programs"),
            "bounty_programs": one("SELECT COUNT(*) FROM programs WHERE offers_bounties=1"),
            "scopes": one("SELECT COUNT(*) FROM structured_scopes"),
            "bounty_assets": one("SELECT COUNT(*) FROM structured_scopes WHERE eligible_for_bounty=1"),
            "events": one("SELECT COUNT(*) FROM scope_events"),
            "types": [dict(r) for r in self.con.execute(
                "SELECT asset_type, COUNT(*) n FROM structured_scopes "
                "GROUP BY asset_type ORDER BY n DESC")],
        }

    def hunt_candidates(self, min_assets=1) -> list[dict]:
        """Open, bounty-paying programs with their in-scope bounty asset counts."""
        return [dict(r) for r in self.con.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM structured_scopes s WHERE s.handle = p.handle"
            " AND s.eligible_for_submission = 1 AND s.eligible_for_bounty = 1) AS bounty_assets"
            " FROM programs p WHERE p.offers_bounties = 1"
            " AND (p.submission_state IS NULL OR p.submission_state != 'paused')"
            " ORDER BY p.handle")]

    def weakness_names(self, handle: str) -> list[str]:
        return [r["name"] for r in self.con.execute(
            "SELECT name FROM weaknesses WHERE handle = ?", (handle,)) if r["name"]]

    def commit(self):
        self.con.commit()
