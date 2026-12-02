"""Données techniques : niveau, allures de travail, zones cardio, cadence, foulée, rendement, vitesse de montée.

Niveau : formules de Daniels et Gilbert (VDOT). Elles donnent l'effort qu'un temps représente, donc les allures équivalentes.
Ce sont des estimations tirées des meilleurs temps de la montre, pas un test de labo.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from math import exp, sqrt
from statistics import mean, median

from datarun import forme, storage
from datarun.models import Activity

FIELDS = {                           # colonne → champ Garmin
    "cadence": "averageRunningCadenceInStepsPerMinute", "foulee_cm": "avgStrideLength", "vo2max": "vO2MaxValue",
    "dminus": "elevationLoss", "s1000": "fastestSplit_1000", "s1609": "fastestSplit_1609", "s5000": "fastestSplit_5000",
    "s10000": "fastestSplit_10000",
}
SPLITS = (("1 km", 1000, "s1000"), ("1 mile", 1609, "s1609"), ("5 km", 5000, "s5000"), ("10 km", 10000, "s10000"))
BACKFILL = "tech_backfill"
FLAT = 15


@dataclass
class Tech:
    id: int
    cadence: float | None = None
    foulee_cm: float | None = None
    vo2max: float | None = None
    dminus: float | None = None
    s1000: float | None = None
    s1609: float | None = None
    s5000: float | None = None
    s10000: float | None = None


@dataclass
class Sortie:
    act: Activity
    tech: Tech

    @property
    def day(self) -> date:
        return self.act.start.date()

    @property
    def km(self) -> float:
        return self.act.distance_m / 1000

    @property
    def kmh(self) -> float:
        return self.act.distance_m / self.act.duration_s * 3.6 if self.act.duration_s else 0

    @property
    def plat(self) -> bool:
        return self.km > 2 and self.act.dplus_m / self.km < FLAT

    @property
    def m_par_battement(self) -> float | None:
        return self.act.distance_m / (self.act.duration_s / 60 * self.act.avg_hr) if self.act.avg_hr and self.act.duration_s else None


# ---------- données ----------

def store(conn, raws: list[dict]) -> None:
    conn.executemany(f"INSERT OR REPLACE INTO act_tech (id,{','.join(FIELDS)}) VALUES ({','.join('?' * (len(FIELDS) + 1))})",
                     [(int(r["activityId"]), *(r.get(g) or None for g in FIELDS.values())) for r in raws])
    conn.commit()


def of(conn, ids: list[int]) -> list[Tech]:
    return [Tech(**dict(r)) for r in conn.execute(
        f"SELECT * FROM act_tech WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()] if ids else []


def sorties(conn, today: date, days: int = 365) -> list[Sortie]:
    acts = [a for a in storage.get_activities(conn, today - timedelta(days=days), today)
            if storage.sport_of(a.type_key) == "course" and a.distance_m and a.duration_s]
    tech = {r["id"]: Tech(**dict(r)) for r in conn.execute("SELECT * FROM act_tech").fetchall()}
    return [Sortie(a, tech.get(a.id) or Tech(a.id)) for a in acts]


# ---------- niveau et allures ----------

def _vo2(v: float) -> float:
    """Coût en oxygène d'une vitesse (m/min)."""
    return -4.60 + 0.182258 * v + 0.000104 * v * v


def vdot(dist_m: float, sec: float) -> float:
    t = sec / 60
    return _vo2(dist_m / t) / (0.8 + 0.1894393 * exp(-0.012778 * t) + 0.2989558 * exp(-0.1932605 * t))


def temps(v: float, dist_m: float) -> float:
    """Secondes équivalentes sur une autre distance, à niveau égal."""
    lo, hi = dist_m / 8, dist_m / 1
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if vdot(dist_m, mid) > v else (lo, mid)
    return (lo + hi) / 2


def allure(v: float, part: float) -> float:
    """Minutes par km quand on court à cette part de son niveau."""
    a, b, c = 0.000104, 0.182258, -4.60 - part * v
    return 1000 / ((-b + sqrt(b * b - 4 * a * c)) / (2 * a))


@dataclass
class Niveau:
    vdot: float
    source: str                      # « 5 km en 19:34 »
    day: date


def mmss(sec: float) -> str:
    s = int(round(sec))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def niveau(conn, today: date, days: int = 180) -> Niveau | None:
    """Meilleure performance des 6 derniers mois, quelle que soit la distance."""
    best = None
    for s in sorties(conn, today, days):
        perfs = [(d, getattr(s.tech, f), lab) for lab, d, f in SPLITS if getattr(s.tech, f)]
        if s.km >= 3:
            perfs.append((s.act.distance_m, s.act.duration_s, f"{s.km:.1f} km".replace(".", ",")))
        for dist, sec, lab in perfs:
            v = vdot(dist, sec)
            if 20 <= v <= 85 and (best is None or v > best.vdot):      # au-delà : erreur de GPS
                best = Niveau(v, f"{lab} en {mmss(sec)}", s.day)
    return best


