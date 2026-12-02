"""Les autres courses, avant le Grand Ballon : calendrier, estimation du temps, adaptation du plan autour, résultat.

Ajouter une course remplace la séance du jour, allège les jours d'avant selon son importance et ceux d'après selon son effort.
Ces changements passent par le moteur, sont montrés avant d'être faits, et sont défaits si la course est supprimée.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from datarun import forecast, plan_edit, plan_engine as pe, storage
from datarun.config import N_WEEKS, RACE_DATE
from datarun.models import HARD, RUNNING_KINDS, PlanChange, PlannedSession

TYPES = {"trail": "Trail", "route": "Route", "cross": "Cross", "autre": "Autre"}
# importance → (nom, explication, jours allégés avant)
NIVEAUX = {
    "objectif": ("Objectif", "Tu veux ton meilleur temps. 5 jours allégés avant.", 5),
    "preparation": ("Préparation", "Tu cours bien, sans tout donner. 2 jours allégés avant.", 2),
    "entrainement": ("Entraînement", "Elle remplace la sortie longue, à allure facile. La veille seulement est allégée.", 1),
}
SEEDED = "courses_seed"


@dataclass
class Course:
    id: int | None
    nom: str
    jour: date
    km: float
    dplus: int = 0
    type: str = "trail"
    niveau: str = "preparation"
    lieu: str = ""
    heure: str | None = None
    objectif_min: int | None = None
    lien: str = ""
    note: str = ""
    resultat_min: float | None = None
    changes: str = "[]"              # numéros des changements faits dans le plan

    @property
    def effort(self) -> float:
        return forecast.effort_km(self.km, self.dplus)


COLS = ("nom", "jour", "km", "dplus", "type", "niveau", "lieu", "heure", "objectif_min", "lien", "note", "resultat_min", "changes")


def _row(r) -> Course:
    return Course(r["id"], *(date.fromisoformat(r[c]) if c == "jour" else r[c] for c in COLS))


def _seed(conn) -> None:
    """Le cross déjà dans le plan devient une vraie course, une seule fois."""
    if not storage.has_plan(conn) or not storage.set_setting_once(conn, SEEDED, "1"):
        return
    for s in storage.get_planned(conn, pe.week_start(1), RACE_DATE - timedelta(days=1)):
        if s.kind == "course" and not s.source.startswith("course:"):
            c = Course(None, s.title, s.day, 9, 0, "cross" if "cross" in s.title.lower() else "autre",
                       note="Distance à compléter quand tu la connais.")
            storage.update_planned(conn, replace(s, source=f"course:{_write(conn, c)}"))


def liste(conn) -> list[Course]:
    _seed(conn)
    return [_row(r) for r in conn.execute("SELECT * FROM courses ORDER BY jour, id").fetchall()]


def get(conn, cid: int) -> Course | None:
    return next((c for c in liste(conn) if c.id == cid), None)


def _write(conn, c: Course) -> int:
    vals = [getattr(c, k).isoformat() if k == "jour" else getattr(c, k) for k in COLS]
    if c.id is None:
        cid = conn.execute(f"INSERT INTO courses ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})", vals).lastrowid
    else:
        cid = c.id
        conn.execute(f"UPDATE courses SET {','.join(k + '=?' for k in COLS)} WHERE id=?", (*vals, cid))
    conn.commit()
    return cid


def check(conn, c: Course) -> list[str]:
    if not c.nom.strip() or len(c.nom) > 80:
        return ["Donne un nom à la course (80 caractères maximum)."]
    if c.jour >= RACE_DATE:
        return ["Choisis un jour avant le Grand Ballon (24 avril)."]
    if c.type not in TYPES or c.niveau not in NIVEAUX:
        return ["Choix inconnu."]
    if not 0.5 <= c.km <= 200 or not 0 <= c.dplus <= 15000:
        return ["Vérifie la distance et la montée."]
    if any(v is not None and not 1 <= v <= 3000 for v in (c.objectif_min, c.resultat_min)):
        return ["Vérifie le temps."]
    if c.lien and not c.lien.startswith(("https://", "http://")):
        return ["Le lien doit commencer par https://"]
    if any(x.id != c.id and x.jour == c.jour for x in liste(conn)):
        return ["Tu as déjà une course ce jour-là."]
    return []


# ---------- estimation ----------

def estimate(conn, c: Course, today: date) -> tuple[float, float, float] | None:
    """(temps, bas, haut) en minutes, à partir des meilleures sorties comparables des 12 derniers mois."""
    target, steep = c.effort, c.dplus / c.km
    k = 1.06 if target < 45 else forecast.K
    preds = []
    for a in storage.get_activities(conn, today - timedelta(days=365), min(today, c.jour - timedelta(days=1))):
        km = (a.distance_m or 0) / 1000
        if storage.sport_of(a.type_key) != "course" or km < 3 or not a.duration_s:
            continue
        e = forecast.effort_km(km, a.dplus_m or 0)
        if not 0.4 <= e / target <= 4 or (steep >= 20 and (a.dplus_m or 0) / km < steep * 0.4):
            continue
        preds.append(a.duration_s / 60 * (target / e) ** k)
    if len(preds) < 3:
        return None
    best = sorted(preds)[:3]                 # les meilleures sorties disent le niveau, pas les footings
    m = sum(best) / 3
    return m, m * 0.95, m * 1.10


# ---------- effet sur le plan ----------

def _easy(s: PlannedSession, minutes: int, why: str) -> PlannedSession:
    return replace(s, kind="footing", intensity="facile", title=f"Footing facile ({why})", duration_min=min(minutes, s.duration_min),
                   dplus_m=0, description=f"Remplace « {s.title} ». Facile, sans forcer.")


def recovery_days(c: Course) -> int:
    n = 1 if c.effort < 12 else 2 if c.effort < 25 else 4 if c.effort < 45 else 7
    return max(1, n // 2) if c.niveau == "entrainement" else n


def session(conn, c: Course) -> PlannedSession | None:
    return next((s for s in storage.get_planned(conn, pe.week_start(1), RACE_DATE) if s.source == f"course:{c.id}"), None)


def _race(conn, c: Course, today: date) -> PlannedSession:
    est = estimate(conn, c, today)
    w = pe.week_of(c.jour)
    easy = c.niveau == "entrainement"
    return PlannedSession(None, c.jour, w, pe.phase_of_week(w), "course", c.nom,
                          int(max(5, min(c.objectif_min or (est[0] if est else c.effort * 6), 900))), min(c.dplus, 6000),
                          "modere" if easy else "course",
                          "Cours-la comme une sortie longue : facile, teste matériel et ravitaillement." if easy else
                          "Échauffe-toi, pars un peu en dessous de ton allure, finis fort.", source=f"course:{c.id}")


def plan_changes(conn, c: Course, today: date) -> list[tuple[PlannedSession | None, PlannedSession | None]]:
    """Ce qui changerait dans le plan. Vide si la course est passée ou hors des 20 semaines."""
    if c.jour < today or not 1 <= pe.week_of(c.jour) <= N_WEEKS:
        return []
    race = _race(conn, c, today)

    def prev(d: date) -> list[PlannedSession]:
        if d < today:
            return []
        return [s for s in storage.get_planned(conn, d, d) if s.status == "prevue" and not plan_edit.is_race(s)
                and (s.kind != "course" or s.source == f"course:{c.id}")]

    out: list[tuple[PlannedSession | None, PlannedSession | None]] = []
    day = prev(c.jour)
    base = next((s for s in day if s.source == f"course:{c.id}"), None) or next((s for s in day if s.kind in RUNNING_KINDS), None)
    out.append((base, replace(race, id=base.id) if base else race))
    out += [(s, None) for s in day if s is not base]

    before = NIVEAUX[c.niveau][2]
    for k in range(1, before + 1):
        for s in prev(c.jour - timedelta(days=k)):
            if s.kind == "muscu":
                if c.niveau != "entrainement" and k <= (3 if c.niveau == "objectif" else 2):
                    out.append((s, None))
            elif s.intensity in HARD or s.kind in ("sortie_longue", "sortie_dplus"):
                out.append((s, _easy(s, 30 if k == 1 else 40, f"avant {c.nom}")))
            elif c.niveau != "entrainement" and s.kind in RUNNING_KINDS:
                m = min(s.duration_min, 30) if k == 1 else int(round(s.duration_min * 0.7 / 5) * 5) if c.niveau == "objectif" else s.duration_min
                if m != s.duration_min:
                    out.append((s, replace(s, duration_min=m, dplus_m=0)))

    rec = recovery_days(c)
    for k in range(1, rec + 1):
        for s in prev(c.jour + timedelta(days=k)):
            if s.kind == "muscu":
                if k <= (3 if rec >= 4 else 1):
                    out.append((s, None))
            elif s.intensity in HARD or s.kind in ("sortie_longue", "sortie_dplus"):
                if k >= 5 and s.kind == "sortie_longue":          # une semaine après : sortie longue courte, pas un simple footing
                    out.append((s, replace(_easy(s, 90, f"après {c.nom}"), kind="sortie_longue", title=f"Sortie longue courte (après {c.nom})")))
                else:
                    out.append((s, _easy(s, 40, f"après {c.nom}")))
            elif k == 1 and s.kind in RUNNING_KINDS and s.duration_min > 30:
                out.append((s, replace(s, duration_min=30, dplus_m=0)))
    return [(a, b) for a, b in out if a != b]


def describe(a: PlannedSession | None, b: PlannedSession | None) -> str:
    day = (a or b).day
    if a is None:
        return f"{day:%d/%m} : {b.title}"
    if b is None:
        return f"{day:%d/%m} : « {a.title} » retirée"
    if a.title == b.title:
        return f"{day:%d/%m} : {b.title}, {a.duration_min} → {b.duration_min} min"
    return f"{day:%d/%m} : « {a.title} » → {b.title}, {b.duration_min} min"


def warnings(c: Course) -> list[str]:
    left = (RACE_DATE - c.jour).days
    if left <= 14:
        return ["C'est à moins de 2 semaines du Grand Ballon : tu risques d'arriver fatigué. Je te le déconseille."]
    if left <= 28 and c.effort > 35 and c.niveau != "entrainement":
        return ["Une course longue à moins de 4 semaines du Grand Ballon laisse des traces. Cours-la en « Entraînement »."]
    if c.effort > 70 and left <= 56:
        return ["C'est un très gros effort, 2 mois au plus avant ton objectif. Une course deux fois plus courte t'aiderait davantage."]
    return []


def _changes(conn) -> list[PlanChange]:
    return storage.get_changes(conn, datetime(2000, 1, 1))


def _revert(conn, c: Course, today: date) -> int:
    """Défait les changements faits pour cette course, sauf ceux retouchés depuis. Renvoie le nombre de séances laissées."""
    ids = set(json.loads(c.changes or "[]"))
    back, left = [], 0
    for ch in [x for x in _changes(conn) if x.id in ids]:
        cur = storage.get_planned_by_id(conn, ch.session_id)
        same = (cur.to_dict() if cur else None) == ch.after
        days = [date.fromisoformat(x["day"]) for x in (ch.before, ch.after) if x]
        if same and all(d >= today for d in days):
            back.append((cur, pe.session_from_dict(ch.before) if ch.before else None))
        elif not same:
            left += 1
    if back:
        pe.apply_many(conn, plan_edit.AUTHOR, f"« {c.nom} » retirée du plan", back, force=True, today=today)
    return left


def adaptee(conn, c: Course) -> bool:
    """Vrai si les jours autour ont été allégés (et pas seulement la course posée à sa date)."""
    return bool(json.loads(c.changes or "[]")) and session(conn, c) is not None


def preview(conn, c: Course, today: date) -> tuple[list[str], list[str]]:
    """(changements en clair, avertissements du moteur), sans rien modifier."""
    ch = plan_changes(conn, c, today)
    msgs = pe.apply_many(conn, plan_edit.AUTHOR, "", ch, today=today, dry_run=True) if ch else []
    return [describe(a, b) for a, b in sorted(ch, key=lambda x: (x[0] or x[1]).day)], msgs


def put_in_plan(conn, cid: int, today: date, force: bool = False) -> list[str]:
    """Adapte le plan autour de la course. Renvoie les avertissements si rien n'a été fait."""
    c = get(conn, cid)
    if c is None or adaptee(conn, c):
        return []
    changes = plan_changes(conn, c, today)
    ids: list[int] = []
    msgs = plan_edit.commit(conn, f"Course « {c.nom} »", changes, force, today, log=ids) if changes else []
    if not msgs and changes:
        _write(conn, replace(c, changes=json.dumps(ids)))
    return msgs


