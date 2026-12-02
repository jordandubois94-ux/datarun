"""Stockage SQLite."""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from datarun.models import Activity, CheckIn, DoneSession, PlanChange, PlannedSession

SCHEMA = """
CREATE TABLE IF NOT EXISTS activities (
  id INTEGER PRIMARY KEY, start TEXT NOT NULL, day TEXT NOT NULL, type_key TEXT, name TEXT,
  distance_m REAL, duration_s REAL, dplus_m REAL, avg_hr REAL, max_hr REAL,
  z1 REAL, z2 REAL, z3 REAL, z4 REAL, z5 REAL, group_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_act_day ON activities(day);
CREATE TABLE IF NOT EXISTS planned_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, week INTEGER, phase TEXT, kind TEXT,
  title TEXT, duration_min INTEGER, dplus_m INTEGER, intensity TEXT, description TEXT,
  status TEXT, source TEXT, done_group_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_plan_day ON planned_sessions(day);
CREATE TABLE IF NOT EXISTS checkins (
  day TEXT PRIMARY KEY, forme INTEGER, fatigue INTEGER, sommeil INTEGER, douleur TEXT,
  temps_dispo_min INTEGER, envie TEXT
);
CREATE TABLE IF NOT EXISTS plan_changes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, author TEXT, reason TEXT,
  session_id INTEGER, before_json TEXT, after_json TEXT, forced INTEGER
);
CREATE TABLE IF NOT EXISTS coach_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, title TEXT, text TEXT
);
CREATE TABLE IF NOT EXISTS muscu_programmes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL, minutes INTEGER, pourquoi TEXT, exos TEXT NOT NULL, jambes INTEGER
);
CREATE TABLE IF NOT EXISTS muscu_logs (group_id INTEGER PRIMARY KEY, day TEXT NOT NULL, nom TEXT, exos TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wellness (day TEXT PRIMARY KEY, sleep_min INTEGER, bb_wake INTEGER, rhr INTEGER);
CREATE TABLE IF NOT EXISTS act_tech (
  id INTEGER PRIMARY KEY, cadence REAL, foulee_cm REAL, vo2max REAL, dminus REAL, s1000 REAL, s1609 REAL, s5000 REAL, s10000 REAL
);
CREATE TABLE IF NOT EXISTS montre (
  id INTEGER PRIMARY KEY AUTOINCREMENT, planned_id INTEGER, nom TEXT, jour TEXT, workout_id INTEGER, schedule_id INTEGER, data TEXT, prevue TEXT, envoye TEXT
);
CREATE TABLE IF NOT EXISTS streams (activity_id INTEGER PRIMARY KEY, data TEXT, info TEXT);
CREATE TABLE IF NOT EXISTS laps (activity_id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL, jour TEXT NOT NULL, km REAL, dplus INTEGER, type TEXT, niveau TEXT,
  lieu TEXT, heure TEXT, objectif_min INTEGER, lien TEXT, note TEXT, resultat_min REAL, changes TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS pains (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, day TEXT, zone TEXT, side TEXT, intensity INTEGER,
  kind TEXT, moment TEXT, since_days INTEGER, flags TEXT, evolution TEXT, note TEXT, level TEXT, resolved_day TEXT
);
CREATE TABLE IF NOT EXISTS session_meta (
  group_id INTEGER PRIMARY KEY, rpe INTEGER, feeling TEXT, comment TEXT, gear_id INTEGER, terrain TEXT
);
CREATE TABLE IF NOT EXISTS gear (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT, start_day TEXT, initial_km REAL, limit_km REAL,
  is_default INTEGER, retired INTEGER
);
CREATE TABLE IF NOT EXISTS checkpoints (
  id INTEGER PRIMARY KEY AUTOINCREMENT, km REAL, name TEXT, cutoff TEXT, ravito INTEGER
);
CREATE TABLE IF NOT EXISTS fuel_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, duration_min INTEGER, carbs_g INTEGER, water_ml INTEGER,
  items TEXT, tolerance INTEGER, note TEXT
);
CREATE TABLE IF NOT EXISTS checklist (
  id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT, category TEXT, done INTEGER, mandatory INTEGER
);
"""

