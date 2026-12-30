"""Le plan part de ce que l'athlète court vraiment.

La règle des +10 % comparait la semaine à venir aux semaines *prévues* : après trois semaines à moitié faites, le plan continuait de monter
comme si tout avait été couru. Ici, elle part des heures réellement courues. Après chaque synchro, la semaine en cours et la suivante sont
ramenées à ce que le corps connaît ; au-delà, rien ne bouge : les semaines suivantes seront recalées à leur tour, vers le haut comme vers le bas.

On ne touche jamais aux séances du club, aux courses, ni à ce que l'athlète ou le coach a choisi. Rien n'est réduit si la montre n'a pas été
synchronisée : une semaine sans données n'est pas une semaine sans courir.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from datarun import plan_engine as pe, storage
from datarun.config import DPLUS_GROWTH, HOURS_GROWTH, N_WEEKS
from datarun.models import RUNNING_KINDS, DoneSession, PlannedSession

REASON = "Volume réel"
SEMAINES = 3                  # comme la règle des +10 %
SUIVI = 0.8                   # au-dessus de 80 % du volume prévu, le plan est suivi : on n'y touche pas
PLANCHER_H = 2.5              # jamais moins : trois ou quatre petites sorties
MINI = {"sortie_longue": 60, "cotes": 45, "seuil_montee": 45, "sortie_dplus": 45}      # en dessous, la séance ne veut plus rien dire
EN_PLUS = ("tapis_incline", "sortie_dplus", "footing")                                 # ce qu'on retire en premier, une sortie à la fois
EN_PARTIE_TEMPS, EN_PARTIE_DPLUS, DPLUS_QUI_COMPTE = 0.8, 0.5, 200


def _bornes(w: int) -> tuple[date, date]:
    return pe.week_start(w), pe.week_start(w) + timedelta(days=6)


def _couru(conn, w: int) -> tuple[float, float]:
    """(heures, m D+) vraiment courus pendant cette semaine."""
    runs = [s for s in storage.get_done_sessions(conn, *_bornes(w)) if s.sport == "course"]
    return sum(s.duration_min for s in runs) / 60, sum(s.dplus_m for s in runs)


def reference(conn, today: date) -> tuple[float, float] | None:
    """(heures, m D+) de la plus grosse des trois dernières semaines, si le plan n'est pas suivi. None : rien à recaler."""
    w, last = pe.week_of(today), storage.get_setting(conn, "last_sync")
    if not 2 <= w <= N_WEEKS or not last or datetime.fromisoformat(last).date() < pe.week_start(w):
        return None                                       # la dernière semaine complète n'est pas encore connue
    semaines = range(max(1, w - SEMAINES), w)
    prevu = sum(s.duration_min for k in semaines for s in storage.get_planned(conn, *_bornes(k))
                if s.kind in RUNNING_KINDS and s.status != "remplacee") / 60
    couru = [_couru(conn, k) for k in range(w - SEMAINES, w)]
    if not prevu or sum(h for h, _ in couru[-len(semaines):]) >= SUIVI * prevu:
        return None
    return max(h for h, _ in couru), max(d for _, d in couru)


def _plafond(w: int, heures: float) -> float:
    monte = pe.WEEK_TYPES[w - 1] in pe.CONTROLLED_TYPES
    return max(PLANCHER_H, heures * (HOURS_GROWTH if monte else 1))


def _choisies(conn) -> set[int]:
    """Séances dont le dernier changement vient de l'athlète ou de son coach."""
    dernier = {c.session_id: c.author for c in storage.get_changes(conn, datetime(2000, 1, 1)) if c.session_id}
    return {i for i, qui in dernier.items() if qui in ("utilisateur", "coach")}


