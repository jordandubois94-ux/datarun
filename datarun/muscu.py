"""Muscu : séances créées par l'athlète, saisie série par série, progression, et placement dans le plan.

- Programme : un modèle de séance (exercices, séries, répétitions, charge). Les 5 de départ sont modifiables.
- Brouillon : la séance en cours, enregistrée à chaque case cochée (le téléphone peut se verrouiller entre deux séries).
- Séance faite : une activité « strength_training » ordinaire (elle compte dans la charge et valide le plan), plus le
  détail des séries dans `muscu_logs`.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta

from datarun import journal, plan_edit, plan_engine as pe, storage
from datarun.config import N_WEEKS, RACE_DATE
from datarun.models import HARD, PlannedSession

UNITES = {"reps": "répétitions", "s": "secondes", "m": "mètres"}
DRAFT, SEEDED = "muscu_draft", "muscu_seed"
TAPER_DAYS = 10                      # plus de muscu lourde des jambes si près de la course


@dataclass
class Exo:
    nom: str
    series: int = 3
    reps: int = 10
    unite: str = "reps"
    kg: float | None = None
    par_cote: bool = False
    note: str = ""

    def texte(self) -> str:
        n = f"{self.series} × {self.reps}" + ("" if self.unite == "reps" else f" {self.unite}")
        return n + (" par côté" if self.par_cote else "") + (f", {kg_fr(self.kg)}" if self.kg else "")


@dataclass
class Programme:
    id: int | None
    nom: str
    minutes: int
    pourquoi: str
    exos: list[Exo]
    jambes: bool = False             # fatigue les jambes : à éviter la veille d'une séance dure


@dataclass
class Serie:
    reps: int
    kg: float | None = None
    fait: bool = False


@dataclass
class ExoFait:
    nom: str
    unite: str
    par_cote: bool
    series: list[Serie]
    cible: str = ""
    dernier: str = ""
    conseil: str = ""
    note: str = ""


@dataclass
class Brouillon:
    programme_id: int | None
    nom: str
    minutes: int
    debut: datetime
    exos: list[ExoFait]


@dataclass
class SeanceFaite:
    group_id: int
    day: date
    nom: str
    exos: list[ExoFait]
    rpe: int | None = None

    @property
    def volume(self) -> float:
        return sum(s.reps * (s.kg or 0) * (2 if e.par_cote else 1) for e in self.exos if e.unite == "reps" for s in e.series)


def kg_fr(v: float | None) -> str:
    return f"{v:g} kg".replace(".", ",") if v else "sans charge"


def _e(nom, series, reps, unite="reps", cote=False, note=""):
    return Exo(nom, series, reps, unite, None, cote, note)


DEPART = [
    Programme(None, "Quadriceps pour les descentes", 30,
              "Les 3 500 m de descente sont ce qui casse les jambes sur un 80 km. Freiner en allongeant le muscle y prépare.",
              [_e("Squat", 3, 10, note="4 secondes pour descendre"), _e("Fente arrière", 3, 8, cote=True, note="descente contrôlée"),
               _e("Descente de marche", 3, 10, cote=True, note="3 secondes, genou dans l'axe"), _e("Chaise contre un mur", 3, 45, "s"),
               _e("Saut sur place", 3, 10, note="réception souple")], True),
    Programme(None, "Mollets et tendons d'Achille", 20,
              "Montées, tapis incliné et côtes chargent mollets et tendons. En prévention, pas sur un tendon déjà douloureux.",
              [_e("Montée sur pointes, jambes tendues", 3, 15, note="descente en 3 secondes"),
               _e("Montée sur pointes, genoux fléchis", 3, 15), _e("Descente sur pointe au bord d'une marche", 3, 10, cote=True, note="très lente"),
               _e("Corde à sauter", 3, 30, "s")], True),
    Programme(None, "Gainage et bassin", 20, "Un tronc solide garde la foulée propre quand la fatigue arrive, surtout avec un sac.",
              [_e("Planche", 3, 45, "s"), _e("Planche latérale", 3, 30, "s", True), _e("Pont fessier sur une jambe", 3, 12, cote=True),
               _e("Dead bug", 3, 10, cote=True), _e("Abduction de hanche allongé", 3, 15, cote=True)]),
    Programme(None, "Chevilles et équilibre", 15, "Terrain technique et fatigue : des chevilles réactives limitent les entorses.",
              [_e("Équilibre sur une jambe", 3, 30, "s", True, "yeux fermés si c'est facile"), _e("Équilibre sur coussin", 3, 30, "s", True),
               _e("Saut latéral sur une jambe", 3, 10, cote=True), _e("Marche sur talons puis sur pointes", 2, 20, "m")]),
    Programme(None, "Mobilité après sortie longue", 15, "Récupérer de l'amplitude dans les hanches et les chevilles, sans forcer.",
              [_e("Étirement fléchisseur de hanche", 2, 45, "s", True), _e("Pigeon au sol", 2, 45, "s", True),
               _e("Mobilité de cheville au mur", 2, 10, cote=True), _e("Rotation thoracique à quatre pattes", 2, 8, cote=True)]),
]

# proposés à la saisie (l'athlète peut écrire autre chose)
EXERCICES = sorted({e.nom for p in DEPART for e in p.exos} | {
    "Squat avant", "Squat bulgare", "Squat gobelet", "Fente marchée", "Fente latérale", "Presse à cuisses", "Leg extension",
    "Leg curl", "Nordic hamstring", "Soulevé de terre", "Soulevé de terre roumain", "Soulevé de terre sur une jambe", "Hip thrust",
    "Montée sur banc", "Mollets à la machine", "Développé couché", "Développé incliné", "Développé militaire", "Pompes", "Dips",
    "Tractions", "Tirage vertical", "Rowing barre", "Rowing haltère", "Élévations latérales", "Curl biceps", "Extension triceps",
    "Face pull", "Crunch", "Relevé de jambes", "Russian twist", "Superman", "Bird dog", "Kettlebell swing", "Box jump", "Burpees",
    "Adducteurs à la machine", "Copenhagen plank", "Farmer walk"})


# ---------- programmes ----------

def _prog_row(r) -> Programme:
    return Programme(r["id"], r["nom"], r["minutes"], r["pourquoi"] or "", [Exo(**e) for e in json.loads(r["exos"])], bool(r["jambes"]))


def _insert(conn, p: Programme) -> int:
    return conn.execute("INSERT INTO muscu_programmes (nom, minutes, pourquoi, exos, jambes) VALUES (?,?,?,?,?)",
                        (p.nom, p.minutes, p.pourquoi, json.dumps([asdict(e) for e in p.exos], ensure_ascii=False), int(p.jambes))).lastrowid


def programmes(conn) -> list[Programme]:
    """Les séances de l'athlète d'abord. Les modèles de départ ne sont ajoutés qu'une fois : supprimés, ils le restent."""
    if storage.set_setting_once(conn, SEEDED, "1"):
        for p in DEPART:
            _insert(conn, p)
        conn.commit()
    rows = [_prog_row(r) for r in conn.execute("SELECT * FROM muscu_programmes ORDER BY id").fetchall()]
    base = {p.nom for p in DEPART}
    return sorted(rows, key=lambda p: p.nom in base)


