"""Charge d'entraînement (spec §7)."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from datarun.models import DoneSession, PlannedSession

ZONE_COEF = (1.0, 1.5, 2.5, 4.0, 6.0)
INTENSITY_COEF = {"facile": 1.5, "modere": 2.5, "dur": 3.5, "course": 4.0}
MUSCU_COEF = 1.0
SWIM_COEF = 1.5
NO_HR_COEF = 1.5
DPLUS_LOAD_PER_100M = 15.0


def _dplus_load(dplus: float) -> float:
    return (dplus or 0) / 100 * DPLUS_LOAD_PER_100M


def session_load(s: DoneSession) -> float:
    if s.sport == "muscu":
        return s.duration_min * MUSCU_COEF
    if s.sport == "natation":
        return s.duration_min * SWIM_COEF
    zone_min = sum(s.hr_zone_min)
    if zone_min > 0:
        base = sum(m * c for m, c in zip(s.hr_zone_min, ZONE_COEF))
        base += max(s.duration_min - zone_min, 0) * 1.0
    else:
        base = s.duration_min * NO_HR_COEF
    return base + _dplus_load(s.dplus_m)


def planned_load(s: PlannedSession) -> float:
    if s.kind == "muscu":
        return s.duration_min * MUSCU_COEF
    return s.duration_min * INTENSITY_COEF.get(s.intensity, 1.5) + _dplus_load(s.dplus_m)


def daily_loads(sessions: list[DoneSession]) -> dict[date, float]:
    out: dict[date, float] = defaultdict(float)
    for s in sessions:
        out[s.day] += session_load(s)
    return dict(out)


def load_ratio(loads: dict[date, float], today: date) -> tuple[float, float, float | None]:
    acute = sum(loads.get(today - timedelta(days=i), 0.0) for i in range(7))
    chronic = sum(loads.get(today - timedelta(days=i), 0.0) for i in range(28)) / 4
    return acute, chronic, (acute / chronic if chronic else None)
