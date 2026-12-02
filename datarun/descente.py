"""Suivi des descentes : mètres descendus par semaine, objectif tiré du plan, et travail de descente à ajouter aux séances.

Descendre en courant abîme les quadriceps. S'y habituer petit à petit réduit surtout les courbatures ; l'effet sur un ultra
entier n'est pas prouvé. Règle de prudence : pas plus de 30 % au-dessus de la plus grosse des 3 semaines précédentes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from datarun import plan_edit, plan_engine as pe, storage, technique as tq
from datarun.config import N_WEEKS, RACE_DATE, RACE_DPLUS
from datarun.models import RUNNING_KINDS

MARQUE = "Descentes :"
SAUT = 1.30
PLANCHER = 400                       # en dessous, une hausse ne veut rien dire
REPS = {6: 4, 7: 5, 8: 3, 9: 6, 10: 6, 11: 7, 12: 4, 13: 8, 14: 8, 15: 8, 16: 4, 17: 5}     # par séance de côtes


def descendu(s: tq.Sortie) -> float:
    """Mètres descendus. Tapis : zéro. Donnée absente : on suppose une boucle, donc autant que la montée."""
    if s.act.type_key in ("treadmill_running", "indoor_running"):
        return 0.0
    return s.tech.dminus if s.tech.dminus is not None else (s.act.dplus_m or 0.0)


@dataclass
class Semaine:
    debut: date
    numero: int                      # semaine du plan, 0 avant
    fait: float
    prevu: float | None


def prevu(conn, debut: date) -> float | None:
    """Objectif de la semaine : la montée prévue dehors (on redescend ce qu'on monte), sans le tapis ni la course finale."""
    if not 1 <= pe.week_of(debut) <= N_WEEKS:
        return None
    return float(sum(p.dplus_m for p in storage.get_planned(conn, debut, debut + timedelta(days=6))
                     if p.kind in RUNNING_KINDS and p.kind != "tapis_incline" and p.status != "remplacee" and not plan_edit.is_race(p)))


def semaines(conn, today: date, avant: int = 10, apres: int = 6) -> list[Semaine]:
    lundi = today - timedelta(days=today.weekday())
    runs = tq.sorties(conn, today, 7 * (avant + 2))
    out = []
    for k in range(-avant, apres + 1):
        a = lundi + timedelta(days=7 * k)
        out.append(Semaine(a, pe.week_of(a) if pe.week_of(a) <= N_WEEKS else 0, sum(descendu(s) for s in runs if a <= s.day < a + timedelta(days=7)),
                           prevu(conn, a)))
    return out


@dataclass
class Etat:
    semaine: Semaine
    reference: float                 # plus grosse des 3 semaines précédentes
    limite: float
    alerte: str
    grosse: tuple[date, float] | None
    part: float                      # plus grosse descente / descente de la course


def etat(conn, today: date) -> Etat:
    sem = semaines(conn, today, 3, 0)
    cur, ref = sem[-1], max((s.fait for s in sem[:-1]), default=0.0)
    lim = max(ref * SAUT, PLANCHER)
    alerte = (f"Tu as descendu {cur.fait:.0f} m cette semaine, contre {ref:.0f} m au plus les 3 semaines d'avant. C'est une grosse hausse : pas de descente rapide "
              "pendant 3 jours, et surveille tes cuisses et tes genoux.") if cur.fait > lim else ""
    runs = [(s.day, descendu(s)) for s in tq.sorties(conn, today, 120)]
    big = max(runs, key=lambda x: x[1], default=None)
    big = big if big and big[1] >= 50 else None
    return Etat(cur, ref, lim, alerte, big, big[1] / RACE_DPLUS if big else 0.0)


# ---------- travail de descente dans le plan ----------

def consigne(p) -> str | None:
    n = REPS.get(p.week)
    if not n or p.status != "prevue" or MARQUE in p.description or plan_edit.is_race(p):
        return None
    if p.kind == "cotes":
        return f"{MARQUE} sur {n} des retours en bas, descends en courant relâché, petits pas rapides, sans freiner du talon."
    if p.kind == "sortie_longue" and p.dplus_m >= 100:
        return f"{MARQUE} vise environ {round(p.dplus_m / 50) * 50} m descendus, buste droit et petits pas. Garde-en une partie pour la fin, jambes fatiguées."
    return None


def a_ajouter(conn, today: date) -> list[tuple]:
    out = []
    for p in storage.get_planned(conn, today, RACE_DATE - timedelta(days=1)):
        c = consigne(p)
        if c:
            out.append((p, replace(p, description=f"{p.description.rstrip()} · {c}")))
    return out


def ajouter(conn, today: date) -> int:
    """Complète la description des côtes et des sorties longues (semaines 6 à 17). Durée et D+ ne changent pas ; annulable."""
    ch = a_ajouter(conn, today)
    if ch:
        plan_edit.commit(conn, "Travail de descente ajouté aux côtes et aux sorties longues", ch, True, today)
    return len(ch)
