"""Génération du plan (spec §6), validation et application des changements (spec §5, §7)."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from datarun import storage
from datarun.config import (CLUB_END, COTE_COURTE, COTE_LONGUE, CROSS_DATE, DPLUS_GROWTH, HOURS_GROWTH, N_WEEKS, PEAK_DPLUS, PEAK_HOURS,
                            PLAN_START, RACE_DATE, RACE_DPLUS, RECOVERY_FACTOR)
from datarun.models import HARD, RUNNING_KINDS, DoneSession, PlanChange, PlannedSession

WEEK_TYPES = ["charge", "charge", "charge", "recup", "cross", "charge", "charge", "recup", "charge", "charge",
              "charge", "recup", "charge", "charge", "charge", "recup", "charge_fin", "affutage1", "affutage2",
              "course"]

LONG_SHARE = {"developpement": 0.40, "specifique": 0.55, "affutage": 0.45}
DPLUS_WEIGHTS = {"sortie_longue": 0.5, "sortie_dplus": 0.3, "seuil_montee": 0.1, "cotes": 0.1,
                 "tapis_incline": 0.1}
LONG_MIN, LONG_MAX = 90, 390
LONG_STEP = 30  # la sortie longue ne grandit pas de plus de 30' d'un coup

PHASE_LABEL = {"base": "Base", "cross": "Cross", "developpement": "Développement", "specifique": "Spécifique",
               "affutage": "Affûtage", "course": "Course"}


# ---------------- calendrier ----------------

def phase_of_week(w: int) -> str:
    if w <= 4:
        return "base"
    if w == 5:
        return "cross"
    if w <= 11:
        return "developpement"
    if w <= 17:
        return "specifique"
    if w <= 19:
        return "affutage"
    return "course"


def week_start(w: int) -> date:
    return PLAN_START + timedelta(days=7 * (w - 1))


def week_of(day: date) -> int:
    if day < PLAN_START:
        return 0
    w = (day - PLAN_START).days // 7 + 1
    return min(w, N_WEEKS + 1)


# ---------------- cibles hebdo ----------------

@dataclass
class WeekTarget:
    week: int
    hours: float
    dplus: float


def _series(start: float, growth: float, peak: float, race_value: float) -> list[float]:
    out, last_charge, top = [], None, start
    for typ in WEEK_TYPES:
        if typ == "charge":
            v = start if last_charge is None else min(last_charge * growth, peak)
            last_charge = v
            top = max(top, v)
        elif typ == "recup":
            v = RECOVERY_FACTOR * last_charge
        elif typ == "cross":
            v = 0.85 * last_charge
        elif typ == "charge_fin":
            v = 0.9 * top
        elif typ == "affutage1":
            v = 0.7 * top
        elif typ == "affutage2":
            v = 0.5 * top
        else:
            v = race_value
        out.append(v)
    return out


def weekly_targets(start_hours: float, start_dplus: float) -> list[WeekTarget]:
    h = _series(start_hours, HOURS_GROWTH, PEAK_HOURS, 3.0)
    d = _series(start_dplus, DPLUS_GROWTH, PEAK_DPLUS, 100.0)
    return [WeekTarget(i + 1, h[i], d[i]) for i in range(N_WEEKS)]


def start_levels(done: list[DoneSession]) -> tuple[float, float]:
    first = PLAN_START - timedelta(days=28)
    runs = [s for s in done if s.sport == "course" and first <= s.day < PLAN_START]
    hours = sum(s.duration_min for s in runs) / 60 / 4
    dplus = sum(s.dplus_m for s in runs) / 4
    return min(max(hours, 4.5), 5.0), max(dplus, 400.0)


# ---------------- contenu des séances ----------------

def _desc(kind: str, phase: str, minutes: int) -> tuple[str, str, str]:
    """(titre, description, intensité)."""
    if kind == "footing":
        return "Footing facile", f"{minutes}' en endurance, aisance respiratoire.", "facile"
    if kind == "tapis_incline":
        return "Tapis incliné", f"{minutes}' en montée facile (8–12 %), cadence courte.", "facile"
    if kind == "cotes":
        if phase in ("specifique",):
            body = "20' échauffement · 5 × 4' en côte longue tempo, récup descente trottinée · retour au calme"
        elif phase == "affutage":
            body = "20' échauffement · 6 × 1' en côte vive · retour au calme"
        else:
            body = f"20' échauffement · 10 × 45\" en côte vive ({COTE_COURTE}), récup descente · retour au calme"
        return "Côtes", body, "dur"
    if kind == "seuil_montee":
        return ("Seuil en montée",
                f"15' échauffement · 3 × 8' au seuil sur tapis 6–8 % ou longue côte ({COTE_LONGUE}), récup 2' · retour au calme",
                "dur")
    if kind == "sortie_dplus":
        return ("Sortie D+", f"{minutes}' vallonnés ({COTE_LONGUE} ou tapis), montée en marche active si ça raidit.",
                "modere")
    if kind == "sortie_longue":
        where = COTE_LONGUE.capitalize() if phase != "base" else "vallonné si possible"
        return (f"Sortie longue {minutes // 60} h {minutes % 60:02d}",
                f"{where}, allure facile, travaille les descentes en relâchement. Teste boisson et ravito.",
                "facile")
    if kind == "muscu":
        return "Muscu", "Renforcement : squats, fentes, excentrique quadriceps (descente), gainage.", "modere"
    raise ValueError(kind)


def _session(day: date, w: int, kind: str, minutes: int, source: str = "plan", title: str | None = None,
             intensity: str | None = None, description: str | None = None, dplus: int = 0) -> PlannedSession:
    phase, minutes = phase_of_week(w), int(round(minutes))
    if title is None:
        t, d, i = _desc(kind, phase, minutes)
        title, description, intensity = t, description or d, intensity or i
    return PlannedSession(None, day, w, phase, kind, title, int(round(minutes)), dplus, intensity,
                          description or "", source=source)


def _spread_dplus(sessions: list[PlannedSession], total: float) -> None:
    present = [s for s in sessions if s.kind in DPLUS_WEIGHTS]
    wsum = sum(DPLUS_WEIGHTS[s.kind] for s in present)
    for s in present:
        s.dplus_m = int(round(total * DPLUS_WEIGHTS[s.kind] / wsum / 10) * 10)


def build_week(w: int, target: WeekTarget, prev_long_max: int | None = None) -> list[PlannedSession]:
    ws = week_start(w)
    day = lambda i: ws + timedelta(days=i)  # noqa: E731
    typ = WEEK_TYPES[w - 1]
    phase = phase_of_week(w)
    total = target.hours * 60
    out: list[PlannedSession] = []

    if w == N_WEEKS:  # semaine de course
        out = [
            _session(day(1), w, "footing", 40),
            _session(day(2), w, "footing", 40, title="Footing + accélérations",
                     description="40' facile avec 6 accélérations de 20\" en fin de séance.", intensity="facile"),
            _session(day(4), w, "footing", 25, title="Footing de veille",
                     description="25' très facile. Prépare ton sac et ton matériel obligatoire.", intensity="facile"),
            _session(RACE_DATE, w, "course", 720, title="Trail du Grand Ballon 80 km", intensity="course",
                     description="Départ à 5 h du Markstein (Hôtel Wolf). Pars prudemment, mange et bois dès la première heure.",
                     dplus=RACE_DPLUS),
        ]
        return out

    if day(6) <= CLUB_END:  # semaines club
        out.append(_session(day(0), w, "club", 60, "club", "Club : muscu + footing", "modere",
                            "Séance du club (contenu décidé par le club)."))
        if w >= 3 and typ == "charge":
            out.append(_session(day(1), w, "footing", 30))
        out.append(_session(day(2), w, "club", 75, "club", "Club : fractionné", "dur",
                            "Séance du club (contenu décidé par le club)."))
        out.append(_session(day(4), w, "club", 75, "club", "Club : seuil", "dur",
                            "Séance du club (contenu décidé par le club)."))
        out.append(_session(day(5), w, "muscu", 60))
        if CROSS_DATE == day(6):
            out.append(_session(day(6), w, "course", 45, title="Cross", intensity="course",
                                description="Échauffement 20', course à fond, retour au calme."))
        else:
            used = sum(s.duration_min for s in out if s.kind in RUNNING_KINDS)
            longm = min(max(total - used, LONG_MIN), LONG_MAX)
            out.append(_session(day(6), w, "sortie_longue", longm))
        _spread_dplus(out, target.dplus)
        return out

    # semaines solo
    light = typ in ("recup", "affutage1", "affutage2")
    cap = LONG_MAX if prev_long_max is None else min(LONG_MAX, max(prev_long_max + LONG_STEP, LONG_MIN))
    longm = min(max(total * LONG_SHARE[phase], LONG_MIN), cap)
    mon = _session(day(0), w, "footing", 45, description="45' facile + renfo 20' (gainage, proprioception).")
    wed = _session(day(2), w, "cotes", 45 if light else 60)
    fri = _session(day(4), w, "seuil_montee", 60)
    fixed = [mon, wed, fri]
    rem = total - longm - sum(s.duration_min for s in fixed)
    extras: list[PlannedSession] = []
    if w >= 9 and typ in ("charge", "charge_fin") and rem >= 60:
        sat = min(120, max(60, rem * 0.6))
        extras.append(_session(day(5), w, "sortie_dplus", int(round(sat / 5) * 5)))
        rem -= extras[-1].duration_min
    if rem >= 40:
        extras.append(_session(day(1), w, "footing", 40))
        rem -= 40
    if rem >= 45:
        extras.append(_session(day(3), w, "tapis_incline", 45))
        rem -= 45
    if rem > 0:  # reliquat : sortie longue (dans le plafond), puis allonger les footings jusqu'à 60'
        add = min(rem, cap - longm)
        longm += add
        rem -= add
        for s in [mon] + [e for e in extras if e.kind in ("footing", "tapis_incline")]:
            if rem <= 0:
                break
            add = int(min(rem, 60 - s.duration_min) // 5 * 5)
            if add > 0:
                s.duration_min += int(add)
                rem -= add
    out = fixed + extras + [_session(day(5), w, "muscu", 45),
                            _session(day(6), w, "sortie_longue", int(round(longm / 5) * 5))]
    out.sort(key=lambda s: (s.day, s.kind == "muscu"))
    _spread_dplus(out, target.dplus)
    return out


def generate_plan(start_hours: float, start_dplus: float) -> list[PlannedSession]:
    out: list[PlannedSession] = []
    longest = None
    hours: dict[int, float] = {}
    for t in weekly_targets(start_hours, start_dplus):
        prev = [hours[p] for p in range(max(t.week - 3, 1), t.week)]
        week = _build_capped(t, longest, prev)
        hours[t.week] = week_hours(week)
        out.extend(week)
        longest = _longest(week, longest)
    return out


def _build_capped(t: WeekTarget, longest: int | None, prev_hours: list[float]) -> list[PlannedSession]:
    """Construit la semaine en respectant la règle des +10 % sur les semaines de charge."""
    week = build_week(t.week, t, longest)
    if not prev_hours or WEEK_TYPES[t.week - 1] not in CONTROLLED_TYPES:
        return week
    limit = max(prev_hours) * HOURS_GROWTH
    target = t
    for _ in range(40):
        if week_hours(week) <= limit + 1e-9:
            break
        target = replace(target, hours=target.hours - 5 / 60)
        week = build_week(t.week, target, longest)
    return week


def _longest(sessions: list[PlannedSession], current: int | None) -> int | None:
    longs = [s.duration_min for s in sessions if s.kind == "sortie_longue"]
    if not longs:
        return current
    return max(longs + ([current] if current else []))


def ensure_plan(conn) -> bool:
    if storage.has_plan(conn):
        return False
    done = storage.get_done_sessions(conn, PLAN_START - timedelta(days=28), PLAN_START - timedelta(days=1))
    h, d = start_levels(done)
    storage.set_setting(conn, "start_hours", f"{h:.3f}")
    storage.set_setting(conn, "start_dplus", f"{d:.1f}")
    sessions = generate_plan(h, d)
    storage.insert_planned(conn, sessions)
    storage.log_change(conn, PlanChange("moteur", f"Plan initial ({h:.1f} h, {d:.0f} m D+ en S1)", None, None,
                                        {"seances": len(sessions)}))
    return True


def regenerate_from(conn, from_day: date, reason: str, author: str) -> int:
    h = float(storage.get_setting(conn, "start_hours", "4.5"))
    d = float(storage.get_setting(conn, "start_dplus", "400"))
    existing = storage.get_planned(conn, from_day, RACE_DATE + timedelta(days=7))
    mine = {s.id for s in existing if s.source == "utilisateur" or s.source.startswith("muscu:")}   # choisies par l'athlète
    for s in existing:
        if s.status == "prevue" and s.id not in mine:
            storage.delete_planned(conn, s.id)
    locked_days = {s.day for s in existing if s.status != "prevue"}
    my_muscu = {s.day for s in existing if s.id in mine and s.kind == "muscu"}
    targets = weekly_targets(h, d)
    first_w = max(week_of(from_day), 1)
    longest = _longest(storage.get_planned(conn, PLAN_START, week_start(first_w) - timedelta(days=1)), None)
    hours = {p: week_hours(storage.get_planned(conn, *_week_bounds(p))) for p in range(max(first_w - 3, 1), first_w)}
    new = []
    for w in range(first_w, N_WEEKS + 1):
        prev = [hours[p] for p in range(max(w - 3, 1), w) if p in hours]
        week = _build_capped(targets[w - 1], longest, prev)
        hours[w] = week_hours(week)
        longest = _longest(week, longest)
        new += [s for s in week if s.day >= from_day and s.day not in locked_days
                and not (s.kind == "muscu" and s.day in my_muscu)]
    storage.insert_planned(conn, new)
    storage.log_change(conn, PlanChange(author, reason, None, None,
                                        {"regenere_depuis": from_day.isoformat(), "seances": len(new)}))
    return len(new)


# ---------------- validation et changements ----------------

CONTROLLED_TYPES = ("charge", "charge_fin")


def _live(s: PlannedSession) -> bool:
    return s.status in ("prevue", "faite")


def week_hours(sessions: list[PlannedSession]) -> float:
    """Heures de course faites ou à faire. Une séance ratée ne compte pas : le corps ne l'a pas courue."""
    return sum(s.duration_min for s in sessions if s.kind in RUNNING_KINDS and _live(s)) / 60


