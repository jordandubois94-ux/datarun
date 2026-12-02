"""Modification du plan par l'athlète (page Plan). Tout passe par plan_engine.apply_many : vérifié et journalisé.

Chaque fonction renvoie la liste des problèmes (vide = fait). L'athlète peut passer outre avec force=True, sauf pour une
séance dure pendant une douleur en cours, une séance passée ou déjà faite, et le jour de la course.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime

from datarun import plan_engine as pe, sante, storage
from datarun.config import N_WEEKS, RACE_DATE
from datarun.models import INTENSITIES, KINDS, PlanChange, PlannedSession

AUTHOR = "utilisateur"
STACK = "undo_stack"


def is_race(s: PlannedSession) -> bool:
    return s.day == RACE_DATE and s.kind == "course"


def is_linked(s: PlannedSession) -> bool:
    """Séance créée par la page Courses : elle se modifie là-bas, pour que la date et le plan restent d'accord."""
    return s.source.startswith("course:")


def blocking(msgs: list[str]) -> bool:
    """Vrai si on ne peut pas passer outre."""
    return any("douleur" in m or m.startswith(("Séance passée", "Cette séance", "C'est le jour", "Choisis", "Donne",
                                               "La durée", "Le D+", "Type")) for m in msgs)


def _guard(s: PlannedSession | None) -> list[str]:
    if s is None:
        return ["Cette séance n'existe plus : recharge la page."]
    if is_race(s):
        return ["C'est le jour de la course : on n'y touche pas."]
    if is_linked(s):
        return ["Cette séance est une course : modifie-la dans la page Courses."]
    if s.status in ("faite", "ratee"):
        return ["Cette séance est déjà passée ou faite : elle ne se modifie plus."]
    return []


def day_ok(d: date, today: date) -> list[str]:
    if d < today:
        return ["Séance passée : modification interdite"]
    if not 1 <= pe.week_of(d) <= N_WEEKS:
        return ["Choisis un jour dans les 20 semaines du plan (7 décembre au 25 avril)."]
    return []


def commit(conn, reason: str, changes, force: bool, today: date, log: list[int] | None = None) -> list[str]:
    """log : reçoit les numéros des changements faits."""
    msgs = pe.apply_many(conn, AUTHOR, reason, changes, force=False, today=today, dry_run=True)
    if msgs and (not force or blocking(msgs)):
        return msgs
    ids: list[int] = []
    pe.apply_many(conn, AUTHOR, reason, changes, force=True, today=today, log_ids=ids)
    if log is not None:
        log += ids
    stack = json.loads(storage.get_setting(conn, STACK, "[]"))
    storage.set_setting(conn, STACK, json.dumps((stack + [ids])[-20:]))
    return []


def _clean(s: PlannedSession) -> list[str]:
    if not s.title.strip():
        return ["Donne un nom à la séance."]
    if s.kind not in KINDS or s.intensity not in INTENSITIES:
        return ["Type de séance inconnu."]
    if not 5 <= s.duration_min <= 900:
        return ["La durée doit être entre 5 min et 15 h."]
    if not 0 <= s.dplus_m <= 6000:
        return ["Le D+ doit être entre 0 et 6 000 m."]
    return []


def save(conn, new: PlannedSession, force: bool = False, today: date | None = None) -> list[str]:
    """Enregistre une séance modifiée (même id)."""
    today = today or date.today()
    old = storage.get_planned_by_id(conn, new.id)
    bad = _guard(old) or day_ok(old.day, today) or day_ok(new.day, today) or _clean(new)
    if bad:
        return bad
    new = replace(new, title=new.title.strip(), status="prevue")
    if new == old:
        return []
    return commit(conn, f"Séance modifiée : {new.title}", [(old, new)], force, today)


def add(conn, day: date, kind: str, title: str, duration_min: int, dplus_m: int, intensity: str, description: str,
        force: bool = False, today: date | None = None) -> list[str]:
    today = today or date.today()
    w = pe.week_of(day)
    s = PlannedSession(None, day, w, pe.phase_of_week(min(max(w, 1), N_WEEKS)), kind, title, duration_min, dplus_m,
                       intensity, description, source="utilisateur")
    return day_ok(day, today) or _clean(s) or commit(conn, f"Séance ajoutée : {title}", [(None, s)], force, today)