def programme(conn, pid: int | None) -> Programme | None:
    return next((p for p in programmes(conn) if p.id == pid), None)


def _check(conn, p: Programme) -> list[str]:
    if not p.nom.strip() or len(p.nom) > 60:
        return ["Donne un nom à la séance (60 caractères maximum)."]
    if any(x.id != p.id and x.nom.lower() == p.nom.strip().lower() for x in programmes(conn)):
        return ["Une séance de ce nom existe déjà."]
    if not 5 <= p.minutes <= 240:
        return ["La durée doit être entre 5 min et 4 h."]
    if not 1 <= len(p.exos) <= 25:
        return ["Ajoute au moins un exercice (25 maximum)."]
    for i, e in enumerate(p.exos, 1):
        who = e.nom.strip() or f"exercice {i}"
        if not e.nom.strip() or len(e.nom) > 80:
            return [f"Donne un nom à l'exercice {i}."]
        if e.unite not in UNITES:
            return [f"{who} : unité inconnue."]
        if not 1 <= e.series <= 12 or not 1 <= e.reps <= 1000:
            return [f"{who} : vérifie les séries (1 à 12) et les répétitions."]
        if e.kg is not None and not 0 <= e.kg <= 500:
            return [f"{who} : la charge doit être entre 0 et 500 kg."]
    return []