def save(conn, c: Course, today: date) -> tuple[int | None, list[str]]:
    """Enregistre la course : (numéro, messages). Numéro None = rien d'enregistré.
    Si elle est déjà dans le plan, le plan suit (date, durée, importance)."""
    c = replace(c, nom=c.nom.strip(), lieu=c.lieu.strip(), lien=c.lien.strip(), note=c.note.strip(), heure=c.heure or None)
    bad = check(conn, c)
    if bad:
        return None, bad
    old = get(conn, c.id) if c.id else None
    if old is None:
        return _write(conn, replace(c, changes="[]")), []
    key = lambda x: (x.jour, x.km, x.dplus, x.niveau, x.nom, x.objectif_min)  # noqa: E731
    s = session(conn, old)
    if s is None or s.status != "prevue" or old.jour < today or key(old) == key(c):
        return _write(conn, replace(c, changes=old.changes)), []
    if adaptee(conn, old) or old.jour != c.jour:
        _unplan(conn, old, today)
        cid = _write(conn, replace(c, changes="[]"))
        msgs = put_in_plan(conn, cid, today, force=True)
        return cid, [f"Course enregistrée, mais pas remise dans le plan : {m}" for m in msgs]
    cid = _write(conn, replace(c, changes=old.changes))
    new = replace(_race(conn, c, today), id=s.id)
    if new != s:
        pe.apply_many(conn, plan_edit.AUTHOR, f"Course « {c.nom} » modifiée", [(s, new)], force=True, today=today)
    return cid, []


