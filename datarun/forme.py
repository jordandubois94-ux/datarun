"""Score de forme du matin : durée de sommeil, Body Battery au réveil, cardio de repos comparé à d'habitude.

Les phases de sommeil de la montre ne sont pas utilisées (0 à 30 min de sommeil profond : ce n'est pas crédible).
Quand la forme est vraiment basse, la séance dure du jour devient un footing ; l'athlète peut la reprendre.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from datarun import adapt, plan_edit, plan_engine as pe, storage
from datarun.models import PlannedSession

BASE_DAYS = 28
NEED_MIN, FLOOR_MIN = 480, 270       # 8 h de sommeil = plein score, 4 h 30 = zéro
SHORT_NIGHT = 330                    # moins de 5 h 30 : on allège quoi qu'il arrive
LOW, MEDIUM, GOOD = 40, 55, 75
REASON = "Forme du matin basse"


@dataclass
class Night:
    day: date                        # jour du réveil
    sleep_min: int | None = None
    bb_wake: int | None = None
    rhr: int | None = None


@dataclass
class Part:
    name: str
    score: float
    weight: float
    value: str
    usual: str


@dataclass
class Forme:
    day: date
    score: int
    label: str
    advice: str
    parts: list[Part]
    short_night: bool


# ---------- données ----------

def save(conn, n: Night) -> None:
    conn.execute("INSERT OR REPLACE INTO wellness (day, sleep_min, bb_wake, rhr) VALUES (?,?,?,?)",
                 (n.day.isoformat(), n.sleep_min, n.bb_wake, n.rhr))
    conn.commit()


def nights(conn, start: date, end: date) -> list[Night]:
    return [Night(date.fromisoformat(r["day"]), r["sleep_min"], r["bb_wake"], r["rhr"]) for r in conn.execute(
        "SELECT * FROM wellness WHERE day BETWEEN ? AND ? ORDER BY day", (start.isoformat(), end.isoformat())).fetchall()]


def from_garmin(day: date, raw: dict) -> Night:
    dto = raw.get("dailySleepDTO") or {}
    secs = dto.get("sleepTimeSeconds")
    bb = [x.get("value") for x in raw.get("sleepBodyBattery") or [] if x.get("value") is not None]
    rhr = raw.get("restingHeartRate") or dto.get("restingHeartRate")
    return Night(day, round(secs / 60) if secs else None, bb[-1] if bb else None, int(rhr) if rhr else None)


def sync(conn, client, today: date, days: int = BASE_DAYS) -> int:
    """Récupère les nuits manquantes et relit les 2 dernières (la montre complète parfois après coup)."""
    have = {n.day for n in nights(conn, today - timedelta(days=days), today)}
    n = 0
    for i in range(days, -1, -1):
        d = today - timedelta(days=i)
        if d in have and i > 1:
            continue
        night = from_garmin(d, client.get_sleep_data(d.isoformat()) or {})
        if i > 1 or night.sleep_min or night.bb_wake:     # une nuit pas encore arrivée ne doit pas passer pour « vide »
            save(conn, night)
            n += 1
    return n


# ---------- score ----------

def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def hm(minutes: float) -> str:
    m = int(round(minutes))
    return f"{m // 60} h {m % 60:02d}"


def score(conn, day: date) -> Forme | None:
    """None si la montre n'a rien enregistré cette nuit-là."""
    all_ = {n.day: n for n in nights(conn, day - timedelta(days=BASE_DAYS), day)}
    n = all_.pop(day, None)
    if n is None or (not n.sleep_min and n.bb_wake is None):
        return None
    past = list(all_.values())

    def usual(field: str) -> float | None:
        v = [getattr(x, field) for x in past if getattr(x, field)]
        return median(v) if len(v) >= 5 else None

    parts = []
    if n.sleep_min:
        u = usual("sleep_min")
        parts.append(Part("Sommeil", _clamp((n.sleep_min - FLOOR_MIN) / (NEED_MIN - FLOOR_MIN) * 100), 0.40, hm(n.sleep_min),
                          f"d'habitude {hm(u)}" if u else ""))
    if n.bb_wake is not None:
        u = usual("bb_wake")
        parts.append(Part("Body Battery au réveil", _clamp((n.bb_wake - 25) / 65 * 100), 0.35, str(n.bb_wake),
                          f"d'habitude {u:.0f}" if u else ""))
    u = usual("rhr")
    if n.rhr and u:
        parts.append(Part("Cardio de repos", _clamp(90 - 13 * (n.rhr - u)), 0.25, str(n.rhr), f"d'habitude {u:.0f}"))
    total = round(sum(p.score * p.weight for p in parts) / sum(p.weight for p in parts))
    short = bool(n.sleep_min and n.sleep_min < SHORT_NIGHT)
    if total >= GOOD and not short:
        label, advice = "En forme", "Feu vert pour la séance prévue."
    elif total >= MEDIUM and not short:
        label, advice = "Forme correcte", "Fais la séance prévue, sans en rajouter."
    elif total >= LOW and not short:
        label, advice = "Forme moyenne", "Garde la séance, mais arrête-la si l'échauffement ne te réveille pas."
    else:
        label, advice = "Fatigué", "Pas de séance dure aujourd'hui : footing facile ou repos, et couche-toi tôt."
    return Forme(day, total, label, advice, parts, short)


# ---------- effet sur la séance du jour ----------

def apply(conn, today: date) -> list[str]:
    """Allège une seule fois par jour la séance dure, si la forme est basse. Jamais une course, jamais une séance reprise."""
    f = score(conn, today)
    if f is None or (f.score >= LOW and not f.short_night):
        return []
    hard = [s for s in storage.get_planned(conn, today, today)
            if s.status == "prevue" and s.intensity == "dur" and s.kind != "course"]
    if not hard or not storage.set_setting_once(conn, f"forme_{today.isoformat()}", str(f.score)):
        return []
    why = "nuit courte" if f.short_night else f"score {f.score}"
    for s in hard:
        adapt._to_easy(conn, s, f"{REASON} ({why})")
    return [f"Forme basse ce matin ({why}) : « {hard[0].title} » devient un footing facile. Tu peux la reprendre si tu te sens bien."]


def eased(conn, today: date) -> list[tuple[PlannedSession, PlannedSession]]:
    """(séance allégée ce matin, séance d'origine)."""
    out = []
    changes = storage.get_changes(conn, datetime(2000, 1, 1))
    for s in storage.get_planned(conn, today, today):
        last = next((c for c in reversed(changes) if c.session_id == s.id), None)
        if (s.status == "prevue" and last and last.author == "moteur" and last.reason.startswith(REASON)
                and last.after == s.to_dict()):
            out.append((s, pe.session_from_dict(last.before)))
    return out


def take_back(conn, today: date) -> list[str]:
    """L'athlète se sent bien : il reprend la séance prévue."""
    pairs = eased(conn, today)
    return plan_edit.commit(conn, "Séance du jour reprise malgré la forme basse", pairs, True, today) if pairs else []