def save_programme(conn, p: Programme) -> list[str]:
    bad = _check(conn, p)
    if bad:
        return bad
    p = replace(p, nom=p.nom.strip(), pourquoi=p.pourquoi.strip(), exos=[replace(e, nom=e.nom.strip(), note=e.note.strip(), kg=e.kg or None) for e in p.exos])
    if p.id is None:
        _insert(conn, p)
    else:
        conn.execute("UPDATE muscu_programmes SET nom=?, minutes=?, pourquoi=?, exos=?, jambes=? WHERE id=?",
                     (p.nom, p.minutes, p.pourquoi, json.dumps([asdict(e) for e in p.exos], ensure_ascii=False), int(p.jambes), p.id))
    conn.commit()
    return []


def duplicate(conn, pid: int) -> Programme:
    p = programme(conn, pid)
    names, n, i = {x.nom.lower() for x in programmes(conn)}, f"{p.nom[:48]} (copie)", 2
    while n.lower() in names:
        n, i = f"{p.nom[:46]} (copie {i})", i + 1
    new = _insert(conn, replace(p, id=None, nom=n))
    conn.commit()
    return programme(conn, new)


def delete_programme(conn, pid: int) -> None:
    """Supprime le modèle. Les séances déjà faites et celles déjà placées dans le plan restent."""
    conn.execute("DELETE FROM muscu_programmes WHERE id=?", (pid,))
    conn.commit()


# ---------- séances faites ----------

def _exos(raw: str) -> list[ExoFait]:
    return [ExoFait(**{**e, "series": [Serie(**s) for s in e["series"]]}) for e in json.loads(raw)]


def seances_faites(conn) -> list[SeanceFaite]:
    """Séances détaillées, la plus récente d'abord."""
    meta = journal.all_meta(conn)
    return [SeanceFaite(r["group_id"], date.fromisoformat(r["day"]), r["nom"], _exos(r["exos"]),
                        meta[r["group_id"]].rpe if r["group_id"] in meta else None)
            for r in conn.execute("SELECT * FROM muscu_logs ORDER BY day DESC, rowid DESC").fetchall()]


@dataclass
class Point:
    day: date
    kg: float | None                 # charge la plus lourde
    reps: int                        # meilleure série
    volume: float


def progression(conn, exo: str) -> list[Point]:
    out = []
    for s in reversed(seances_faites(conn)):
        for e in s.exos:
            if e.nom.lower() == exo.lower() and e.series:
                out.append(Point(s.day, max((x.kg or 0 for x in e.series)) or None, max(x.reps for x in e.series),
                                 SeanceFaite(0, s.day, "", [e]).volume))
    return out


def exercices_faits(conn) -> list[str]:
    seen: dict[str, str] = {}
    for s in seances_faites(conn):
        for e in s.exos:
            seen.setdefault(e.nom.lower(), e.nom)
    return sorted(seen.values())


# ---------- séance en cours ----------