def _unplan(conn, c: Course, today: date) -> int:
    left = _revert(conn, c, today)
    s = session(conn, c)
    if s and s.status == "prevue" and s.day >= today:      # course venue du plan d'origine : une sortie longue la remplace
        pe.apply_many(conn, plan_edit.AUTHOR, f"« {c.nom} » retirée du plan", [(s, _long_run(s))], force=True, today=today)
    return left


def _long_run(s: PlannedSession) -> PlannedSession:
    t, d, i = pe._desc("sortie_longue", s.phase, 90)
    return replace(s, kind="sortie_longue", title=t, description=d, intensity=i, duration_min=90, dplus_m=0, source="plan")


def delete(conn, cid: int, today: date) -> int:
    """Supprime la course et remet les séances d'origine. Renvoie le nombre de séances retouchées depuis, laissées telles quelles."""
    c = get(conn, cid)
    if c is None:
        return 0
    left = _unplan(conn, c, today) if c.jour >= today else 0
    conn.execute("DELETE FROM courses WHERE id=?", (cid,))
    conn.commit()
    return left


def regenerate(conn, from_day: date, reason: str, author: str) -> int:
    """Reconstruit le plan, puis remet les courses qui y étaient (avec les jours allégés autour)."""
    was = [(c, adaptee(conn, c)) for c in liste(conn) if c.jour >= from_day and session(conn, c)]
    old_days = {x.id: [date.fromisoformat(d["day"]) for d in (x.before, x.after) if d] for x in _changes(conn) if x.session_id}
    n = pe.regenerate_from(conn, from_day, reason, author)
    for s in storage.get_planned(conn, from_day, RACE_DATE - timedelta(days=1)):
        if s.kind == "course" and s.source == "plan" and s.status == "prevue":       # le cross du modèle de plan
            c = next((c for c, _ in was if c.jour == s.day), None)
            storage.update_planned(conn, replace(s, source=f"course:{c.id}") if c else _long_run(s))
    for c, full in was:
        keep = [i for i in json.loads(c.changes or "[]") if all(d < from_day for d in old_days.get(i, [from_day]))]
        ids: list[int] = []
        if full:
            pe.apply_many(conn, author, f"Course « {c.nom} » remise dans le plan", plan_changes(conn, c, from_day), force=True,
                          today=from_day, log_ids=ids)
        _write(conn, replace(c, changes=json.dumps(keep + ids)))
    return n


# ---------- résultat ----------

def measured(conn, c: Course) -> float | None:
    """Temps mesuré par la montre le jour de la course (activité de longueur proche)."""
    near = [a for a in storage.get_activities(conn, c.jour, c.jour)
            if storage.sport_of(a.type_key) == "course" and abs((a.distance_m or 0) / 1000 / c.km - 1) <= 0.15]
    return min(near, key=lambda a: abs(a.distance_m / 1000 - c.km)).duration_s / 60 if near else None


def result(conn, c: Course) -> float | None:
    return c.resultat_min or measured(conn, c)


def prochaine(conn, today: date) -> Course | None:
    return next((c for c in liste(conn) if c.jour >= today), None)