def _hard_pairs(sessions: list[PlannedSession]) -> list[str]:
    days = sorted({s.day for s in sessions if s.intensity in HARD and _live(s)})
    return [f"Deux séances dures d'affilée : {a:%d/%m} et {b:%d/%m}"
            for a, b in zip(days, days[1:]) if (b - a).days == 1]


def validate_week(week_sessions: list[PlannedSession], prev_weeks_hours: list[float],
                  pain_days: set[date]) -> list[str]:
    msgs = _hard_pairs(week_sessions)
    weeks = [s.week for s in week_sessions]
    w = max(set(weeks), key=weeks.count) if weeks else 0
    if prev_weeks_hours and 1 <= w <= N_WEEKS and WEEK_TYPES[w - 1] in CONTROLLED_TYPES:
        h, ref = week_hours([s for s in week_sessions if s.week == w]), max(prev_weeks_hours)
        if h > ref * HOURS_GROWTH + 1e-9:
            msgs.append(f"Volume {h:.1f} h : plus de +10 % par rapport aux 3 semaines précédentes ({ref:.1f} h)")
    for s in sorted(week_sessions, key=lambda s: s.day):
        if s.intensity in HARD and _live(s) and s.day in pain_days:
            msgs.append(f"Séance dure le {s.day:%d/%m} alors qu'une douleur est signalée")
    return msgs


