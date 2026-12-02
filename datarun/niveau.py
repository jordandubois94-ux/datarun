"""Niveau actuel et progression : VO2max, vitesse, seuil, endurance, volume, montée, rendement, cardio de repos.

Chaque mesure est recalculée à n'importe quelle date avec les seules données connues ce jour-là : on peut donc comparer
aujourd'hui, il y a 3 mois et il y a 1 an. Les repères « pour 80 km » viennent du plan, pas d'une norme officielle.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean, median

from datarun.config import COTE_COURTE, COTE_LONGUE
from datarun import descente, forecast, forme, technique as tq

WINDOW = 120                         # jours pris en compte pour le niveau


@dataclass
class Etat:
    jour: date
    vdot: float | None = None
    source: str = ""
    vma: float | None = None         # km/h
    seuil: float | None = None       # km/h
    vo2: float | None = None         # montre
    longue: float | None = None      # plus gros effort en 90 jours (km + D+/100)
    longue_min: float | None = None  # plus longue sortie en 90 jours, en minutes
    heures: float | None = None      # par semaine, sur 6 semaines
    dplus: float | None = None       # par semaine, sur 6 semaines
    descente: float | None = None    # descendus par semaine, sur 6 semaines
    regularite: float | None = None  # part des 8 dernières semaines avec 3 sorties ou plus
    rendement: float | None = None   # mètres par battement, sorties plates, 60 jours
    repos: float | None = None


MESURES = {                          # clé : (nom, unité, décimales, plus haut = mieux ?, explication)
    "vo2": ("VO2max de la montre", "ml/kg/min", 1, True, "Combien d'oxygène ton corps utilise à fond. Estimation de Garmin, souvent un peu haute."),
    "vdot": ("Niveau calculé", "VDOT", 1, True, "Ton niveau de course d'après ton meilleur temps des 4 derniers mois, toutes distances confondues."),
    "vma": ("Vitesse à VO2max", "km/h", 1, True, "L'allure que tu tiens à fond pendant une dizaine de minutes. Proche de ta VMA."),
    "seuil": ("Vitesse au seuil", "km/h", 1, True, "L'allure que tu tiens environ une heure. C'est elle qui tire toutes tes courses longues."),
    "longue": ("Plus gros effort", "km-effort", 0, True, "Ta plus grosse sortie des 3 derniers mois : distance, plus 1 km par 100 m de montée. Le Grand Ballon en vaut 115."),
    "heures": ("Volume", "h par semaine", 1, True, "Temps de course moyen sur 6 semaines."),
    "dplus": ("Montée", "m par semaine", 0, True, "Dénivelé moyen sur 6 semaines."),
    "descente": ("Descente", "m par semaine", 0, True, "Mètres descendus en moyenne sur 6 semaines, tapis exclu."),
    "rendement": ("Rendement", "m par battement", 2, True, "Distance parcourue à chaque battement, sorties plates. Il monte quand ton endurance progresse."),
    "repos": ("Cardio de repos", "bpm", 0, False, "Il baisse quand le cœur devient plus efficace."),
}


def _avg(v: list[float]) -> float | None:
    return mean(v) if v else None


def etat(runs: list[tq.Sortie], nuits: list[forme.Night], jour: date) -> Etat:
    def last(days: int) -> list[tq.Sortie]:
        return [s for s in runs if 0 <= (jour - s.day).days < days]

    e = Etat(jour)
    best = None
    for s in last(WINDOW):
        perfs = [(d, getattr(s.tech, f), n) for n, d, f in tq.SPLITS if getattr(s.tech, f)]
        if s.km >= 3:
            perfs.append((s.act.distance_m, s.act.duration_s, f"{s.km:.1f} km".replace(".", ",")))
        for d, sec, n in perfs:
            v = tq.vdot(d, sec)
            if 20 <= v <= 85 and (best is None or v > best[0]):
                best = (v, f"{n} en {tq.mmss(sec)}, le {s.day:%d/%m/%y}")
    if best:
        e.vdot, e.source = best
        e.vma, e.seuil = 60 / tq.allure(e.vdot, 1.0), 60 / tq.allure(e.vdot, 0.88)
    vo2 = [s.tech.vo2max for s in last(60) if s.tech.vo2max]
    e.vo2 = vo2[-1] if vo2 else None
    if any((jour - s.day).days >= 42 for s in runs):          # assez d'historique pour une moyenne honnête
        six = last(42)
        e.heures, e.dplus = sum(s.act.duration_s for s in six) / 3600 / 6, sum(s.act.dplus_m or 0 for s in six) / 6
        e.descente = sum(descente.descendu(s) for s in six) / 6
        weeks = [len({s.day for s in runs if 7 * k <= (jour - s.day).days < 7 * (k + 1)}) for k in range(8)]
        e.regularite = sum(n >= 3 for n in weeks) / 8
        three = last(90)
        e.longue = max((forecast.effort_km(s.km, s.act.dplus_m or 0) for s in three), default=0.0)
        e.longue_min = max((s.act.duration_s / 60 for s in three), default=0.0)
    e.rendement = _avg([s.m_par_battement for s in last(60) if s.plat and s.act.duration_s >= 1200 and s.m_par_battement])
    rhr = [n.rhr for n in nuits if 0 <= (jour - n.day).days < 28 and n.rhr]
    e.repos = median(rhr) if len(rhr) >= 5 else None
    return e


@dataclass
class Axe:
    nom: str
    score: int                       # sur 100
    avant: int | None                # il y a 3 mois
    valeur: str
    repere: str
    conseil: str


def _score(v: float | None, lo: float, hi: float) -> int | None:
    return None if v is None else round(max(0.0, min(1.0, (v - lo) / (hi - lo))) * 100)


def _fr(v: float, d: int = 1) -> str:
    return f"{v:,.{d}f}".replace(",", " ").replace(".", ",")


def axes(now: Etat, old: Etat) -> list[Axe]:
    """Profil pour finir un 80 km en montagne. 100 = ce que vise le plan juste avant l'affûtage (vitesse : très bon niveau club)."""
    rows = [
        ("Vitesse", "vdot", 35, 60, lambda v: f"niveau {_fr(v)}", "100 = niveau 60, très bon coureur de club", "Garde une séance rapide par semaine, pas plus."),
        ("Endurance longue", "longue", 0, 75, lambda v: f"{_fr(v, 0)} km-effort", "100 = une sortie de 75 km-effort", "Allonge la sortie longue petit à petit, comme prévu au plan."),
        ("Volume", "heures", 0, 8, lambda v: f"{_fr(v)} h par semaine", "100 = 8 h par semaine sur 6 semaines", "Ajoute des footings faciles, jamais plus de 10 % par semaine."),
        ("Montée", "dplus", 0, 2500, lambda v: f"{_fr(v, 0)} m par semaine", "100 = 2 500 m par semaine sur 6 semaines", f"Mets de la pente chaque semaine : {COTE_COURTE}, {COTE_LONGUE} ou tapis incliné."),
        ("Régularité", "regularite", 0, 1, lambda v: f"{v * 8:.0f} semaines sur 8 à 3 sorties ou plus", "100 = 8 semaines sur 8", "Trois petites sorties valent mieux qu'une énorme."),
    ]
    out = []
    for nom, k, lo, hi, txt, rep, tip in rows:
        v = getattr(now, k)
        if v is not None:
            out.append(Axe(nom, _score(v, lo, hi), _score(getattr(old, k), lo, hi), txt(v), rep, tip))
    return out