def allures(v: float) -> list[tuple[str, float, float, str]]:
    """(nom, la plus lente, la plus rapide, à quoi ça sert), en minutes par km sur le plat."""
    return [(n, allure(v, a), allure(v, b), why) for n, a, b, why in (
        ("Footing", 0.60, 0.70, "Presque tout ton volume. Tu peux parler."),
        ("Allure soutenue", 0.75, 0.82, "Finir une sortie longue, sans forcer."),
        ("Seuil", 0.86, 0.89, "Blocs de 8 à 20 min."),
        ("VMA longue", 0.95, 1.00, "Répétitions de 2 à 5 min."))]


EQUIV = (("5 km", 5000), ("10 km", 10000), ("Semi", 21097.5), ("Marathon", 42195))


@dataclass
class Meilleur:
    nom: str
    dist: int
    sec: float
    day: date
    recent: float | None             # meilleur des 90 derniers jours


def meilleurs(conn, today: date) -> list[Meilleur]:
    runs, out = sorties(conn, today, 3650), []
    for lab, dist, f in SPLITS:
        ok = [(getattr(s.tech, f), s.day) for s in runs if getattr(s.tech, f) and vdot(dist, getattr(s.tech, f)) <= 85]
        if ok:
            sec, day = min(ok)
            rec = [t for t, d in ok if (today - d).days <= 90]
            out.append(Meilleur(lab, dist, sec, day, min(rec) if rec else None))
    return out


# ---------- cardio ----------

def fc_max(conn, today: date) -> int | None:
    """Médiane des 15 plus hautes valeurs de l'année : un pic isolé est souvent une erreur du capteur au poignet."""
    v = sorted((s.act.max_hr for s in sorties(conn, today) if s.act.max_hr), reverse=True)
    return round(median(v[:15])) if len(v) >= 10 else None


def fc_repos(conn, today: date) -> int | None:
    v = [n.rhr for n in forme.nights(conn, today - timedelta(days=28), today) if n.rhr]
    return round(median(v)) if len(v) >= 5 else None


def fc_zones(conn, today: date) -> list[tuple[str, int, int]]:
    """Zones calculées sur la réserve (entre repos et max). Vide s'il manque des données."""
    hi, lo = fc_max(conn, today), fc_repos(conn, today)
    if not hi or not lo:
        return []
    f = lambda p: round(lo + p * (hi - lo))  # noqa: E731
    return [("Très facile", f(0.50), f(0.60)), ("Facile", f(0.60), f(0.70)), ("Soutenu", f(0.70), f(0.80)),
            ("Seuil", f(0.80), f(0.90)), ("Maximal", f(0.90), hi)]


# ---------- évolution mois par mois ----------

@dataclass
class Mois:
    label: str
    n: int
    cadence: float | None
    foulee_m: float | None
    m_par_battement: float | None
    vo2max: float | None


MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def par_mois(conn, today: date, n: int = 12) -> list[Mois]:
    """Sorties plates de 20 min et plus. La VO2max est celle de la montre."""
    groups: dict[tuple[int, int], list[Sortie]] = {}
    for s in sorties(conn, today, n * 31):
        if s.plat and s.act.duration_s >= 1200:
            groups.setdefault((s.day.year, s.day.month), []).append(s)

    def avg(v):
        v = [x for x in v if x]
        return mean(v) if v else None

    out = []
    for (y, m), g in sorted(groups.items())[-n:]:
        stride = avg(s.tech.foulee_cm for s in g)
        out.append(Mois(f"{MOIS[m - 1]} {y % 100}", len(g), avg(s.tech.cadence for s in g), stride / 100 if stride else None,
                        avg(s.m_par_battement for s in g), avg(s.tech.vo2max for s in g)))
    return out


def vo2max(conn, today: date) -> tuple[float, date] | None:
    """Dernière valeur donnée par la montre."""
    return next(((s.tech.vo2max, s.day) for s in reversed(sorties(conn, today)) if s.tech.vo2max), None)


# ---------- montée ----------

@dataclass
class Montee:
    day: date
    km: float
    dplus: float
    m_par_h: float                   # sur toute la sortie, descentes comprises


def montees(conn, today: date) -> list[Montee]:
    """Sorties vallonnées (20 m/km et plus, 200 m au moins), de la plus récente à la plus ancienne."""
    return [Montee(s.day, s.km, s.act.dplus_m, s.act.dplus_m / s.act.duration_s * 3600) for s in reversed(sorties(conn, today))
            if s.act.dplus_m >= 200 and s.km and s.act.dplus_m / s.km >= 20]
