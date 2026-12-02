"""Bilan d'une séance : prévu / réalisé, allure, cardio, tours, et le mot du coach.

Tout vient de règles simples et explicables ; aucune n'est un avis médical.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import mean

from datarun import load, muscu, storage
from datarun.config import COTE_LONGUE, PLAN_START
from datarun.models import DoneSession, PlannedSession

FLAT = 15                            # moins de 15 m de D+ par km : terrain plat, allures comparables


@dataclass
class Tour:
    km: float
    sec: float
    hr: float | None = None
    dplus: float = 0

    @property
    def allure(self) -> float:
        return self.sec / 60 / self.km if self.km else 0


@dataclass
class Bilan:
    titre: str
    phrase: str                      # le mot du coach, en une ou deux phrases
    details: list[str] = field(default_factory=list)
    lignes: list[tuple[str, str, str]] = field(default_factory=list)   # (quoi, prévu, fait)
    ton: str = "ok"                  # ok / attention
    prevu: PlannedSession | None = None


def allure(m: float) -> str:
    s = int(round(m * 60))
    return f"{s // 60}'{s % 60:02d}"


# ---------- tours ----------

def save_laps(conn, activity_id: int, laps: list[Tour]) -> None:
    conn.execute("INSERT OR REPLACE INTO laps (activity_id, data) VALUES (?,?)",
                 (activity_id, json.dumps([[round(t.km, 3), round(t.sec, 1), t.hr, round(t.dplus, 1)] for t in laps])))
    conn.commit()


def laps(conn, activity_ids: list[int]) -> list[Tour]:
    out = []
    for i in activity_ids:
        r = conn.execute("SELECT data FROM laps WHERE activity_id=?", (i,)).fetchone()
        out += [Tour(*x) for x in json.loads(r["data"])] if r else []
    return out


def sync_laps(conn, client, today: date, days: int = 180, limit: int = 25) -> int:
    """Les plus récentes d'abord ; l'historique se complète au fil des synchros."""
    n = 0
    for a in reversed(storage.get_activities(conn, today - timedelta(days=days), today)):
        if n >= limit:
            break
        if a.id < 0 or storage.sport_of(a.type_key) != "course" or \
                conn.execute("SELECT 1 FROM laps WHERE activity_id=?", (a.id,)).fetchone():
            continue
        raw = (client.get_activity_splits(a.id) or {}).get("lapDTOs") or []
        save_laps(conn, a.id, [Tour((x.get("distance") or 0) / 1000, x.get("duration") or 0, x.get("averageHR"),
                                    x.get("elevationGain") or 0) for x in raw if (x.get("duration") or 0) > 0])
        n += 1
    return n


# ---------- calculs ----------

def _mean_hr(conn, s: DoneSession) -> float | None:
    acts = [a for a in storage.get_activities(conn, s.day, s.day) if a.id in s.activity_ids and a.avg_hr and a.duration_s]
    return sum(a.avg_hr * a.duration_s for a in acts) / sum(a.duration_s for a in acts) if acts else None


def _high_share(s: DoneSession, first_zone: int) -> float | None:
    """Part du temps passée à partir de la zone donnée (3 → zones 3 à 5)."""
    tot = sum(s.hr_zone_min)
    return sum(s.hr_zone_min[first_zone - 1:]) / tot if tot > 5 else None


def _flat(s: DoneSession) -> bool:
    return s.distance_km > 2 and s.dplus_m / s.distance_km < FLAT


def efficiency(conn, s: DoneSession) -> float | None:
    """Écart (%) de vitesse à cardio égal avec les sorties plates des 8 semaines d'avant. Positif = mieux."""
    hr = _mean_hr(conn, s)
    if not hr or not _flat(s) or s.duration_min < 20:
        return None
    ref = []
    for o in storage.get_done_sessions(conn, s.day - timedelta(days=56), s.day - timedelta(days=1)):
        h = _mean_hr(conn, o) if o.sport == "course" and _flat(o) and o.duration_min >= 20 else None
        if h and abs(h - hr) <= 12:          # comparer des efforts comparables
            ref.append(o.distance_km / o.duration_min / h)
    return (s.distance_km / s.duration_min / hr / mean(ref) - 1) * 100 if len(ref) >= 4 else None