@dataclass
class Niveau:
    now: Etat
    m3: Etat
    an: Etat
    mois: list[Etat]
    axes: list[Axe]
    titre: str
    phrases: list[str]


def palier(vdot: float) -> str:
    return next(n for lim, n in ((35, "débutant"), (42, "coureur régulier"), (48, "coureur confirmé"), (55, "bon niveau club"), (62, "très bon niveau club"),
                                 (99, "niveau régional ou plus")) if vdot < lim)


def analyse(conn, today: date) -> Niveau:
    runs = tq.sorties(conn, today, 900)
    nuits = forme.nights(conn, today - timedelta(days=430), today)
    at = lambda d: etat(runs, nuits, d)  # noqa: E731
    now, m3, an = at(today), at(today - timedelta(days=91)), at(today - timedelta(days=365))
    mois = [at(today - timedelta(days=round(30.4 * k))) for k in range(12, -1, -1)]
    ax = axes(now, m3)
    phrases = []
    if now.vdot:
        titre = palier(now.vdot).capitalize()
        ref, lab = (an, "un an") if an.vdot else (m3, "3 mois")
        if ref.vdot:
            a, b = tq.temps(ref.vdot, 10000), tq.temps(now.vdot, 10000)
            d = now.vdot - ref.vdot
            if d >= 0.7:
                phrases.append(f"En {lab}, tu es passé de {_fr(ref.vdot)} à {_fr(now.vdot)}. Sur 10 km, ça représente {tq.mmss(a)} avant et {tq.mmss(b)} "
                               "aujourd'hui, à effort égal.")
            elif d <= -0.7:
                phrases.append(f"En {lab}, ton niveau calculé est passé de {_fr(ref.vdot)} à {_fr(now.vdot)}. Il dépend de ton meilleur temps des 4 derniers "
                               "mois : sans course ni test récent, il baisse tout seul.")
            else:
                phrases.append(f"Ton niveau calculé est stable depuis {lab}.")
    else:
        titre = "Pas encore assez de sorties pour te situer"
    if len(ax) >= 3:
        hi, lo = max(ax, key=lambda x: x.score), min(ax, key=lambda x: x.score)
        if hi.score - lo.score >= 10:
            phrases.append(f"Ton point fort : {hi.nom.lower()} ({hi.valeur}). Ce qui te limite pour 80 km : {lo.nom.lower()} ({lo.valeur}). {lo.conseil}")
        up = [x for x in ax if x.avant is not None and x.score - x.avant >= 8]
        down = [x for x in ax if x.avant is not None and x.avant - x.score >= 8]
        if up:
            phrases.append("En hausse depuis 3 mois : " + ", ".join(x.nom.lower() for x in up) + ".")
        if down:
            phrases.append("En baisse depuis 3 mois : " + ", ".join(x.nom.lower() for x in down) + ". C'est le travail des prochaines semaines du plan.")
    if now.rendement and an.rendement and abs(now.rendement / an.rendement - 1) >= 0.03:
        p = (now.rendement / an.rendement - 1) * 100
        phrases.append(f"À chaque battement, tu avances de {abs(p):.0f} % {'de plus' if p > 0 else 'de moins'} qu'il y a un an.")
    return Niveau(now, m3, an, mois, ax, titre, phrases)
