"""Plan de course modifiable : tronçons, effort, horaires, arrêts, consignes et (plus tard) nourriture.

Tant que l'athlète n'a rien modifié, `load` renvoie une proposition calculée sur le tracé du moment. Dès la première
modification, son plan est enregistré (réglage « race_plan ») et n'est plus jamais réécrit sans son accord.
Les horaires ne sont pas enregistrés : `compute` les recalcule pour l'allure choisie.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta

from datarun import course_profile as cp, forecast, journal, storage
from datarun.config import RACE_DATE, RACE_KM, RACE_LIMIT_H

KEY, UNDO = "race_plan", "race_plan_undo"
EFFORTS = {"facile": "Facile", "regulier": "Régulier", "marche": "Marche active", "souple": "Descente souple",
           "relance": "Relance"}
RAVITO = {"non": "Pas de ravito", "suppose": "Ravito supposé", "confirme": "Ravito annoncé"}
FATIGUE = 0.20                      # la fin est 20 % plus lente que le début, à difficulté égale
LEVER, COUCHER = (6, 25), (20, 35)  # soleil au Markstein le 24 avril, à quelques minutes près
REGLES = ("Les 40 premiers km doivent sembler trop faciles. Si tu doutes, ralentis.\n"
          "Marche dans toutes les montées raides, dès la première.\n"
          "Mange et bois avant d'avoir faim ou soif, dès la première heure.\n"
          "Un souci (pied, ventre, froid) se règle tout de suite, pas au prochain ravito.")


@dataclass
class Troncon:
    id: int
    nom: str                        # point d'arrivée du tronçon
    fin: float                      # km
    effort: str = "regulier"
    consigne: str = ""
    minutes: int | None = None      # None : calculé ; sinon imposé par l'athlète
    arret: int = 0                  # minutes d'arrêt au point d'arrivée
    ravito: str = "non"
    barriere: str | None = None     # « HH:MM »
    manger: str = ""
    glucides: int | None = None
    eau: int | None = None


@dataclass
class Plan:
    troncons: list[Troncon]
    regles: str = REGLES
    trace: str = ""
    perso: bool = False             # modifié par l'athlète ?

    @property
    def trace_changee(self) -> bool:
        return self.perso and self.trace != signature()


edited = replace


def signature() -> str:
    r = cp.route()
    return f"{'provisoire' if r['provisoire'] else 'gpx'}-{r['km_mesures']:.2f}-{len(r['pts'])}"


# ---------- proposition ----------

def _ultra_hr(conn) -> int:
    """Cardio moyen de la plus grosse sortie de l'année : la seule vraie référence d'allure « longue durée »."""
    runs = [s for s in storage.get_done_sessions(conn, RACE_DATE - timedelta(days=365), RACE_DATE) if s.sport == "course"]
    if not runs:
        return 150
    s = max(runs, key=lambda r: forecast.effort_km(r.distance_km, r.dplus_m))
    acts = [a for a in storage.get_activities(conn, s.day, s.day) if a.id in s.activity_ids and a.avg_hr]
    if not acts or s.duration_min < 240:
        return 150
    hr = sum(a.avg_hr * a.duration_s for a in acts) / sum(a.duration_s for a in acts)
    return int(round(hr / 5) * 5)


def _extreme(a: float, b: float, high: bool) -> float:
    pts = [p for p in cp.profile() if a <= p[0] <= b]
    return (max if high else min)(pts, key=lambda p: p[1])[0]


def propose(conn) -> Plan:
    km = {p["nom"]: p["km"] for p in cp.places() if p["km"] is not None}
    hr = _ultra_hr(conn)
    sch, vue, ama, ode = (km.get(n) for n in ("Schnepfenried", "Vue des Alpes", "Saint-Amarin", "Oderen"))
    rows: list[tuple] = []
    if None not in (sch, vue, ama, ode) and 3 < sch and sch + 25 < vue and vue + 8 < ama and ama + 10 < ode < RACE_KM - 4:
        creux = _extreme(sch, sch + 8, False)
        haut = _extreme(creux, creux + 8, True)
        sommet = _extreme(haut + 12, vue, True)
        pied = _extreme(haut + 8, sommet - 3, False)
        cretes = _extreme(ama + 5, ode - 5, True)
        rows = [
            ("Schnepfenried", sch, "facile", 3, "suppose",
             f"De nuit sur la crête, frontale allumée. Laisse partir ceux qui foncent : tu dois pouvoir parler, sous {hr} de cardio. "
             "Le jour se lève vers 6 h 25."),
            ("Fond de la première descente", creux, "souple", 0, "non",
             "Première grosse descente. Petits pas, buste droit, sans freiner fort : ces quadriceps doivent durer toute la "
             "journée. Ne cherche pas à gagner de temps ici."),
            ("Haut de la première montée", haut, "marche", 3, "suppose",
             "Marche active dès que ça raidit, mains sur les cuisses ou bâtons. Profites-en pour manger."),
            ("Pied du Grand Ballon", pied, "facile", 3, "suppose",
             "Long passage vallonné : c'est là qu'on part trop vite sans s'en rendre compte. Trottine sur le plat, marche dans "
             "les bosses."),
            ("Sous le Grand Ballon", sommet, "marche", 0, "non",
             "Grosse montée vers le point haut de la course. Même rythme du bas jusqu'en haut. Il peut y avoir du vent et du froid "
             "là-haut : sors la veste avant d'avoir froid."),
            ("Vue des Alpes", vue, "souple", 3, "suppose",
             "Tu passes la mi-course. Fais le point : jambes, ventre, pieds. Si tu te sens bien, garde-le pour après Saint-Amarin."),
            ("Saint-Amarin", ama, "souple", 3, "suppose",
             "Longue descente dans la vallée, puis du plat. Souple en descente, trot facile en bas. Remplis les gourdes et mange "
             "vraiment : la montée la plus dure arrive."),
            ("Sur les hauteurs", cretes, "marche", 3, "suppose",
             "La montée clé, annoncée comme la principale difficulté. Marche régulière, sans t'arrêter. C'est ici que se gagne ou se "
             "perd ta course, pas avant."),
            ("Oderen", ode, "souple", 3, "confirme",
             "Les cuisses vont brûler : petits pas, regarde loin devant. À Oderen, recharge pour la dernière montée et prépare la "
             "frontale si tu es en retard."),
            ("Arrivée au Markstein", float(RACE_KM), "relance", 0, "non",
             "Dernière ascension, puis les escaliers de l'Hôtel Wolf. Marche fort, trottine dès que c'est plat. Donne tout ce qui "
             "reste."),
        ]
    if not rows or any(b[1] - a[1] < 0.8 for a, b in zip(rows, rows[1:])):
        n = 8
        rows = [(f"Km {RACE_KM * (i + 1) // n}" if i < n - 1 else "Arrivée", float(RACE_KM * (i + 1) // n), "facile" if i < 4 else "regulier",
                 3 if i < n - 1 else 0, "suppose" if i < n - 1 else "non",
                 "Facile : tu dois pouvoir parler." if i < 4 else "Régulier : marche les montées, relance sur le plat.")
                for i in range(n)]
    return Plan([Troncon(i + 1, nom, round(fin, 1), eff, txt, None, stop, rav)
                 for i, (nom, fin, eff, stop, rav, txt) in enumerate(rows)], trace=signature())


# ---------- enregistrement ----------

def load(conn) -> Plan:
    raw = storage.get_setting(conn, KEY)
    if not raw:
        return propose(conn)
    d = json.loads(raw)
    return Plan([Troncon(**t) for t in d["troncons"]], d["regles"], d["trace"], True)


def _store(conn, p: Plan) -> None:
    prev = json.loads(storage.get_setting(conn, UNDO, "[]"))
    storage.set_setting(conn, UNDO, json.dumps((prev + [storage.get_setting(conn, KEY) or ""])[-20:]))
    p.troncons.sort(key=lambda t: t.fin)
    storage.set_setting(conn, KEY, json.dumps({"troncons": [asdict(t) for t in p.troncons], "regles": p.regles,
                                               "trace": p.trace}, ensure_ascii=False))


def can_undo(conn) -> bool:
    return storage.get_setting(conn, UNDO, "[]") != "[]"


def undo(conn) -> bool:
    prev = json.loads(storage.get_setting(conn, UNDO, "[]"))
    if not prev:
        return False
    storage.set_setting(conn, KEY, prev.pop())
    storage.set_setting(conn, UNDO, json.dumps(prev))
    return True


def _check(t: Troncon, p: Plan) -> list[str]:
    others = [x for x in p.troncons if x.id != t.id]
    if not t.nom:
        return ["Donne un nom à ce point."]
    if t.effort not in EFFORTS or t.ravito not in RAVITO:
        return ["Choix inconnu."]
    is_last = bool(p.troncons) and t.id == p.troncons[-1].id
    if is_last and t.fin != RACE_KM:
        return [f"L'arrivée reste au km {RACE_KM}."]
    if not is_last and not 0.5 <= t.fin <= RACE_KM - 0.5:
        return [f"Le km doit être entre 0,5 et {RACE_KM - 0.5:g}.".replace(".5", ",5")]
    if any(abs(x.fin - t.fin) < 0.3 for x in others):
        return ["Il y a déjà un point à ce km."]
    if t.minutes is not None and not 1 <= t.minutes <= 600:
        return ["Le temps du tronçon doit être entre 1 min et 10 h."]
    if not 0 <= t.arret <= 120:
        return ["L'arrêt doit être entre 0 et 120 min."]
    if t.barriere and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t.barriere):
        return ["La barrière horaire doit être une heure, par exemple 14:30."]
    if any(v is not None and not 0 <= v <= m for v, m in ((t.glucides, 1000), (t.eau, 10000))):
        return ["Vérifie les glucides et la boisson."]
    return []


def save_troncon(conn, t: Troncon) -> list[str]:
    p = load(conn)
    t = replace(t, nom=t.nom.strip(), consigne=t.consigne.strip(), manger=t.manger.strip(), fin=round(float(t.fin), 1),
                barriere=t.barriere or None)
    if all(x.id != t.id for x in p.troncons):
        return ["Ce tronçon n'existe plus : recharge la page."]
    bad = _check(t, p)
    if bad:
        return bad
    if t not in p.troncons:
        p.troncons = [t if x.id == t.id else x for x in p.troncons]
        _store(conn, p)
    return []


def add_troncon(conn, nom: str, km: float) -> list[str]:
    """Ajoute un point : coupe en deux le tronçon qui le contient."""
    p = load(conn)
    host = next((x for x in sorted(p.troncons, key=lambda x: x.fin) if x.fin > km), p.troncons[-1])
    t = Troncon(max(x.id for x in p.troncons) + 1, nom.strip(), round(float(km), 1), host.effort)
    bad = _check(t, p)
    if bad:
        return bad
    if host.minutes is not None:                # un temps imposé ne vaut plus pour un tronçon raccourci
        p.troncons = [replace(x, minutes=None) if x.id == host.id else x for x in p.troncons]
    p.troncons.append(t)
    _store(conn, p)
    return []


def delete_troncon(conn, tid: int) -> list[str]:
    p = load(conn)
    if tid == p.troncons[-1].id:
        return ["L'arrivée ne se supprime pas."]
    i = next((k for k, x in enumerate(p.troncons) if x.id == tid), None)
    if i is None:
        return ["Ce tronçon n'existe plus : recharge la page."]
    nxt = p.troncons[i + 1]
    p.troncons[i + 1] = replace(nxt, minutes=None)
    del p.troncons[i]
    _store(conn, p)
    return []


def save_rules(conn, text: str) -> None:
    p = load(conn)
    if text.strip() != p.regles:
        p.regles = text.strip()
        _store(conn, p)


def reset(conn) -> None:
    """Repart de la proposition, sur le tracé actuel."""
    _store(conn, propose(conn))


def keep_after_new_route(conn) -> None:
    p = load(conn)
    p.trace = signature()
    _store(conn, p)


# ---------- allure ----------

def scenarios(conn, today: date, target_min: int | None) -> list[tuple[str, str, int]]:
    f = forecast.forecast(conn, today)
    out = []
    if f:
        out = [("prono", "Pronostic", int(round(f.race_min / 5) * 5)),
               ("prudent", "Prudent", int(round((f.race_min + f.high) / 2 / 5) * 5))]
    if target_min:
        out.append(("but", "Mon objectif", int(target_min)))
    return out or [("but", "Temps visé", 720)]


def chosen(conn, today: date, cfg: dict) -> tuple[str, int]:
    sc = scenarios(conn, today, cfg.get("target_min"))
    return next(((k, m) for k, _, m in sc if k == cfg.get("allure")), (sc[0][0], sc[0][2]))


# ---------- horaires ----------

@dataclass
class Leg:
    t: Troncon
    debut: float
    km: float
    dplus: float
    dmoins: float
    minutes: float
    depart: datetime
    arrivee: datetime
    marge: float | None             # minutes d'avance sur la barrière du point
    nuit: bool
    besoin_glucides: float
    besoin_eau: float

    @property
    def heure(self) -> str:
        return f"{self.arrivee + timedelta(seconds=30):%H:%M}"


@dataclass
class Computed:
    legs: list[Leg]
    total: float                    # minutes, arrêts compris
    arrets: int
    besoin_glucides: float
    besoin_eau: float
    glucides_prevus: int
    remplis: int
    marge_finale: float = 0
    _costs: list[float] = field(default_factory=list, repr=False)


def _cost(k0: float, k1: float) -> tuple[float, float, float]:
    """(difficulté, D+, D−) : km + D+/100 + D−/400, avec la fatigue qui monte."""
    cost = up = down = 0.0
    k = k0
    while k < k1 - 1e-9:
        n = min(k + 0.25, k1)
        d = cp.altitude_at(n) - cp.altitude_at(k)
        u, w = max(d, 0), max(-d, 0)
        cost += ((n - k) + u / 100 + w / 400) * (1 + FATIGUE * (k + n) / 2 / RACE_KM)
        up, down, k = up + u, down + w, n
    return cost, up, down


def compute(p: Plan, target_min: float, start: str, carbs_h: float, water_h: float) -> Computed:
    hh, mm = (int(x) for x in start.split(":"))
    t0 = clock = datetime.combine(RACE_DATE, datetime.min.time()).replace(hour=hh, minute=mm)
    starts = [0.0] + [t.fin for t in p.troncons[:-1]]
    geo = [_cost(a, t.fin) for a, t in zip(starts, p.troncons)]
    stops = sum(t.arret for t in p.troncons)
    natural = (target_min - stops) / sum(g[0] for g in geo)
    auto = sum(g[0] for g, t in zip(geo, p.troncons) if t.minutes is None)
    left = target_min - stops - sum(t.minutes or 0 for t in p.troncons)
    # les tronçons calculés absorbent l'écart, mais jamais au point de devenir irréalistes (plus de 15 % plus vite)
    rate = max(left / auto, natural * 0.85) if auto else 0.0
    sunrise, sunset = (t0.replace(hour=h, minute=m) for h, m in (LEVER, COUCHER))
    legs = []
    for a, t, (c, up, down) in zip(starts, p.troncons, geo):
        mins = float(t.minutes) if t.minutes is not None else c * rate
        end = clock + timedelta(minutes=mins)
        marge = None
        if t.barriere:
            h, m = (int(x) for x in t.barriere.split(":"))
            lim = t0.replace(hour=h, minute=m)
            marge = ((lim if lim >= t0 else lim + timedelta(days=1)) - end).total_seconds() / 60
        legs.append(Leg(t, a, t.fin - a, up, down, mins, clock, end, marge, clock < sunrise or end > sunset,
                        carbs_h * mins / 60, water_h * mins / 60))
        clock = end + timedelta(minutes=t.arret)
    total = (clock - t0).total_seconds() / 60
    return Computed(legs, total, stops, sum(x.besoin_glucides for x in legs), sum(x.besoin_eau for x in legs),
                    sum(t.glucides or 0 for t in p.troncons), sum(bool(t.manger or t.glucides) for t in p.troncons),
                    RACE_LIMIT_H * 60 - total)


def minutes_by_km(c: Computed) -> list[float]:
    """Minutes écoulées à chaque km entier, arrêts compris (pour la carte 3D)."""
    out, i, t0 = [0.0], 0, c.legs[0].depart
    for k in range(1, RACE_KM + 1):
        while i < len(c.legs) - 1 and c.legs[i].t.fin < k - 1e-9:
            i += 1
        leg = c.legs[i]
        whole = _cost(leg.debut, leg.t.fin)[0]
        part = _cost(leg.debut, k)[0] / whole if whole else 1.0
        out.append(round((leg.depart - t0).total_seconds() / 60 + leg.minutes * min(part, 1.0), 2))
    return out


def plan_time(conn, today: date) -> tuple[Plan, Computed, dict]:
    """Le plan et ses horaires pour l'allure choisie."""
    cfg = journal.race_cfg(conn)
    p = load(conn)
    return p, compute(p, chosen(conn, today, cfg)[1], cfg["start"], cfg["carbs"], cfg["water"]), cfg