def _repartir(seances: list[PlannedSession], minutes: float) -> dict[int, int]:
    """Nouvelle durée de chaque séance, en gardant leurs proportions et un minimum pour chacune."""
    mini = {s.id: min(MINI.get(s.kind, 30), s.duration_min) for s in seances}
    bas, haut = 0.0, 1.0
    for _ in range(30):
        k = (bas + haut) / 2
        if sum(max(mini[s.id], s.duration_min * k) for s in seances) > minutes:
            haut = k
        else:
            bas = k
    return {s.id: max(mini[s.id], int(s.duration_min * bas // 5 * 5)) for s in seances}


def _recaler(conn, w: int, today: date, plafond: float, dplus: float, raison: str) -> bool:
    from datarun import adapt
    debut, fin = _bornes(w)
    semaine = [s for s in storage.get_planned(conn, debut, fin) if s.kind in RUNNING_KINDS and s.status == "prevue" and s.day >= today]
    libres = [s for s in semaine if s.source == "plan" and s.kind != "course" and s.id not in _choisies(conn)]
    fixes = sum(s.duration_min for s in semaine if s not in libres) + (_couru(conn, w)[0] * 60 if debut <= today else 0)
    reste = max(plafond * 60 - fixes, 0)
    if not libres or sum(s.duration_min for s in libres) <= reste + 5:
        return False
    for genre in EN_PLUS:                                 # d'abord moins de sorties, ensuite des sorties plus courtes
        for s in sorted((s for s in libres if s.kind == genre), key=lambda s: s.day, reverse=True):
            if sum(_repartir(libres, reste).values()) <= reste + 5 or len(libres) < 2 or genre == "footing" and sum(x.kind == "footing" for x in libres) < 2:
                break
            pe.set_status(conn, s, "remplacee", raison)
            libres.remove(s)
    durees = _repartir(libres, reste)
    monte = sum(s.dplus_m * durees[s.id] / s.duration_min for s in libres)
    pente = min(1.0, dplus / monte) if monte else 1.0
    change = False
    for s in libres:
        m = durees[s.id]
        if m >= s.duration_min:
            continue
        titre = f"Sortie longue {m // 60} h {m % 60:02d}" if s.title.startswith("Sortie longue ") else s.title
        texte = s.description.replace(f"{s.duration_min}'", f"{m}'")
        adapt._rewrite(conn, s, raison, duration_min=m, dplus_m=int(round(s.dplus_m * m / s.duration_min * pente / 10) * 10), title=titre, description=texte)
        change = True
    return change


def _h(heures: float) -> str:
    m = round(heures * 60)
    return f"{m // 60} h {m % 60:02d}"


def suivre(conn, today: date) -> list[str]:
    """Recale la semaine en cours et la suivante sur le volume réel. Sans effet la deuxième fois."""
    ref = reference(conn, today)
    if ref is None:
        return []
    heures, dplus, w = ref[0], max(ref[1], 100.0), pe.week_of(today)
    raison = f"{REASON} : {_h(heures)} au mieux ces 3 dernières semaines, règle des +10 %"
    touchees = []
    for k in (w, w + 1):
        if k >= N_WEEKS:                                  # la semaine de la course garde son plan
            break
        plafond, dplus = _plafond(k, heures), dplus * DPLUS_GROWTH
        if _recaler(conn, k, today, plafond, dplus, raison):
            storage.set_setting(conn, f"volume_S{k}", f"{heures:.2f}")
            touchees.append(k)
        heures = max(heures, plafond)
    if not touchees:
        return []
    quoi = "la semaine en cours et la suivante" if len(touchees) == 2 else "cette semaine" if touchees[0] == w else "la semaine prochaine"
    return [f"Tu as couru {_h(ref[0])} au mieux ces 3 dernières semaines : {quoi} {'sont allégées' if len(touchees) == 2 else 'est allégée'} pour repartir de là. Le plan remontera avec toi."]


def cible(conn, w: int) -> pe.WeekTarget:
    """L'objectif de la semaine : celui du plan, ou ce qui est vraiment prévu quand elle a été recalée."""
    t = pe.weekly_targets(float(storage.get_setting(conn, "start_hours", "4.5")), float(storage.get_setting(conn, "start_dplus", "400")))[w - 1]
    if storage.get_setting(conn, f"volume_S{w}") is None:
        return t
    s = [x for x in storage.get_planned(conn, *_bornes(w)) if x.kind in RUNNING_KINDS and x.status != "remplacee"]
    return pe.WeekTarget(w, min(t.hours, sum(x.duration_min for x in s) / 60), min(t.dplus, sum(x.dplus_m for x in s)))


def en_partie(s: PlannedSession, faite: DoneSession | None) -> str:
    """« 65 min sur 90, 113 m sur 620 » quand la séance a été nettement écourtée, sinon vide. Le contenu du club n'est pas connu : jamais jugé."""
    if faite is None or s.kind not in RUNNING_KINDS or s.kind in ("club", "course") or not s.duration_min:
        return ""
    court = faite.duration_min < EN_PARTIE_TEMPS * s.duration_min
    plat = s.dplus_m >= DPLUS_QUI_COMPTE and faite.dplus_m < EN_PARTIE_DPLUS * s.dplus_m
    return ", ".join([f"{faite.duration_min:.0f} min sur {s.duration_min}"] * court + [f"{faite.dplus_m:.0f} m de montée sur {s.dplus_m}"] * plat)