def delete(conn, sid: int, force: bool = False, today: date | None = None) -> list[str]:
    today = today or date.today()
    s = storage.get_planned_by_id(conn, sid)
    return _guard(s) or day_ok(s.day, today) or commit(conn, f"Séance supprimée : {s.title}", [(s, None)], force, today)


def move(conn, sid: int, day: date, swap: bool = False, force: bool = False, today: date | None = None) -> list[str]:
    """Déplace une séance ; swap=True : les séances prévues ce jour-là prennent sa place."""
    today = today or date.today()
    s = storage.get_planned_by_id(conn, sid)
    bad = _guard(s) or day_ok(s.day, today) or day_ok(day, today)
    if bad or s.day == day:
        return bad
    changes = [(s, replace(s, day=day))]
    if swap:
        for o in storage.get_planned(conn, day, day):
            if is_race(o) or is_linked(o):
                return ["C'est le jour d'une course : on n'y touche pas."]
            if o.status == "prevue":
                changes.append((o, replace(o, day=s.day)))
    verb = "échangée" if len(changes) > 1 else "déplacée"
    return commit(conn, f"{s.title} {verb} : du {s.day:%d/%m} au {day:%d/%m}", changes, force, today)


# ---------- annuler ----------

def can_undo(conn) -> bool:
    return bool(json.loads(storage.get_setting(conn, STACK, "[]")))


def undo_last(conn, today: date | None = None) -> tuple[bool, str]:
    """Annule le dernier changement fait par l'athlète, si rien d'autre n'a touché ces séances depuis."""
    today = today or date.today()
    stack = json.loads(storage.get_setting(conn, STACK, "[]"))
    if not stack:
        return False, "Rien à annuler."
    ids = set(stack.pop())
    group = [c for c in storage.get_changes(conn, datetime(2000, 1, 1)) if c.id in ids]
    changes = []
    for c in group:
        cur = storage.get_planned_by_id(conn, c.session_id)
        if (cur.to_dict() if cur else None) != c.after:
            storage.set_setting(conn, STACK, json.dumps(stack))
            return False, "Cette séance a changé depuis (bilan du jour, synchro ou coach) : je ne peux plus l'annuler."
        changes.append((cur, pe.session_from_dict(c.before) if c.before else None))
    msgs = pe.apply_many(conn, AUTHOR, "", changes, today=today, dry_run=True)
    if blocking(msgs):
        return False, msgs[0]
    pe.apply_many(conn, AUTHOR, f"Annulation : {group[0].reason}", changes, force=True, today=today)
    storage.set_setting(conn, STACK, json.dumps(stack))
    return True, f"Annulé : {group[0].reason}"


# ---------- rétablir après une douleur guérie ----------

def softened(conn, today: date) -> list[tuple[PlannedSession, PlannedSession]]:
    """(séance actuelle, séance d'origine) pour chaque séance à venir allégée ou retirée à cause d'une douleur.
    Vide tant qu'une douleur est en cours ; ignore les séances retouchées depuis."""
    if sante.list_pains(conn, active_only=True) or pe.pain_days(conn, today, today):
        return []
    by_session: dict[int, list[PlanChange]] = {}
    for c in storage.get_changes(conn, datetime(2000, 1, 1)):
        if c.session_id:
            by_session.setdefault(c.session_id, []).append(c)
    out = []
    for s in storage.get_planned(conn, today, RACE_DATE):
        if s.status not in ("prevue", "remplacee"):
            continue
        origin, state, undone = None, s.to_dict(), 0
        for c in reversed(by_session.get(s.id, [])):
            # un changement de l'athlète qu'il a lui-même annulé ne compte pas
            if c.author == AUTHOR and c.after == state and c.before:
                if c.reason.startswith("Annulation"):
                    undone, state = undone + 1, c.before
                    continue
                if undone:
                    undone, state = undone - 1, c.before
                    continue
            if c.author != "moteur" or not c.reason.startswith("Douleur") or c.after != state or not c.before:
                break
            origin = state = c.before
        if origin:
            out.append((s, pe.session_from_dict(origin)))
    return out


def restore_softened(conn, today: date, force: bool = False, author: str = AUTHOR) -> list[str]:
    pairs = softened(conn, today)
    if not pairs:
        return []
    reason = "Douleur levée : séances d'origine remises"
    if author != AUTHOR:                 # le coach : pas dans la pile d'annulation de l'athlète
        return pe.apply_many(conn, author, reason, pairs, force=False, today=today)
    return commit(conn, reason, pairs, force, today)