def drift(tours: list[Tour]) -> float | None:
    """Dérive du cardio (%) : même vitesse, cœur plus rapide en deuxième moitié. Sorties continues de 45 min et plus."""
    t = [x for x in tours if x.hr and x.km > 0.3]
    total = sum(x.sec for x in t)
    if total < 45 * 60 or len(t) < 4 or sum(x.dplus for x in t) / sum(x.km for x in t) >= FLAT:
        return None
    paces = [x.allure for x in t]
    if (max(paces) - min(paces)) / mean(paces) > 0.35:          # séance à blocs : la dérive ne veut rien dire
        return None
    half, acc, a, b = total / 2, 0.0, [], []
    for x in t:
        (a if acc + x.sec / 2 < half else b).append(x)
        acc += x.sec

    def cost(g):
        return sum(x.hr * x.sec for x in g) / sum(x.sec for x in g) / (sum(x.km for x in g) / sum(x.sec for x in g))

    return (cost(b) / cost(a) - 1) * 100 if a and b else None


def planned_for(conn, s: DoneSession) -> PlannedSession | None:
    return next((p for p in storage.get_planned(conn, s.day, s.day) if p.done_group_id == s.group_id), None)


# ---------- bilan ----------

def make(conn, s: DoneSession) -> Bilan:
    p = planned_for(conn, s)
    return _strength(conn, s, p) if s.sport == "muscu" else _run(conn, s, p) if s.sport == "course" else \
        Bilan("Séance faite", f"{s.duration_min:.0f} min qui comptent dans ta charge sans taper dans tes articulations.", prevu=p)


def _strength(conn, s: DoneSession, p: PlannedSession | None) -> Bilan:
    logs = muscu.seances_faites(conn)
    log = next((x for x in logs if x.group_id == s.group_id), None)
    b = Bilan("Muscu faite", f"{s.duration_min:.0f} min de muscu.", prevu=p)
    if p:
        b.lignes.append(("Durée", f"{p.duration_min} min", f"{s.duration_min:.0f} min"))
    if log:
        n = sum(len(e.series) for e in log.exos)
        b.phrase = f"{log.nom} : {n} séries" + (f", {log.volume:,.0f} kg soulevés.".replace(",", " ") if log.volume else ".")
        prev = next((x for x in logs if x.nom == log.nom and (x.day, x.group_id) != (log.day, log.group_id) and x.day <= log.day), None)
        if prev and prev.volume and log.volume:
            d = (log.volume / prev.volume - 1) * 100
            b.phrase += f" C'est {abs(d):.0f} % de {'plus' if d >= 0 else 'moins'} que le {prev.day:%d/%m}." if abs(d) >= 1 else \
                f" Pareil que le {prev.day:%d/%m}."
    return b


