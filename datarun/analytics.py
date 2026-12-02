"""Datacoach : séries hebdo, charge, forme, records."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from datarun import load, plan_engine as pe, storage
from datarun.config import N_WEEKS, PLAN_START
from datarun.models import RUNNING_KINDS, DoneSession


def _targets(conn):
    h0 = float(storage.get_setting(conn, "start_hours", "4.5"))
    d0 = float(storage.get_setting(conn, "start_dplus", "400"))
    return pe.weekly_targets(h0, d0)


@dataclass
class WeekRow:
    week: int
    start: date
    phase: str
    target_h: float
    target_dplus: float
    planned_h: float
    done_h: float
    done_km: float
    done_dplus: float
    zones_min: tuple[float, ...]
    n_planned: int
    n_done: int
    n_missed: int


def weekly_rows(conn, today: date) -> list[WeekRow]:
    out = []
    targets = _targets(conn)
    for w in range(1, N_WEEKS + 1):
        ws = pe.week_start(w)
        we = ws + timedelta(days=6)
        plan = storage.get_planned(conn, ws, we)
        done = [s for s in storage.get_done_sessions(conn, ws, min(we, today)) if s.sport == "course"] \
            if ws <= today else []
        runs = [s for s in plan if s.kind in RUNNING_KINDS and s.status != "remplacee"]
        past = [s for s in plan if s.day < today and s.status != "remplacee"]
        out.append(WeekRow(
            w, ws, pe.phase_of_week(w), targets[w - 1].hours, targets[w - 1].dplus,
            sum(s.duration_min for s in runs) / 60,
            sum(s.duration_min for s in done) / 60, sum(s.distance_km for s in done), sum(s.dplus_m for s in done),
            tuple(sum(s.hr_zone_min[i] for s in done) for i in range(5)),
            len(past), sum(1 for s in past if s.status == "faite"), sum(1 for s in past if s.status == "ratee")))
    return out


@dataclass
class LoadPoint:
    day: date
    load: float
    acute: float
    chronic: float
    ratio: float | None
    fitness: float   # « forme de fond » : moyenne exponentielle 42 j
    fatigue: float   # moyenne exponentielle 7 j
    freshness: float  # fond − fatigue


def load_series(conn, today: date, days: int = 120) -> list[LoadPoint]:
    start = today - timedelta(days=days + 41)
    loads = load.daily_loads(storage.get_done_sessions(conn, start, today))
    out, ctl, atl = [], 0.0, 0.0
    k_ctl, k_atl = 1 - pow(2.718281828, -1 / 42), 1 - pow(2.718281828, -1 / 7)
    d = start
    while d <= today:
        x = loads.get(d, 0.0)
        ctl += (x - ctl) * k_ctl
        atl += (x - atl) * k_atl
        if d > today - timedelta(days=days):
            a, c, r = load.load_ratio(loads, d)
            out.append(LoadPoint(d, x, a, c, r, ctl, atl, ctl - atl))
        d += timedelta(days=1)
    return out


@dataclass
class Record:
    label: str
    value: str
    day: date | None


def _hm(minutes: float) -> str:
    return f"{int(minutes // 60)} h {int(minutes % 60):02d}"


def pace_str(minutes_per_km: float) -> str:
    return f"{int(minutes_per_km)}'{int(round((minutes_per_km % 1) * 60)) % 60:02d}"


def records(conn, today: date) -> list[Record]:
    runs = [s for s in storage.get_done_sessions(conn, date(2000, 1, 1), today) if s.sport == "course"]
    if not runs:
        return []
    out = []
    longest = max(runs, key=lambda s: s.duration_min)
    out.append(Record("Plus longue sortie", _hm(longest.duration_min), longest.day))
    far = max(runs, key=lambda s: s.distance_km)
    out.append(Record("Plus grande distance", f"{far.distance_km:.1f} km", far.day))
    up = max(runs, key=lambda s: s.dplus_m)
    out.append(Record("Plus gros D+", f"{up.dplus_m:.0f} m", up.day))
    climbs = [s for s in runs if s.dplus_m >= 300 and s.duration_min > 0]
    if climbs:
        best = max(climbs, key=lambda s: s.dplus_m / s.duration_min)
        out.append(Record("D+ par heure (sortie ≥ 300 m)", f"{best.dplus_m / best.duration_min * 60:.0f} m/h",
                          best.day))
    fast = [s for s in runs if s.distance_km >= 5 and s.dplus_m < s.distance_km * 15]
    if fast:
        b = min(fast, key=lambda s: s.duration_min / s.distance_km)
        out.append(Record("Allure moy. la plus rapide (≥ 5 km)", f"{pace_str(b.duration_min / b.distance_km)}/km",
                          b.day))
    weeks: dict[date, float] = {}
    for s in runs:
        k = s.day - timedelta(days=s.day.weekday())
        weeks[k] = weeks.get(k, 0) + s.duration_min
    wk = max(weeks, key=weeks.get)
    out.append(Record("Plus grosse semaine", _hm(weeks[wk]), wk))
    return out


def regularity(conn, today: date) -> tuple[int, int]:
    past = [s for s in storage.get_planned(conn, PLAN_START, today - timedelta(days=1))
            if s.status in ("faite", "ratee")]
    return sum(1 for s in past if s.status == "faite"), len(past)


def checkin_series(conn, today: date, days: int = 42):
    return storage.get_checkins(conn, today - timedelta(days=days - 1), today)