def pain_days(conn, start: date, end: date) -> set[date]:
    """Une douleur reste active du check-in qui la signale jusqu'au prochain check-in sans douleur."""
    checkins = storage.get_checkins(conn, start - timedelta(days=60), end)
    out: set[date] = set()
    for i, c in enumerate(checkins):
        if not c.douleur:
            continue
        nxt = next((n.day for n in checkins[i + 1:] if not n.douleur), end + timedelta(days=1))
        d = max(c.day, start)
        while d < nxt and d <= end:
            out.add(d)
            d += timedelta(days=1)
    return out


def _week_bounds(w: int) -> tuple[date, date]:
    s = week_start(w)
    return s, s + timedelta(days=6)


def _week_violations(conn, w: int, ws: date, we: date, sim: list[PlannedSession], removed: set = frozenset(),
                     added: list[PlannedSession] = ()) -> tuple[list[str], float]:
    """removed / added : changements en cours, pour que les semaines de référence en tiennent compte aussi."""
    prev = []
    for p in range(max(w - 3, 1), w):
        a, b = _week_bounds(p)
        prev.append(week_hours([s for s in storage.get_planned(conn, a, b) if s.id not in removed]
                               + [s for s in added if a <= s.day <= b]))
    week_only = [s for s in sim if ws <= s.day <= we]
    msgs = validate_week(week_only, prev, pain_days(conn, ws, we))
    msgs += [m for m in _hard_pairs(sim) if m not in msgs]
    return msgs, week_hours(week_only)