SPORT_OF = {
    "running": "course", "trail_running": "course", "treadmill_running": "course",
    "track_running": "course", "street_running": "course", "indoor_running": "course",
    "lap_swimming": "natation", "open_water_swimming": "natation",
    "strength_training": "muscu",
}


def sport_of(type_key: str) -> str:
    return SPORT_OF.get(type_key, "autre")


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


# ---------- activités ----------

def _act_from_row(r) -> Activity:
    return Activity(r["id"], datetime.fromisoformat(r["start"]), r["type_key"], r["name"], r["distance_m"],
                    r["duration_s"], r["dplus_m"], r["avg_hr"], r["max_hr"],
                    (r["z1"], r["z2"], r["z3"], r["z4"], r["z5"]), r["group_id"])


def upsert_activities(conn, acts: list[Activity]) -> int:
    new = 0
    for a in acts:
        exists = conn.execute("SELECT 1 FROM activities WHERE id=?", (a.id,)).fetchone()
        if not exists:
            new += 1
        conn.execute(
            "INSERT OR REPLACE INTO activities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (a.id, a.start.isoformat(sep=" "), a.start.date().isoformat(), a.type_key, a.name, a.distance_m,
             a.duration_s, a.dplus_m, a.avg_hr, a.max_hr, *a.hr_zone_s, a.group_id or a.id),
        )
    conn.commit()
    return new


def set_group_ids(conn, mapping: dict[int, int]) -> None:
    conn.executemany("UPDATE activities SET group_id=? WHERE id=?", [(g, i) for i, g in mapping.items()])
    conn.commit()


def get_activities(conn, start: date, end: date) -> list[Activity]:
    rows = conn.execute("SELECT * FROM activities WHERE day BETWEEN ? AND ? ORDER BY start",
                        (start.isoformat(), end.isoformat())).fetchall()
    return [_act_from_row(r) for r in rows]


def last_activity_start(conn) -> datetime | None:
    r = conn.execute("SELECT MAX(start) FROM activities").fetchone()[0]
    return datetime.fromisoformat(r) if r else None


def get_done_sessions(conn, start: date, end: date) -> list[DoneSession]:
    groups: dict[int, list[Activity]] = defaultdict(list)
    for a in get_activities(conn, start, end):
        groups[a.group_id].append(a)
    out = []
    for gid, acts in groups.items():
        acts.sort(key=lambda a: a.start)
        main = max(acts, key=lambda a: a.duration_s)
        zones = tuple(sum(a.hr_zone_s[i] for a in acts) / 60 for i in range(5))
        out.append(DoneSession(
            group_id=gid, day=acts[0].start.date(), start=acts[0].start, sport=sport_of(main.type_key),
            duration_min=round(sum(a.duration_s for a in acts) / 60, 1),
            distance_km=round(sum(a.distance_m or 0 for a in acts) / 1000, 2),
            dplus_m=sum(a.dplus_m or 0 for a in acts), hr_zone_min=zones,
            activity_ids=[a.id for a in acts],
        ))
    out.sort(key=lambda s: s.start)
    return out


# ---------- plan ----------

_PLAN_COLS = ("day", "week", "phase", "kind", "title", "duration_min", "dplus_m", "intensity", "description",
              "status", "source", "done_group_id")


def _plan_from_row(r) -> PlannedSession:
    return PlannedSession(r["id"], date.fromisoformat(r["day"]), r["week"], r["phase"], r["kind"], r["title"],
                          r["duration_min"], r["dplus_m"], r["intensity"], r["description"] or "", r["status"],
                          r["source"], r["done_group_id"])


def _plan_values(s: PlannedSession) -> tuple:
    return (s.day.isoformat(), s.week, s.phase, s.kind, s.title, s.duration_min, s.dplus_m, s.intensity,
            s.description, s.status, s.source, s.done_group_id)


def has_plan(conn) -> bool:
    return conn.execute("SELECT 1 FROM planned_sessions LIMIT 1").fetchone() is not None


def insert_planned(conn, sessions: list[PlannedSession]) -> list[int]:
    ids = []
    for s in sessions:
        cur = conn.execute(f"INSERT INTO planned_sessions ({','.join(_PLAN_COLS)}) VALUES ({','.join('?' * 12)})",
                           _plan_values(s))
        s.id = cur.lastrowid
        ids.append(cur.lastrowid)
    conn.commit()
    return ids