def _prepare(e: Exo, history: list[SeanceFaite]) -> ExoFait:
    prev, rpe = None, None
    for s in history:
        prev = next((x for x in s.exos if x.nom.lower() == e.nom.lower()), None)
        if prev:
            rpe = s.rpe
            break
    last = prev.series if prev else []
    series = [Serie(e.reps, (last[min(i, len(last) - 1)].kg if last else e.kg)) for i in range(e.series)]
    txt = tip = ""
    if last:
        unit = "" if e.unite == "reps" else f" {e.unite}"
        txt = " / ".join(f"{x.reps}{unit}" + (f" à {kg_fr(x.kg)}" if x.kg else "") for x in last)
        top = max((x.kg or 0) for x in last)
        all_done = len(last) >= e.series and all(x.reps >= e.reps for x in last)
        if top and e.unite == "reps" and all_done and rpe is not None and rpe <= 7:
            tip = f"C'était réussi sans forcer : tu peux tenter {kg_fr(top + 2.5)}."
    return ExoFait(e.nom, e.unite, e.par_cote, series, e.texte(), txt, tip, e.note)


def start(conn, pid: int, now: datetime) -> Brouillon:
    p = programme(conn, pid)
    if p is None:
        raise ValueError("Cette séance n'existe plus.")
    hist = seances_faites(conn)
    d = Brouillon(p.id, p.nom, p.minutes, now.replace(microsecond=0), [_prepare(e, hist) for e in p.exos])
    save_draft(conn, d)
    return d


def save_draft(conn, d: Brouillon) -> None:
    storage.set_setting(conn, DRAFT, json.dumps({**asdict(d), "debut": d.debut.isoformat()}, ensure_ascii=False))


def draft(conn) -> Brouillon | None:
    raw = storage.get_setting(conn, DRAFT)
    if not raw:
        return None
    r = json.loads(raw)
    return Brouillon(r["programme_id"], r["nom"], r["minutes"], datetime.fromisoformat(r["debut"]), _exos(json.dumps(r["exos"])))


def drop_draft(conn) -> None:
    storage.set_setting(conn, DRAFT, "")


def finish(conn, d: Brouillon, minutes: float, rpe: int = 5, comment: str = "") -> int:
    """Enregistre les séries cochées. Si la montre a déjà enregistré une muscu ce jour-là, on s'y rattache."""
    exos = [replace(e, series=[s for s in e.series if s.fait], conseil="", dernier="") for e in d.exos]
    exos = [e for e in exos if e.series]
    if not exos:
        raise ValueError("Coche au moins une série.")
    if not 1 <= minutes <= 300:
        raise ValueError("La durée doit être entre 1 min et 5 h.")
    gid = _watch_session(conn, d.debut.date())
    if gid is None:
        gid = journal.add_manual_session(conn, d.debut, "strength_training", minutes, rpe=rpe, name=f"Muscu : {d.nom}", comment=comment)
    else:
        journal.save_meta(conn, gid, rpe=rpe, comment=comment)
    conn.execute("INSERT OR REPLACE INTO muscu_logs (group_id, day, nom, exos) VALUES (?,?,?,?)",
                 (gid, d.debut.date().isoformat(), d.nom, json.dumps([asdict(e) for e in exos], ensure_ascii=False)))
    conn.commit()
    drop_draft(conn)
    return gid


def _watch_session(conn, day: date) -> int | None:
    """Séance de muscu enregistrée par la montre ce jour-là, encore sans détail."""
    r = conn.execute("SELECT MIN(group_id) g FROM activities WHERE day=? AND type_key='strength_training' AND id>0 "
                     "AND group_id NOT IN (SELECT group_id FROM muscu_logs)", (day.isoformat(),)).fetchone()
    return r["g"]