def _run(conn, s: DoneSession, p: PlannedSession | None) -> Bilan:
    b = Bilan("", "", prevu=p)
    hr, pace = _mean_hr(conn, s), s.duration_min / s.distance_km if s.distance_km else None
    tours = laps(conn, s.activity_ids)
    z3, z4 = _high_share(s, 3), _high_share(s, 4)
    b.lignes.append(("Durée", f"{p.duration_min} min" if p else "", f"{s.duration_min:.0f} min"))
    if (p and p.dplus_m) or s.dplus_m >= 100:
        b.lignes.append(("Montée", f"{p.dplus_m} m" if p else "", f"{s.dplus_m:.0f} m"))
    if pace:
        b.lignes.append(("Allure", "", f"{allure(pace)}/km"))
    if hr:
        b.lignes.append(("Cardio moyen", "", f"{hr:.0f}"))
    if z3 is not None:
        b.lignes.append(("Temps en zone 3 et plus", "le moins possible" if p and p.intensity == "facile" else "", f"{z3 * 100:.0f} %"))

    ratio = s.duration_min / p.duration_min if p and p.duration_min else 1.0
    praise, warn = [], []
    race = bool(p and p.kind == "course")
    if race:
        praise.append("Course faite, bravo. Récupère vraiment les prochains jours, même si tu te sens bien.")
    elif p and p.intensity == "facile" and z3 is not None:
        if z3 > 0.40:
            warn.append(f"C'était prévu facile, mais {z3 * 100:.0f} % du temps était en zone 3 ou plus. Ralentis : tu dois pouvoir parler.")
        else:
            praise.append("Allure bien facile, c'est exactement ce qu'il fallait.")
    elif p and p.intensity == "dur" and z4 is not None:
        m = z4 * sum(s.hr_zone_min)
        if m >= 8:
            praise.append(f"Séance dure bien faite : {m:.0f} min en zone 4 et plus.")
        else:
            warn.append("Le cardio n'est presque pas monté. Si tu étais fatigué, c'est bien d'avoir levé le pied. Sinon, sois plus franc sur "
                        "les répétitions.")
    elif not p and z3 is not None:
        praise.append(("Sortie en plus du plan." if s.day >= PLAN_START else "Sortie d'avant le plan.")
                      + (" Elle était plutôt soutenue : garde la prochaine facile." if z3 > 0.5 else ""))
    if p and not race:
        if ratio < 0.75:
            warn.append(f"Tu as fait {p.duration_min - s.duration_min:.0f} min de moins que prévu. Ce n'est pas grave une fois, ne cherche pas "
                        "à les rattraper.")
        elif ratio > 1.3:
            warn.append(f"Tu as fait {s.duration_min - p.duration_min:.0f} min de plus que prévu. Reste proche du plan : c'est la hausse trop rapide "
                        "qui blesse.")
        if p.dplus_m >= 200 and s.dplus_m < p.dplus_m * 0.5:
            warn.append(f"Il manque {p.dplus_m - s.dplus_m:.0f} m de montée. Va les chercher la prochaine fois : {COTE_LONGUE} ou tapis incliné.")

    if not race:
        e = efficiency(conn, s)
        if e is not None and abs(e) >= 3:
            (praise if e > 0 else b.details).append(
                f"À cardio égal, tu vas {abs(e):.0f} % plus {'vite' if e > 0 else 'lentement'} que sur tes sorties des 8 dernières semaines."
                + ("" if e > 0 else " Fatigue, chaleur ou terrain : à surveiller seulement si ça se répète."))
        d = drift(tours)
        if d is not None:
            if d > 8:
                b.details.append(f"Ton cardio a dérivé de {d:.0f} % en deuxième moitié : pars plus lentement et bois dès le début.")
            elif d < 5:
                b.details.append(f"Cardio stable jusqu'au bout (dérive de {max(d, 0):.0f} %) : bonne endurance.")
    if s.dplus_m >= 300 and s.duration_min:
        b.details.append(f"Tu as grimpé en moyenne {s.dplus_m / s.duration_min * 60:.0f} m par heure, descentes comprises.")
    loads = load.daily_loads(storage.get_done_sessions(conn, s.day - timedelta(days=27), s.day))
    a, c, r = load.load_ratio(loads, s.day)
    b.details.append(f"Charge de la séance : {load.session_load(s):.0f}." + (f" Ratio de la semaine : {r:.2f}".replace(".", ",") + (
        ", au-dessus de la zone sûre. Reste facile les deux prochains jours." if r > 1.3 else ".") if r else ""))

    b.ton = "attention" if warn else "ok"
    first = (warn or praise or ["Séance faite comme prévu." if p else "Séance enregistrée."])[0]
    b.phrase = first + (" " + praise[0] if warn and praise else "")
    b.details = warn[1:] + (praise if not warn else praise[1:])[1 if not warn else 0:] + b.details
    b.titre = p.title if p else "Sortie hors plan" if s.day >= PLAN_START else "Sortie libre"
    return b


def last(conn, today: date, days: int = 4) -> tuple[DoneSession, Bilan] | None:
    """Dernière séance récente, pour l'accueil."""
    done = storage.get_done_sessions(conn, today - timedelta(days=days), today)
    return (done[-1], make(conn, done[-1])) if done else None