def session_from_dict(d: dict) -> PlannedSession:
    return PlannedSession(**{**d, "day": date.fromisoformat(d["day"])})


def apply_change(conn, author: str, reason: str, before: PlannedSession | None, after: PlannedSession | None,
                 force: bool = False, today: date | None = None) -> list[str]:
    """Modifier (before et after), ajouter (before=None) ou supprimer (after=None) une séance. Voir apply_many."""
    return apply_many(conn, author, reason, [(before, after)], force, today)


def apply_many(conn, author: str, reason: str, changes: list[tuple[PlannedSession | None, PlannedSession | None]],
               force: bool = False, today: date | None = None, dry_run: bool = False,
               log_ids: list[int] | None = None) -> list[str]:
    """Applique plusieurs changements d'un bloc (un échange, par exemple), vérifiés sur le résultat final.
    Seules les infractions que les changements CRÉENT bloquent : une infraction déjà présente dans la semaine
    n'empêche pas de modifier autre chose. dry_run : vérifie seulement."""
    today = today or date.today()
    if any(s is not None and s.day < today for c in changes for s in c):
        return ["Séance passée : modification interdite"]
    changes = [(b, None if a is None else replace(a, week=week_of(a.day), phase=phase_of_week(max(week_of(a.day), 1))))
               for b, a in changes]
    removed = {b.id for b, _ in changes if b is not None}
    added = [a for _, a in changes if a is not None]
    msgs: list[str] = []
    seen: set[tuple[date, date]] = set()
    for s_ref in [x for c in changes for x in c if x is not None]:
        w = week_of(s_ref.day)
        ws, we = _week_bounds(w) if 1 <= w <= N_WEEKS else (s_ref.day, s_ref.day)
        if (ws, we) in seen:
            continue
        seen.add((ws, we))
        lo, hi = ws - timedelta(days=1), we + timedelta(days=1)
        current = storage.get_planned(conn, lo, hi)
        sim = [s for s in current if s.id not in removed] + [a for a in added if lo <= a.day <= hi]
        old, old_h = _week_violations(conn, w, ws, we, current)
        new, new_h = _week_violations(conn, w, ws, we, sim, removed, added)
        for m in new:
            if m in msgs or m in old:
                continue
            if m.startswith("Volume") and any(o.startswith("Volume") for o in old) and new_h <= old_h + 1e-9:
                continue
            msgs.append(m)
    if dry_run or (msgs and not force):
        return msgs
    for before, after in changes:
        if before is not None and after is not None:
            after.id = before.id
            storage.update_planned(conn, after)
        elif after is not None:
            wanted = after.id
            storage.insert_planned(conn, [after])
            if wanted and storage.get_planned_by_id(conn, wanted) is None:   # annulation d'une suppression : même numéro
                conn.execute("UPDATE planned_sessions SET id=? WHERE id=?", (wanted, after.id))
                conn.commit()
                after.id = wanted
        elif before is not None:
            storage.delete_planned(conn, before.id)
        cid = storage.log_change(conn, PlanChange(author, reason, (before or after).id,
                                                  before.to_dict() if before else None,
                                                  after.to_dict() if after else None, forced=bool(msgs)))
        if log_ids is not None:
            log_ids.append(cid)
    return msgs


def set_status(conn, s: PlannedSession, status: str, reason: str, done_group_id: int | None = None) -> None:
    """Changement de statut (fait / raté / remplacé) : pas de validation, mais journalisé."""
    before = s.to_dict()
    s.status = status
    if done_group_id is not None:
        s.done_group_id = done_group_id
    storage.update_planned(conn, s)
    storage.log_change(conn, PlanChange("moteur", reason, s.id, before, s.to_dict()))
