"""Journal : séances saisies à la main, ressenti (RPE), matériel, ravitaillement, checklist.

Les séances manuelles sont stockées dans `activities` avec un id NÉGATIF : elles comptent donc dans la charge,
sont rattachées au plan comme une activité Garmin et ne peuvent jamais entrer en collision avec un id Garmin.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from datarun.config import RACE_START
from datarun import storage
from datarun.models import Activity

# Types proposés à la saisie : libellé → type_key Garmin équivalent
MANUAL_TYPES = {
    "Course sur route": "running",
    "Trail": "trail_running",
    "Tapis": "treadmill_running",
    "Piste": "track_running",
    "Randonnée / marche": "hiking",
    "Renfo / muscu": "strength_training",
    "Natation": "lap_swimming",
    "Vélo": "cycling",
    "Autre": "other",
}
TYPE_LABEL = {v: k for k, v in MANUAL_TYPES.items()}
TYPE_LABEL.update({"street_running": "Course sur route", "indoor_running": "Tapis",
                   "open_water_swimming": "Natation", "road_biking": "Vélo", "walking": "Randonnée / marche"})

FEELINGS = ["Excellent", "Bien", "Moyen", "Difficile", "Épuisé"]


def rpe_zone(rpe: int) -> int:
    """Effort perçu (1–10) → zone FC équivalente (index 0–4), pour calculer la charge sans cardio."""
    rpe = min(max(int(rpe), 1), 10)
    return (0, 0, 1, 1, 2, 2, 3, 3, 4, 4)[rpe - 1]


def _next_manual_id(conn) -> int:
    r = conn.execute("SELECT MIN(id) FROM activities").fetchone()[0]
    return min(r or 0, 0) - 1


def add_manual_session(conn, start: datetime, type_key: str, duration_min: float, distance_km: float = 0,
                       dplus_m: float = 0, rpe: int = 4, avg_hr: float | None = None, name: str = "",
                       feeling: str | None = None, comment: str = "", gear_id: int | None = None) -> int:
    if duration_min <= 0:
        raise ValueError("durée nulle")
    aid = _next_manual_id(conn)
    zones = [0.0] * 5
    zones[rpe_zone(rpe)] = duration_min * 60
    act = Activity(aid, start, type_key, name or TYPE_LABEL.get(type_key, "Séance"), distance_km * 1000,
                   duration_min * 60, dplus_m, avg_hr, None, tuple(zones), aid)
    storage.upsert_activities(conn, [act])
    save_meta(conn, aid, rpe=rpe, feeling=feeling, comment=comment, gear_id=gear_id)
    return aid


def delete_manual_session(conn, activity_id: int) -> bool:
    if activity_id >= 0:
        return False  # une activité Garmin ne se supprime pas d'ici
    conn.execute("DELETE FROM activities WHERE id=?", (activity_id,))
    conn.execute("DELETE FROM session_meta WHERE group_id=?", (activity_id,))
    conn.execute("DELETE FROM muscu_logs WHERE group_id=?", (activity_id,))
    conn.execute("UPDATE planned_sessions SET status='prevue', done_group_id=NULL WHERE done_group_id=?",
                 (activity_id,))
    conn.commit()
    return True


# ---------- ressenti par séance ----------

@dataclass
class SessionMeta:
    group_id: int
    rpe: int | None = None
    feeling: str | None = None
    comment: str = ""
    gear_id: int | None = None
    terrain: str | None = None


def save_meta(conn, group_id: int, **fields) -> None:
    cur = get_meta(conn, group_id) or SessionMeta(group_id)
    for k, v in fields.items():
        setattr(cur, k, v)
    conn.execute("INSERT OR REPLACE INTO session_meta VALUES (?,?,?,?,?,?)",
                 (group_id, cur.rpe, cur.feeling, cur.comment, cur.gear_id, cur.terrain))
    conn.commit()


def get_meta(conn, group_id: int) -> SessionMeta | None:
    r = conn.execute("SELECT * FROM session_meta WHERE group_id=?", (group_id,)).fetchone()
    return SessionMeta(r["group_id"], r["rpe"], r["feeling"], r["comment"] or "", r["gear_id"], r["terrain"]) \
        if r else None


def all_meta(conn) -> dict[int, SessionMeta]:
    rows = conn.execute("SELECT * FROM session_meta").fetchall()
    return {r["group_id"]: SessionMeta(r["group_id"], r["rpe"], r["feeling"], r["comment"] or "", r["gear_id"],
                                       r["terrain"]) for r in rows}


# ---------- matériel ----------

@dataclass
class Gear:
    id: int | None
    name: str
    kind: str = "chaussures"
    start_day: date | None = None
    initial_km: float = 0
    limit_km: float = 700
    is_default: bool = False
    retired: bool = False


def _gear_row(r) -> Gear:
    return Gear(r["id"], r["name"], r["kind"], date.fromisoformat(r["start_day"]) if r["start_day"] else None,
                r["initial_km"] or 0, r["limit_km"] or 700, bool(r["is_default"]), bool(r["retired"]))


def add_gear(conn, g: Gear) -> int:
    if g.is_default:
        conn.execute("UPDATE gear SET is_default=0")
    cur = conn.execute("INSERT INTO gear (name, kind, start_day, initial_km, limit_km, is_default, retired) "
                       "VALUES (?,?,?,?,?,?,?)",
                       (g.name, g.kind, g.start_day.isoformat() if g.start_day else None, g.initial_km,
                        g.limit_km, int(g.is_default), int(g.retired)))
    conn.commit()
    return cur.lastrowid


def update_gear(conn, g: Gear) -> None:
    if g.is_default:
        conn.execute("UPDATE gear SET is_default=0 WHERE id<>?", (g.id,))
    conn.execute("UPDATE gear SET name=?, kind=?, start_day=?, initial_km=?, limit_km=?, is_default=?, retired=? "
                 "WHERE id=?", (g.name, g.kind, g.start_day.isoformat() if g.start_day else None, g.initial_km,
                                g.limit_km, int(g.is_default), int(g.retired), g.id))
    conn.commit()


def list_gear(conn) -> list[Gear]:
    return [_gear_row(r) for r in conn.execute("SELECT * FROM gear ORDER BY retired, id").fetchall()]


def gear_km(conn) -> dict[int, float]:
    """Km par paire : séances affectées explicitement + séances de course non affectées pour la paire
    par défaut (à partir de sa date de mise en service)."""
    gears = list_gear(conn)
    meta = all_meta(conn)
    km = {g.id: g.initial_km for g in gears}
    default = next((g for g in gears if g.is_default and not g.retired), None)
    rows = conn.execute("SELECT group_id, day, type_key, SUM(distance_m) d FROM activities "
                        "GROUP BY group_id").fetchall()
    for r in rows:
        if storage.sport_of(r["type_key"]) != "course" and r["type_key"] != "hiking":
            continue
        m = meta.get(r["group_id"])
        gid = m.gear_id if m and m.gear_id else None
        if gid is None and default and (default.start_day is None or r["day"] >= default.start_day.isoformat()):
            gid = default.id
        if gid in km:
            km[gid] += (r["d"] or 0) / 1000
    return km


# ---------- journal de ravitaillement ----------

@dataclass
class FuelLog:
    id: int | None
    day: date
    duration_min: int
    carbs_g: int
    water_ml: int
    items: str = ""
    tolerance: int = 3
    note: str = ""

    @property
    def carbs_per_h(self) -> float:
        return self.carbs_g / (self.duration_min / 60) if self.duration_min else 0

    @property
    def water_per_h(self) -> float:
        return self.water_ml / (self.duration_min / 60) if self.duration_min else 0


def add_fuel(conn, f: FuelLog) -> int:
    cur = conn.execute("INSERT INTO fuel_logs (day, duration_min, carbs_g, water_ml, items, tolerance, note) "
                       "VALUES (?,?,?,?,?,?,?)",
                       (f.day.isoformat(), f.duration_min, f.carbs_g, f.water_ml, f.items, f.tolerance, f.note))
    conn.commit()
    return cur.lastrowid


def list_fuel(conn) -> list[FuelLog]:
    return [FuelLog(r["id"], date.fromisoformat(r["day"]), r["duration_min"], r["carbs_g"], r["water_ml"],
                    r["items"] or "", r["tolerance"], r["note"] or "")
            for r in conn.execute("SELECT * FROM fuel_logs ORDER BY day DESC, id DESC").fetchall()]


def delete_row(conn, table: str, id: int) -> None:
    assert table in {"fuel_logs", "gear", "checkpoints", "checklist", "pains"}
    conn.execute(f"DELETE FROM {table} WHERE id=?", (id,))
    conn.commit()


# ---------- checklist matériel ----------

DEFAULT_CHECKLIST = [
    # matériel obligatoire annoncé sur grandballon.com (TGB 80, relevé le 02/12/2026), puis conseils
    ("Réserve d'eau d'au moins 1 L", "Obligatoire", 1),
    ("Gobelet pliable de 15 cl minimum", "Obligatoire", 1),
    ("Couverture de survie", "Obligatoire", 1),
    ("Sifflet", "Obligatoire", 1),
    ("Téléphone chargé", "Obligatoire", 1),
    ("Veste imperméable avec capuche", "Obligatoire", 1),
    ("Lampe frontale", "Obligatoire", 1),
    ("Chaussures de trail avec une bonne accroche", "Obligatoire", 1),
    ("Carte d'identité avec photo", "Obligatoire", 1),
    ("Sac à dos", "Obligatoire", 1),
    ("Dossard visible", "Obligatoire", 1),
    ("Dossard + puce", "Course", 0),
    ("Bâtons (si autorisés) testés à l'entraînement", "Course", 0),
    ("Crème anti-frottements", "Confort", 0),
    ("Buff / casquette", "Confort", 0),
    ("Gants fins + couche chaude", "Confort", 0),
    ("Sac de délestage / affaires de rechange", "Confort", 0),
]


def race_cfg(conn) -> dict:
    """Réglages du jour de course. « 06:00 » était une heure inventée avant l'annonce officielle (5 h) : on la corrige
    tant que l'athlète n'a pas lui-même enregistré ses réglages depuis (start_ok)."""
    cfg = get_json(conn, "race_cfg", {})
    if not cfg.get("start_ok") and cfg.get("start", "06:00") == "06:00":
        cfg["start"] = RACE_START
    cfg.setdefault("carbs", 60)
    cfg.setdefault("water", 500)
    return cfg


def ensure_checklist(conn) -> None:
    if conn.execute("SELECT 1 FROM checklist LIMIT 1").fetchone():
        # ancienne liste type, jamais cochée : remplacée par le matériel obligatoire officiel
        old = "category='Obligatoire (à vérifier)'"
        if (conn.execute(f"SELECT 1 FROM checklist WHERE {old}").fetchone()
                and not conn.execute(f"SELECT 1 FROM checklist WHERE {old} AND done=1").fetchone()):
            conn.execute(f"DELETE FROM checklist WHERE {old}")
            conn.executemany("INSERT INTO checklist (item, category, done, mandatory) VALUES (?,?,0,?)",
                             [x for x in DEFAULT_CHECKLIST if x[2]])
            conn.commit()
        return
    conn.executemany("INSERT INTO checklist (item, category, done, mandatory) VALUES (?,?,0,?)", DEFAULT_CHECKLIST)
    conn.commit()


def list_checklist(conn) -> list[dict]:
    ensure_checklist(conn)
    return [dict(r) for r in conn.execute("SELECT * FROM checklist ORDER BY mandatory DESC, category, id")]


def set_checked(conn, id: int, done: bool) -> None:
    conn.execute("UPDATE checklist SET done=? WHERE id=?", (int(done), id))
    conn.commit()


def add_checklist_item(conn, item: str, category: str = "Perso") -> None:
    conn.execute("INSERT INTO checklist (item, category, done, mandatory) VALUES (?,?,0,0)", (item, category))
    conn.commit()


# ---------- réglages typés ----------

def get_json(conn, key: str, default):
    v = storage.get_setting(conn, key)
    return json.loads(v) if v else default


def set_json(conn, key: str, value) -> None:
    storage.set_setting(conn, key, json.dumps(value, ensure_ascii=False))


def recent_sessions(conn, days: int = 60, today: date | None = None):
    today = today or date.today()
    return storage.get_done_sessions(conn, today - timedelta(days=days - 1), today)
