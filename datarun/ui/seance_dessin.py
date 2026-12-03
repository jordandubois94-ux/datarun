"""Dessin d'une séance prévue : un bloc par partie, plus haut et plus chaud quand c'est plus dur.

Le découpage est lu dans le contenu de la séance (comme pour la montre). Les durées inconnues, une récup en descente par
exemple, sont estimées : le dessin montre la forme de la séance, pas un chronométrage."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

from datarun import montre
from datarun.models import RUNNING_KINDS, PlannedSession
from datarun.ui import theme

CONTINU = {"facile": 2, "modere": 3, "dur": 4, "course": 5}
HAUTEUR = {1: 30, 2: 44, 3: 60, 4: 80, 5: 100}                 # % de la hauteur du dessin
NIVEAU_FR = {1: "très facile", 2: "facile", 3: "soutenu", 4: "seuil", 5: "très dur"}


@dataclass
class Bloc:
    minutes: float
    niveau: int                      # 1 à 5, comme les zones
    genre: str


def duree(minutes: float) -> str:
    h, m = divmod(int(round(minutes)), 60)
    return f"{m} min" if not h else f"{h} h {m:02d}" if m else f"{h} h"


def titre_court(titre: str) -> str:
    """Pour les petites cases : sans la durée (écrite à côté) ni la parenthèse « (après telle course) »."""
    return re.sub(r" \((avant|après) .*\)$| \d+ h( \d\d)?$", "", titre)


def _minutes(v: float, u: str, allure: float) -> float:
    return v if u == "min" else v / 60 if u == "s" else v / 1000 * allure


def blocs(s: PlannedSession) -> list[Bloc]:
    if s.kind not in RUNNING_KINDS:
        return []
    r = montre.comprendre(s.description, montre.Seance(s.title, echauff=15, retour=10))
    if not r:
        return [] if s.kind == "club" else [Bloc(s.duration_min, CONTINU.get(s.intensity, 2), "course")]
    effort = _minutes(r.effort, r.effort_u, 4.0)
    if r.recup_u == "tour":
        recup = effort * (1.6 if effort < 2 else 1)            # le temps de redescendre
    else:
        recup = _minutes(r.recup, r.recup_u, 6.0)
    dur = 5 if effort < 3 else 4
    out = [Bloc(r.echauff, 2, "échauffement")] if r.echauff else []
    for k in range(r.series):
        for i in range(r.reps):
            out.append(Bloc(effort, dur, "effort"))
            if i < r.reps - 1:
                out.append(Bloc(recup, 1, "récup"))
        if k < r.series - 1:
            out.append(Bloc(r.entre, 1, "entre les séries"))
    reste = s.duration_min - sum(b.minutes for b in out)
    return out + [Bloc(max(reste, 5), 2, "retour au calme")]


def dessin(s: PlannedSession, cible: str = "") -> str:
    bs = blocs(s)
    if not bs:
        return ""
    barres = "".join(
        f'<i style="flex-grow:{b.minutes:.2f};height:{HAUTEUR[b.niveau]}%;--c:{theme.ZONES[b.niveau - 1]}" '
        f'title="{b.genre.capitalize()} : {montre._q(b.minutes, "min")}, {NIVEAU_FR[b.niveau]}"></i>' for b in bs)
    efforts = sum(b.minutes for b in bs if b.genre == "effort")
    resume = f"{duree(efforts)} d'effort sur {duree(s.duration_min)}" if efforts else f"{duree(s.duration_min)} sans coupure"
    cible = f"<span>{html.escape(cible)}</span>" if cible else ""
    return (f'<div class="drx{"" if len(bs) > 1 else " one"}"><div class="b" role="img" aria-label="Forme de la séance : {resume}">{barres}</div>'
            f'<div class="t"><span>{resume}</span>{cible}</div></div>')