def get_planned(conn, start: date, end: date) -> list[PlannedSession]:
    rows = conn.execute("SELECT * FROM planned_sessions WHERE day BETWEEN ? AND ? ORDER BY day, id",
                        (start.isoformat(), end.isoformat())).fetchall()
    return [_plan_from_row(r) for r in rows]


def get_planned_by_id(conn, id: int) -> PlannedSession | None:
    r = conn.execute("SELECT * FROM planned_sessions WHERE id=?", (id,)).fetchone()
    return _plan_from_row(r) if r else None


def update_planned(conn, s: PlannedSession) -> None:
    conn.execute(f"UPDATE planned_sessions SET {','.join(c + '=?' for c in _PLAN_COLS)} WHERE id=?",
                 (*_plan_values(s), s.id))
    conn.commit()


def delete_planned(conn, id: int) -> None:
    conn.execute("DELETE FROM planned_sessions WHERE id=?", (id,))
    conn.commit()


# ---------- check-ins ----------

def save_checkin(conn, c: CheckIn) -> None:
    conn.execute("INSERT OR REPLACE INTO checkins VALUES (?,?,?,?,?,?,?)",
                 (c.day.isoformat(), c.forme, c.fatigue, c.sommeil, c.douleur, c.temps_dispo_min, c.envie))
    conn.commit()


def get_checkins(conn, start: date, end: date) -> list[CheckIn]:
    rows = conn.execute("SELECT * FROM checkins WHERE day BETWEEN ? AND ? ORDER BY day",
                        (start.isoformat(), end.isoformat())).fetchall()
    return [CheckIn(date.fromisoformat(r["day"]), r["forme"], r["fatigue"], r["sommeil"], r["douleur"],
                    r["temps_dispo_min"], r["envie"]) for r in rows]


# ---------- journal, notes, réglages ----------

def log_change(conn, ch: PlanChange) -> int:
    ch.created_at = ch.created_at or datetime.now()
    cur = conn.execute(
        "INSERT INTO plan_changes (created_at, author, reason, session_id, before_json, after_json, forced) "
        "VALUES (?,?,?,?,?,?,?)",
        (ch.created_at.isoformat(), ch.author, ch.reason, ch.session_id,
         json.dumps(ch.before, ensure_ascii=False) if ch.before is not None else None,
         json.dumps(ch.after, ensure_ascii=False) if ch.after is not None else None, int(ch.forced)))
    conn.commit()
    ch.id = cur.lastrowid
    return cur.lastrowid


def get_changes(conn, since: datetime) -> list[PlanChange]:
    rows = conn.execute("SELECT * FROM plan_changes WHERE created_at >= ? ORDER BY id",
                        (since.isoformat(),)).fetchall()
    return [PlanChange(r["author"], r["reason"], r["session_id"],
                       json.loads(r["before_json"]) if r["before_json"] else None,
                       json.loads(r["after_json"]) if r["after_json"] else None,
                       bool(r["forced"]), datetime.fromisoformat(r["created_at"]), r["id"]) for r in rows]


def add_note(conn, title: str, text: str) -> int:
    cur = conn.execute("INSERT INTO coach_notes (created_at, title, text) VALUES (?,?,?)",
                       (datetime.now().isoformat(), title, text))
    conn.commit()
    return cur.lastrowid


def get_notes(conn, limit: int = 20) -> list[tuple[datetime, str, str]]:
    rows = conn.execute("SELECT * FROM coach_notes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [(datetime.fromisoformat(r["created_at"]), r["title"], r["text"]) for r in rows]


def get_setting(conn, key: str, default: str | None = None) -> str | None:
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_setting(conn, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))
    conn.commit()


def set_setting_once(conn, key: str, value: str) -> bool:
    """Écrit la clé seulement si elle n'existe pas encore ; True si c'est ce premier appel (atomique)."""
    cur = conn.execute("INSERT OR IGNORE INTO settings VALUES (?,?)", (key, value))
    conn.commit()
    return cur.rowcount == 1