def merge_watch(conn) -> int:
    """Après une synchro : une séance saisie dans l'appli et enregistrée aussi par la montre ne compte qu'une fois."""
    n = 0
    for r in conn.execute("SELECT group_id, day FROM muscu_logs WHERE group_id < 0").fetchall():
        old, gid = r["group_id"], _watch_session(conn, date.fromisoformat(r["day"]))
        if gid is None:
            continue
        m = journal.get_meta(conn, old)
        if m:
            journal.save_meta(conn, gid, rpe=m.rpe, feeling=m.feeling, comment=m.comment)
        conn.execute("UPDATE muscu_logs SET group_id=? WHERE group_id=?", (gid, old))
        conn.execute("UPDATE planned_sessions SET done_group_id=? WHERE done_group_id=?", (gid, old))
        conn.execute("DELETE FROM activities WHERE id=?", (old,))
        conn.execute("DELETE FROM session_meta WHERE group_id=?", (old,))
        conn.commit()
        n += 1
    return n


# ---------- placer dans le plan ----------

def titre(p: Programme) -> str:
    return f"Muscu : {p.nom}"


def description(p: Programme) -> str:
    return " · ".join(f"{e.nom} {e.texte()}" for e in p.exos)


def programme_de(conn, s: PlannedSession) -> Programme | None:
    if s.kind != "muscu":
        return None
    if s.source.startswith("muscu:"):
        p = programme(conn, int(s.source.split(":")[1]))
        if p:
            return p
    return next((p for p in programmes(conn) if titre(p) == s.title), None)


def jours(debut: date, weekdays: set[int], semaines: int) -> list[date]:
    """Les jours choisis pendant N semaines, sans la semaine de la course."""
    fin = min(debut + timedelta(days=7 * semaines), pe.week_start(N_WEEKS))
    return [d for d in (debut + timedelta(days=i) for i in range(max((fin - debut).days, 0))) if d.weekday() in weekdays]


def alertes(conn, p: Programme, days: list[date]) -> list[str]:
    """Conseils (non bloquants) sur le placement d'une séance qui fatigue les jambes."""
    if not p.jambes or not days:
        return []
    out = []
    near = [d for d in days if 0 < (RACE_DATE - d).days <= TAPER_DAYS]
    veille = [d for d in days if any(s.intensity in HARD and s.status == "prevue"
                                     for s in storage.get_planned(conn, d + timedelta(days=1), d + timedelta(days=1)))]
    if veille:
        out.append("Muscu des jambes la veille d'une séance dure : " + ", ".join(f"{d:%d/%m}" for d in veille[:4])
                   + ("…" if len(veille) > 4 else "") + ". Le jour même, après la séance dure, ou le lendemain, c'est mieux.")
    if near:
        out.append(f"Muscu des jambes à moins de {TAPER_DAYS} jours de la course : garde plutôt la mobilité et le gainage.")
    return out


def schedule(conn, p: Programme, days: list[date], force: bool = False, today: date | None = None) -> list[str]:
    """Met la séance aux jours donnés : remplit la muscu « vide » déjà prévue ce jour-là, sinon en ajoute une."""
    today = today or date.today()
    if not days:
        return ["Choisis au moins un jour."]
    changes = []
    for d in sorted(set(days)):
        bad = plan_edit.day_ok(d, today)
        if bad:
            return bad
        there = [s for s in storage.get_planned(conn, d, d) if s.kind == "muscu" and s.status == "prevue"]
        if any(s.title == titre(p) for s in there):
            continue
        new = dict(title=titre(p), duration_min=p.minutes, description=description(p), source=f"muscu:{p.id}", intensity="modere")
        empty = next((s for s in there if s.title == "Muscu"), None)
        if empty:
            changes.append((empty, replace(empty, **new)))
        else:
            w = pe.week_of(d)
            changes.append((None, PlannedSession(None, d, w, pe.phase_of_week(w), "muscu", dplus_m=0, **new)))
    return plan_edit.commit(conn, f"{titre(p)}, {len(changes)} fois dans le plan", changes, force, today) if changes else []
