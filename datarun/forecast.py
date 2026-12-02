"""Pronostic du temps de course, à partir des sorties réelles.

Méthode (volontairement simple et explicable) :
1. Chaque sortie devient un « effort » en km-effort : distance + D+/100. Le TGB 80 vaut 80 + 35 = 115 km-effort.
2. Chaque sortie de 20 km-effort ou plus des 12 derniers mois est extrapolée à la course :
   temps × (115 / effort) ^ K. K > 1 car on ralentit quand l'effort s'allonge. K = 1,12 : au-dessus de la formule de
   Riegel sur route (1,06), parce que la baisse est plus forte en ultra.
3. Moyenne pondérée : une sortie pèse plus si elle est longue, montagneuse et récente.
4. On ajoute les arrêts aux 7 ravitos. La projection au jour J retire un gain d'entraînement supposé (5 % au plus),
   proportionnel à la charge qui reste à faire et à la régularité. C'est une hypothèse, pas une mesure.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from datarun import load, storage
from datarun.config import PLAN_START, RACE_DATE, RACE_DPLUS, RACE_KM, RACE_LIMIT_H
from datarun.models import DoneSession

K = 1.12
MIN_EFFORT = 20
MAX_GAIN = 0.05
AID_STATIONS, AID_MIN = 7, 3
DEFAULT_ADHERENCE = 0.85


def effort_km(km: float, dplus: float) -> float:
    return km + dplus / 100


RACE_EFFORT = effort_km(RACE_KM, RACE_DPLUS)


@dataclass
class Ref:
    session: DoneSession
    effort: float
    predicted: float  # minutes de course, hors arrêts
    weight: float


@dataclass
class Forecast:
    today_min: float       # si la course avait lieu aujourd'hui
    race_min: float        # projection au 24 avril, arrêts compris
    low: float
    high: float
    gain: float            # gain d'entraînement supposé (part)
    adherence: float
    refs: list[Ref]
    longest_share: float   # plus gros effort récent / effort de la course
    margin_min: float      # marge sur la barrière horaire


def _refs(runs: list[DoneSession], today: date, target: float, dplus_per_km: float) -> list[Ref]:
    out = []
    for s in runs:
        e = effort_km(s.distance_km, s.dplus_m)
        age = (today - s.day).days
        if not 0 <= age <= 365 or e < MIN_EFFORT or s.distance_km < 5 or s.duration_min <= 0:
            continue
        hilly = min(s.dplus_m / s.distance_km / dplus_per_km, 1.0) if dplus_per_km else 1.0
        w = min(e / target, 1.0) ** 1.5 * (0.4 + 0.6 * hilly) * 0.5 ** (age / 180)
        out.append(Ref(s, e, s.duration_min * (target / e) ** K, w))
    out.sort(key=lambda r: -r.weight)
    top = out[:8]
    if len(top) <= 5:
        return top
    # parmi les 8 plus pertinentes, on garde la principale et les 4 meilleures : un footing tranquille n'est pas un niveau
    keep = [top[0]] + sorted(top[1:], key=lambda r: r.predicted)[:4]
    return sorted(keep, key=lambda r: -r.weight)


def _mean(refs: list[Ref]) -> float:
    return sum(r.predicted * r.weight for r in refs) / sum(r.weight for r in refs)


def _runs(conn, today: date) -> list[DoneSession]:
    return [s for s in storage.get_done_sessions(conn, today - timedelta(days=365), today) if s.sport == "course"]


def _training_left(conn, today: date) -> tuple[float, float]:
    """(part de la charge du plan encore devant, régularité jusqu'ici)."""
    plan = [s for s in storage.get_planned(conn, PLAN_START, RACE_DATE - timedelta(days=1)) if s.status != "remplacee"]
    total = sum(load.planned_load(s) for s in plan)
    left = sum(load.planned_load(s) for s in plan if s.day >= today and s.status == "prevue")
    past = [s for s in plan if s.status in ("faite", "ratee")]
    adherence = (sum(s.status == "faite" for s in past) / len(past)) if len(past) >= 5 else DEFAULT_ADHERENCE
    return (left / total if total else 0.0), adherence


def forecast(conn, today: date) -> Forecast | None:
    refs = _refs(_runs(conn, today), today, RACE_EFFORT, RACE_DPLUS / RACE_KM)
    if not refs:
        return None
    base, stops = _mean(refs), AID_STATIONS * AID_MIN
    left, adherence = _training_left(conn, today)
    gain = MAX_GAIN * left * adherence
    race = base * (1 - gain) + stops
    share = min(max(r.effort for r in refs) / RACE_EFFORT, 1.0)
    spread = 0.06 + 0.10 * (1 - share)          # plus on a déjà couru long, moins on extrapole
    return Forecast(base + stops, race, race * (1 - spread * 0.8), race * (1 + spread * 1.4), gain, adherence, refs, share,
                    RACE_LIMIT_H * 60 - race)


def history(conn, today: date, points: int = 14, step: int = 14) -> list[tuple[date, float]]:
    """Le pronostic « si c'était aujourd'hui » recalculé avec les seules données connues à chaque date."""
    runs = [s for s in storage.get_done_sessions(conn, today - timedelta(days=365 + points * step), today)
            if s.sport == "course"]
    out = []
    for i in range(points - 1, -1, -1):
        d = today - timedelta(days=i * step)
        refs = _refs([s for s in runs if s.day <= d], d, RACE_EFFORT, RACE_DPLUS / RACE_KM)
        if refs:
            out.append((d, _mean(refs) + AID_STATIONS * AID_MIN))
    return out


@dataclass
class Check:
    session: DoneSession
    predicted: float


def backtest(conn, today: date) -> Check | None:
    """Même calcul appliqué à la plus grosse sortie de l'année, avec seulement les sorties d'avant."""
    runs = _runs(conn, today)
    if not runs:
        return None
    s = max(runs, key=lambda r: effort_km(r.distance_km, r.dplus_m))
    e = effort_km(s.distance_km, s.dplus_m)
    before = [r for r in storage.get_done_sessions(conn, s.day - timedelta(days=365), s.day - timedelta(days=1))
              if r.sport == "course"]
    refs = _refs(before, s.day, e, s.dplus_m / s.distance_km) if e >= 40 else []
    return Check(s, _mean(refs)) if len(refs) >= 3 else None


def hm(minutes: float, step: int = 1) -> str:
    m = int(round(minutes / step) * step)
    return f"{m // 60} h {m % 60:02d}"


def judge(target_min: float, f: Forecast) -> str:
    """Avis en une phrase sur un objectif de temps."""
    t = hm(target_min)
    if target_min < f.low * 0.93:
        return (f"{t} est hors de portée de ce que montrent tes sorties aujourd'hui. Partir sur ce rythme, c'est risquer "
                "d'exploser en deuxième moitié.")
    if target_min < f.low:
        return f"{t} est très ambitieux : il faudrait mieux que le meilleur scénario calculé."
    if target_min < f.race_min * 0.98:
        return f"{t} est ambitieux mais possible si la préparation et la journée se passent bien."
    if target_min <= f.high:
        return f"{t} est réaliste."
    return f"{t} est prudent : tu as de la marge."
