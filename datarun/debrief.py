"""Analyse complète d'une séance de course : courbes de la montre, répétitions, kilomètres, meilleurs passages, commentaire.

Les courbes sont gardées dans la base (une fois par activité). Les commentaires viennent de règles lisibles ici, chacune
appuyée sur un chiffre de la séance. Ce ne sont ni des mesures de labo ni un avis médical.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from statistics import mean, median, pstdev

from datarun import bilan, courses, journal, load, storage, technique as tq
from datarun.bilan import Tour, allure
from datarun.models import HARD, DoneSession, PlannedSession

COLS = {"t": "sumDuration", "d": "sumDistance", "v": "directSpeed", "hr": "directHeartRate", "cad": "directDoubleCadence",
        "alt": "directElevation", "lat": "directLatitude", "lon": "directLongitude"}
FEEL = {0: "Épuisé", 25: "Difficile", 50: "Moyen", 75: "Bien", 100: "Excellent"}
CIEL = {"fair": "ciel dégagé", "clear": "ciel dégagé", "partly cloudy": "quelques nuages", "mostly cloudy": "nuageux", "cloudy": "couvert",
        "overcast": "couvert", "rain": "pluie", "light rain": "pluie légère", "heavy rain": "forte pluie", "fog": "brouillard",
        "drizzle": "bruine", "light drizzle": "bruine", "snow": "neige", "light snow": "neige légère", "mist": "brume", "windy": "venteux",
        "showers": "averses", "thunderstorm": "orage"}


# ---------- courbes ----------

@dataclass
class Courbe:
    """t en secondes, d en mètres, v en km/h. Une case vide = la montre n'a rien mesuré."""
    t: list[float]
    d: list[float]
    v: list[float | None]
    hr: list[float | None]
    cad: list[float | None]
    alt: list[float | None]
    lat: list[float | None]
    lon: list[float | None]
    parts: list[float] = field(default_factory=lambda: [0.0])          # début de chaque activité regroupée

    def moyenne(self, nom: str, a: float, b: float) -> float | None:
        tot = w = 0.0
        vals = getattr(self, nom)
        for i in range(len(self.t) - 1):
            if a <= self.t[i] < b and vals[i] is not None:
                dt = self.t[i + 1] - self.t[i]
                tot, w = tot + vals[i] * dt, w + dt
        return tot / w if w else None

    def extreme(self, nom: str, a: float, b: float, f=max) -> float | None:
        v = [x for t, x in zip(self.t, getattr(self, nom)) if a <= t <= b and x is not None]
        return f(v) if v else None

    def a(self, nom: str, t: float) -> float | None:
        """Valeur la plus proche de l'instant t."""
        ok = [(abs(x - t), v) for x, v in zip(self.t, getattr(self, nom)) if v is not None and abs(x - t) <= 15]
        return min(ok)[1] if ok else None


def parse(raw: dict) -> dict | None:
    ix = {m["key"]: m["metricsIndex"] for m in raw.get("metricDescriptors") or []}
    rows = [r["metrics"] for r in raw.get("activityDetailMetrics") or []]
    if not rows or COLS["t"] not in ix or COLS["d"] not in ix:
        return None
    rows = [r for r in rows if r[ix[COLS["t"]]] is not None and r[ix[COLS["d"]]] is not None]
    rnd = {"t": 1, "d": 1, "v": 2, "hr": 0, "cad": 0, "alt": 1, "lat": 5, "lon": 5}
    out = {}
    for k, key in COLS.items():
        col = [r[ix[key]] if key in ix else None for r in rows]
        out[k] = [None if x is None else round(x * 3.6 if k == "v" else x, rnd[k]) for x in col]
    return out if len(out["t"]) >= 10 else None


def fetch(conn, client, aid: int) -> None:
    """Télécharge les courbes d'une activité. La météo, les zones et le ressenti sont un plus : leur absence ne bloque rien."""
    data = parse(client.get_activity_details(aid, maxchart=2000, maxpoly=0) or {})
    extra = {}
    for name, job in (("meteo", lambda: client.get_activity_weather(aid)), ("zones", lambda: client.get_activity_hr_in_timezones(aid)),
                      ("resume", lambda: client.get_activity(aid)["summaryDTO"])):
        try:
            extra[name] = job()
        except Exception:
            extra[name] = None
    res = extra["resume"] or {}
    info = {"zones": [z.get("zoneLowBoundary") for z in extra["zones"] or []], "rpe": res.get("directWorkoutRpe"), "feel": res.get("directWorkoutFeel"),
            "kcal": res.get("calories"), "elapsed": res.get("elapsedDuration"), "meteo": _meteo(extra["meteo"] or {})}
    conn.execute("INSERT OR REPLACE INTO streams (activity_id, data, info) VALUES (?,?,?)",
                 (aid, json.dumps(data, separators=(",", ":")), json.dumps(info)))
    conn.commit()


def _meteo(w: dict) -> dict | None:
    if w.get("temp") is None:
        return None
    desc = ((w.get("weatherTypeDTO") or {}).get("desc") or "").lower()
    return {"temp": round((w["temp"] - 32) / 1.8), "vent": round((w.get("windSpeed") or 0) * 1.609), "humidite": w.get("relativeHumidity"),
            "ciel": CIEL.get(desc, "")}


def missing(conn, ids: list[int]) -> list[int]:
    have = {r["activity_id"] for r in conn.execute("SELECT activity_id FROM streams").fetchall()}
    return [i for i in ids if i > 0 and i not in have]


def sync(conn, client, today: date, days: int = 4) -> None:
    """Courbes des dernières sorties ; les plus anciennes sont téléchargées quand on ouvre leur analyse."""
    for s in storage.get_done_sessions(conn, today - timedelta(days=days), today):
        if s.sport == "course":
            for i in missing(conn, s.activity_ids):
                fetch(conn, client, i)


def infos(conn, ids: list[int]) -> dict[int, dict]:
    return {i: json.loads(r["info"]) for i in ids if (r := conn.execute("SELECT info FROM streams WHERE activity_id=?", (i,)).fetchone())}


def courbe(conn, ids: list[int]) -> Courbe | None:
    """Les activités regroupées (échauffement, séance…) sont mises bout à bout, sans le temps d'attente entre elles."""
    out, t0, d0 = None, 0.0, 0.0
    for i in ids:
        r = conn.execute("SELECT data FROM streams WHERE activity_id=?", (i,)).fetchone()
        x = json.loads(r["data"]) if r else None
        a = conn.execute("SELECT duration_s, distance_m FROM activities WHERE id=?", (i,)).fetchone()
        if x:
            x["t"], x["d"] = [v + t0 for v in x["t"]], [v + d0 for v in x["d"]]
            if out is None:
                out = Courbe(**x, parts=[t0])
            else:
                for k in COLS:
                    getattr(out, k).extend(x[k])
                out.parts.append(t0)
        t0, d0 = t0 + (a["duration_s"] or 0), d0 + (a["distance_m"] or 0)
    return out


# ---------- répétitions ----------

@dataclass
class Bloc:
    """Un morceau de la séance, en général un tour de montre."""
    debut: float
    sec: float
    km: float
    vite: bool
    hr: float | None = None
    hr_max: float | None = None
    cad: float | None = None
    serie: int = 1
    recup_sec: float | None = None   # récupération qui suit
    recup_km: float | None = None
    chute: float | None = None       # battements perdus en 60 s de récupération

    @property
    def allure(self) -> float:
        return self.sec / 60 / self.km if self.km else 0

    @property
    def kmh(self) -> float:
        return self.km / self.sec * 3600 if self.sec else 0


def _runs(tours: list[Tour], cut: float, t0: float) -> list[Bloc]:
    """Tours regroupés en morceaux rapides et lents."""
    out: list[Bloc] = []
    for x in tours:
        fast = x.km / x.sec * 3600 > cut
        if out and out[-1].vite == fast:
            p = out[-1]
            hr = (p.hr * p.sec + x.hr * x.sec) / (p.sec + x.sec) if p.hr and x.hr else p.hr or x.hr
            out[-1] = replace(p, sec=p.sec + x.sec, km=p.km + x.km, hr=hr)
        else:
            out.append(Bloc(t0, x.sec, x.km, fast, x.hr))
        t0 += x.sec
    return out


def repetitions(tours: list[Tour], t0: float = 0.0, c: Courbe | None = None) -> list[Bloc]:
    """Répétitions d'un fractionné, repérées par l'alternance vite / lent des tours. Vide si la sortie est continue."""
    ok = [x for x in tours if x.sec >= 10 and x.km >= 0.03]
    if len(ok) < 5:
        return []
    sp = sorted(x.km / x.sec * 3600 for x in ok)
    gap, i = max((sp[i + 1] / sp[i], i) for i in range(1, len(sp) - 2))        # la plus nette séparation
    slow, fast = sp[:i + 1], sp[i + 1:]
    if gap < 1.12 or mean(fast) / mean(slow) < 1.25:
        return []
    runs = _runs(tours, (sp[i] + sp[i + 1]) / 2, t0)
    reps = [k for k, b in enumerate(runs) if b.vite]
    if len(reps) >= 4:                                                         # échauffement ou retour au calme couru d'un trait
        mk, mp = median(runs[k].km for k in reps), median(runs[k].allure for k in reps)
        reps = [k for k in reps if not (k in (reps[0], reps[-1]) and runs[k].km > 2.5 * mk and runs[k].allure > 1.08 * mp)]
    if len(reps) < 3:
        return []
    out = []
    for n, k in enumerate(reps):
        b = runs[k]
        end = b.debut + b.sec
        rec = runs[k + 1] if n + 1 < len(reps) else None                        # après la dernière : retour au calme
        if c:
            b = replace(b, hr=c.moyenne("hr", b.debut, end) or b.hr, hr_max=c.extreme("hr", b.debut, end + 8), cad=c.moyenne("cad", b.debut, end))
            h0, h1 = c.a("hr", end), c.a("hr", end + 60)
            if rec and rec.sec >= 50 and h0 and h1:
                b = replace(b, chute=h0 - h1)
        out.append(replace(b, recup_sec=rec.sec if rec else None, recup_km=rec.km if rec else None))
    usual = median(b.recup_sec for b in out if b.recup_sec)
    s = 1
    for b in out:
        b.serie = s
        if b.recup_sec and b.recup_sec > usual * 1.6 and b.recup_sec > usual + 30:
            s += 1
    return out


def _cv(v: list[float]) -> float:
    return pstdev(v) / mean(v) * 100 if len(v) > 1 and mean(v) else 0.0


def _mn(sec: float) -> str:
    s = int(round(sec))
    return f"{s // 60}'{s % 60:02d}" if s >= 60 else f"{s} s"


def structure(reps: list[Bloc]) -> str:
    """« 2 × 5 × 600 m »."""
    km, sec = [b.km * 1000 for b in reps], [b.sec for b in reps]
    if _cv(km) < 4:
        step = 50 if mean(km) < 1500 else 100
        what = f"{round(mean(km) / step) * step:.0f} m"
    elif _cv(sec) < 4:
        what = _mn(round(mean(sec) / 5) * 5)
    else:
        step = 10 if max(km) < 400 else 50
        return f"{len(reps)} blocs de {round(min(km) / step) * step:.0f} à {round(max(km) / step) * step:.0f} m"
    counts = [sum(b.serie == s for b in reps) for s in range(1, reps[-1].serie + 1)]
    if len(counts) > 1 and len(set(counts)) == 1 and counts[0] > 1:
        return f"{len(counts)} × {counts[0]} × {what}"
    return f"{len(reps)} × {what}"


def recups(reps: list[Bloc]) -> str:
    r = [b for b in reps if b.recup_sec]
    if not r:
        return ""
    usual = median(b.recup_sec for b in r)
    short, long_ = [b for b in r if b.recup_sec <= usual * 1.6], [b for b in r if b.recup_sec > usual * 1.6 and b.recup_sec > usual + 30]
    txt = f"récup {round(mean(b.recup_km for b in short) * 1000 / 50) * 50:.0f} m en {_mn(mean(b.recup_sec for b in short))}"
    return txt + (f", {_mn(mean(b.recup_sec for b in long_))} entre les séries" if long_ else "")


# ---------- kilomètres et passages ----------

@dataclass
class Km:
    nom: str
    km: float
    sec: float
    hr: float | None
    cad: float | None
    dplus: float
    ajustee: float | None            # allure ramenée au plat

    @property
    def allure(self) -> float:
        return self.sec / 60 / self.km


def _cout(p: float) -> float:
    """Coût de la course selon la pente, par rapport au plat (Minetti, 2002)."""
    p = max(-0.35, min(0.35, p))
    return (155.4 * p ** 5 - 30.4 * p ** 4 - 43.3 * p ** 3 + 46.3 * p ** 2 + 19.5 * p + 3.6) / 3.6


def _at(x: list[float], y: list[float], v: float) -> float:
    """Interpolation de y en x = v (x croissant)."""
    lo, hi = 0, len(x) - 1
    if v <= x[0]:
        return y[0]
    if v >= x[-1]:
        return y[-1]
    while hi - lo > 1:
        m = (lo + hi) // 2
        lo, hi = (m, hi) if x[m] <= v else (lo, m)
    return y[lo] + (y[hi] - y[lo]) * (v - x[lo]) / (x[hi] - x[lo]) if x[hi] > x[lo] else y[lo]


def kilometres(c: Courbe, bornes: tuple[float, float] | None = None) -> list[Km]:
    """Découpe en kilomètres. bornes : distances de début et de fin, en mètres."""
    a, b = bornes or (c.d[0], c.d[-1])
    alt = c.alt if all(x is not None for x in c.alt) else None
    out, start, n = [], a, 1
    while b - start > 80:
        end = min(start + 1000, b)
        t0, t1 = _at(c.d, c.t, start), _at(c.d, c.t, end)
        if t1 <= t0:
            break
        up, cost, steps = 0.0, 0.0, 0
        if alt:
            x = start
            while x < end - 1:
                y = min(x + 100, end)
                dz = _at(c.d, alt, y) - _at(c.d, alt, x)
                up += max(dz, 0)
                cost += _cout(dz / max(y - x, 30)) * (y - x)
                steps, x = steps + 1, y
        km = (end - start) / 1000
        pace = (t1 - t0) / 60 / km
        out.append(Km(str(n) if km > 0.99 else f"{km:.2f}".replace(".", ","), km, t1 - t0, c.moyenne("hr", t0, t1), c.moyenne("cad", t0, t1),
                      up, pace / (cost / (end - start)) if cost else None))
        start, n = end, n + 1
    return out


def passages(c: Courbe) -> list[tuple[str, float, float]]:
    """(distance, secondes, instant de départ) des meilleurs passages, sans chevaucher deux activités."""
    out = []
    ends = c.parts[1:] + [float("inf")]
    for nom, dist in (("200 m", 200), ("400 m", 400), ("1 km", 1000), ("2 km", 2000), ("5 km", 5000), ("10 km", 10000)):
        best = None
        for p0, p1 in zip(c.parts, ends):
            idx = [i for i, t in enumerate(c.t) if p0 <= t < p1]
            if len(idx) < 5:
                continue
            d, t = [c.d[i] for i in idx], [c.t[i] for i in idx]
            for k in range(len(d)):
                if d[k] + dist > d[-1]:
                    break
                sec = _at(d, t, d[k] + dist) - t[k]
                if sec > 0 and (best is None or sec < best[0]):
                    best = (sec, t[k])
        if best:
            out.append((nom, *best))
    return out


def allures(c: Courbe, vdot: float) -> list[tuple[str, str, float]]:
    """Temps passé à chaque allure, d'après ton niveau."""
    lim = [60 / tq.allure(vdot, x) for x in (0.72, 0.84, 0.93, 1.03)]
    noms = ["Marche ou arrêt", "Footing", "Allure soutenue", "Seuil", "VMA longue", "VMA courte"]
    bords = [7.0, *lim]
    tps = [0.0] * 6
    for i in range(len(c.t) - 1):
        if c.v[i] is not None:
            tps[sum(c.v[i] >= b for b in bords)] += (c.t[i + 1] - c.t[i]) / 60
    txt = ["moins de 7 km/h"] + [f"{_fr(a)} à {_fr(b)} km/h" for a, b in zip(bords, bords[1:])] + [f"plus de {_fr(bords[-1])} km/h"]
    return list(zip(noms, txt, tps))


# ---------- analyse ----------

@dataclass
class Debrief:
    s: DoneSession
    titre: str
    sous_titre: str
    courbe: Courbe | None
    reps: list[Bloc]
    kms: list[Km]
    meilleurs: list[tuple[str, float, float]]
    zones: list[tuple[str, int | None, int | None, float]]      # (nom, de, à, minutes)
    chiffres: list[tuple[str, str, str, str]]                   # (nom, valeur, unité, précision)
    verdict: str
    bien: list[str]
    mieux: list[str]
    suite: list[str]
    comparables: list[tuple[date, str, float, float | None, bool]]   # (jour, séance, allure, cardio, celle-ci ?)
    prevu: PlannedSession | None
    meteo: str
    rpe: int | None
    feeling: str | None
    allures: list[tuple[str, str, float]]                       # (allure, repère, minutes)


def _effort_nom(part: float) -> tuple[str, str]:
    """Part du niveau (VDOT) → (nom de l'allure, ce qu'elle travaille)."""
    for lim, nom, but in ((0.72, "footing", "l'endurance de base"), (0.84, "allure soutenue", "l'endurance active"),
                          (0.93, "seuil", "ta capacité à tenir vite longtemps"), (1.03, "VMA longue", "ta consommation maximale d'oxygène")):
        if part < lim:
            return nom, but
    return "VMA courte", "ta vitesse et ta foulée"


def _fr(v: float, d: int = 1) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def _rep_tours(conn, s: DoneSession, c: Courbe | None) -> list[Bloc]:
    """Répétitions de l'activité du groupe qui en contient le plus."""
    best, t0 = [], 0.0
    acts = {a.id: a for a in storage.get_activities(conn, s.day, s.day)}
    for i in s.activity_ids:
        r = repetitions(bilan.laps(conn, [i]), t0, c)
        best = r if len(r) > len(best) else best
        t0 += acts[i].duration_s if i in acts else 0
    return best


def _principale(s: DoneSession, acts: list) -> tuple[DoneSession, tuple[float, float] | None]:
    """Échauffement et effort enregistrés à part : on juge l'effort, pas la moyenne des deux.
    Renvoie (séance à juger, distances de début et de fin)."""
    ok = [a for a in acts if a.distance_m >= 2000 and a.duration_s >= 600]
    if len(acts) < 2 or not ok:
        return s, None
    best = max(ok, key=lambda a: a.distance_m / a.duration_s)
    rest = [a for a in acts if a.id != best.id and a.duration_s]
    v = sum(a.distance_m for a in rest) / sum(a.duration_s for a in rest)
    if best.distance_m / best.duration_s < v * 1.1:
        return s, None
    d0 = sum(a.distance_m for a in acts if a.start < best.start)
    return replace(s, duration_min=best.duration_s / 60, distance_km=best.distance_m / 1000, dplus_m=best.dplus_m or 0, activity_ids=[best.id],
                   hr_zone_min=tuple(x / 60 for x in best.hr_zone_s)), (d0, d0 + best.distance_m)


def _comparables(conn, s: DoneSession, reps: list[Bloc], hr: float | None) -> list[tuple[date, str, float, float | None, bool]]:
    past = [x for x in storage.get_done_sessions(conn, s.day - timedelta(days=180), s.day) if x.sport == "course" and x.start < s.start]
    out = []
    for x in reversed(past):
        if reps:
            r = _rep_tours(conn, x, None)
            if r and 0.7 <= mean(b.km for b in r) / mean(b.km for b in reps) <= 1.4:
                h = [b.hr for b in r if b.hr]
                out.append((x.day, structure(r), sum(b.sec for b in r) / 60 / sum(b.km for b in r), mean(h) if h else None, False))
        elif s.distance_km and x.distance_km and 0.75 <= x.distance_km / s.distance_km <= 1.3 and \
                abs(x.dplus_m / x.distance_km - s.dplus_m / s.distance_km) < 10 and \
                (not hr or not (h := bilan._mean_hr(conn, x)) or abs(h - hr) <= 14) and not _rep_tours(conn, x, None):
            out.append((x.day, f"{_fr(x.distance_km)} km", x.duration_min / x.distance_km, bilan._mean_hr(conn, x), False))
        if len(out) == 5:
            break
    if not out:
        return []
    me = ((s.day, structure(reps), sum(b.sec for b in reps) / 60 / sum(b.km for b in reps), mean([b.hr for b in reps if b.hr] or [0]) or None, True)
          if reps else (s.day, f"{_fr(s.distance_km)} km", s.duration_min / s.distance_km, hr, True))
    return [me, *out]


def analyse(conn, s: DoneSession, today: date) -> Debrief:
    c = courbe(conn, s.activity_ids)
    reps = _rep_tours(conn, s, c)
    p = bilan.planned_for(conn, s)
    acts = [a for a in storage.get_activities(conn, s.day, s.day) if a.id in s.activity_ids]
    main = max(acts, key=lambda a: a.duration_s)
    inf = infos(conn, s.activity_ids)
    info = inf.get(main.id) or {}
    meta = journal.get_meta(conn, s.group_id)
    rpe = (meta.rpe if meta else None) or (round(info["rpe"] / 10) if info.get("rpe") else None)
    feeling = (meta.feeling if meta else None) or (FEEL.get(info.get("feel")) if info.get("feel") is not None else None)
    niv = tq.niveau(conn, s.day)
    fmax, repos = tq.fc_max(conn, today), tq.fc_repos(conn, today)
    hr = bilan._mean_hr(conn, s)
    hr_max = max((a.max_hr for a in acts if a.max_hr), default=None)
    pace = s.duration_min / s.distance_km if s.distance_km else 0
    hilly = s.distance_km > 0 and s.dplus_m / s.distance_km >= 15
    f, bornes = (s, None) if reps else _principale(s, acts)     # f : ce qu'on juge
    kms = kilometres(c, bornes) if c and not reps else []
    fhr = bilan._mean_hr(conn, f)
    tech = {t.id: t for t in tq.of(conn, s.activity_ids)}
    race = bool(p and p.kind == "course") or any(x.jour == s.day for x in courses.liste(conn))

    # --- titre
    flat_pace = sum(k.ajustee * k.km for k in kms) / sum(k.km for k in kms) if kms and all(k.ajustee for k in kms) else \
        f.duration_min / f.distance_km if f.distance_km else 0
    part = tq._vo2(1000 / flat_pace) / niv.vdot if niv and flat_pace else None
    if race:
        titre = "Course"
    elif reps:
        titre = f"Fractionné {structure(reps)}"
    elif hilly:
        titre = "Sortie vallonnée"
    elif s.duration_min >= 90:
        titre = "Sortie longue"
    elif part:
        pct = fhr / fmax if fhr and fmax else 0
        titre = f"Effort à fond, {_fr(f.distance_km)} km" if pct >= 0.9 and f.duration_min >= 12 else \
            "Footing appuyé" if _effort_nom(part)[0] == "footing" and pct >= 0.8 else \
            {"footing": "Footing", "allure soutenue": "Sortie soutenue"}.get(_effort_nom(part)[0], "Sortie rapide")
    else:
        titre = "Sortie"
    m = info.get("meteo") or {}
    meteo = ", ".join(x for x in (m.get("ciel"), f"{m['temp']} °C" if m else "", f"vent {m['vent']} km/h" if m.get("vent") else "") if x)

    # --- chiffres clés
    z = s.hr_zone_min
    high = z[3] + z[4]
    cads = [(t.cadence, a.duration_s) for a in acts if (t := tech.get(a.id)) and t.cadence]
    strides = [(t.foulee_cm, a.duration_s) for a in acts if (t := tech.get(a.id)) and t.foulee_cm]
    w = lambda v: sum(x * y for x, y in v) / sum(y for _, y in v)  # noqa: E731
    elapsed = sum((i.get("elapsed") or 0) for i in inf.values())
    top = c.extreme("v", 0, 1e9) if c else None
    ch = [("Durée", _hms(s.duration_min * 60), "", f"et {_mn(elapsed - s.duration_min * 60)} à l'arrêt" if elapsed - s.duration_min * 60 > 45 else ""),
          ("Distance", _fr(s.distance_km, 2), "km", f"{s.dplus_m:.0f} m de montée" if s.dplus_m else "")]
    if reps or f is not s:
        fp = sum(b.sec for b in reps) / 60 / sum(b.km for b in reps) if reps else f.duration_min / f.distance_km
        ch.append(("Allure des répétitions" if reps else "Allure de l'effort", allure(fp), "/km", f"{_fr(60 / fp)} km/h. Séance entière : {allure(pace)}"))
    elif pace:
        ch.append(("Allure moyenne", allure(pace), "/km", f"{_fr(60 / pace)} km/h"))
    if top:
        ch.append(("Vitesse max", _fr(top), "km/h", f"soit {allure(60 / top)}/km"))
    if hr:
        ch.append(("Cardio moyen", f"{hr:.0f}", "bpm", f"{hr / fmax * 100:.0f} % de ton max" if fmax else ""))
    if hr_max:
        ch.append(("Cardio max", f"{hr_max:.0f}", "bpm", f"{hr_max / fmax * 100:.0f} % de ton max" if fmax else ""))
    if cads:
        ch.append(("Cadence", f"{w(cads):.0f}", "pas/min", f"foulée de {_fr(w(strides) / 100, 2)} m" if strides else ""))
    ch.append(("Charge", f"{load.session_load(s):.0f}", "", _charge_note(conn, s)))

    # --- zones : bornes de la montre
    low = info.get("zones") or []
    noms = ["Très facile", "Facile", "Soutenu", "Seuil", "Maximal"]
    zones = [(noms[i], low[i] if len(low) == 5 else None, (low[i + 1] - 1 if i < 4 else None) if len(low) == 5 else None, z[i]) for i in range(5)]

    bien, mieux, suite = [], [], []
    if reps:
        verdict = _comment_reps(reps, niv, fmax, bien, mieux, rpe)
    else:
        verdict = _comment_continu(conn, f, p, kms, part, fhr, fmax, hilly, race, flat_pace, bien, mieux)
        if f is not s:
            bien.append(f"Échauffement à part : {_fr(s.distance_km - f.distance_km)} km. L'analyse porte sur l'effort lui-même.")
    if reps and c and len(c.parts) > 1 and reps[0].debut >= c.parts[1] - 1:
        h = c.moyenne("hr", 0, c.parts[1])
        bien.append(f"Échauffement de {c.parts[1] / 60:.0f} min avant d'accélérer" + (f", à {h:.0f} battements." if h else "."))
    elif reps and reps[0].debut < 480:
        mieux.append("La montre ne montre presque pas d'échauffement. Garde au moins 15 min faciles avant d'aller vite : c'est la meilleure "
                     "protection des ischios et des mollets.")
    if rpe and not race:
        if rpe <= 4 and feeling in ("Difficile", "Épuisé"):
            mieux.append(f"Tu as noté un effort de {rpe}/10, mais un ressenti « {feeling} ». Si les jambes étaient lourdes ou la tête fatiguée, dis-le dans le "
                         "commentaire : ça compte pour la suite. Si c'est une erreur de saisie, corrige-la.")
        elif rpe <= 4 and high >= 20:
            bien.append(f"Tu as noté {rpe}/10 alors que tu as passé {high:.0f} min en zones hautes : ton ressenti est bon pour cette intensité.")
        elif rpe >= 8 and high < 15:
            mieux.append(f"Tu as noté {rpe}/10 pour une séance courte en intensité ({high:.0f} min en zones hautes). Surveille ta fatigue et ton sommeil.")
    if m.get("temp", 10) >= 24:
        bien.append(f"Il faisait {m['temp']} °C : quelques battements de plus et quelques secondes de moins au kilomètre sont normaux.")
    if p:
        ratio = s.duration_min / p.duration_min if p.duration_min else 1
        if ratio > 1.3:
            mieux.append(f"Tu as couru {s.duration_min:.0f} min au lieu de {p.duration_min} prévues. Reste proche du plan.")
        elif ratio < 0.75:
            mieux.append(f"Tu as couru {s.duration_min:.0f} min au lieu de {p.duration_min} prévues. Ne cherche pas à les rattraper.")
    _suite(conn, s, high, race, today, suite)
    return Debrief(s, titre, recups(reps) if reps else "", c, reps, kms, passages(c) if c else [], zones, ch, verdict, bien, mieux, suite,
                   _comparables(conn, f, reps, fhr), p, meteo, rpe, feeling, allures(c, niv.vdot) if c and niv else [])


def _hms(sec: float) -> str:
    return tq.mmss(sec)


def _charge_note(conn, s: DoneSession) -> str:
    past = [load.session_load(x) for x in storage.get_done_sessions(conn, s.day - timedelta(days=42), s.day - timedelta(days=1)) if x.sport == "course"]
    if len(past) < 5:
        return ""
    me, usual = load.session_load(s), median(past)
    return f"{me / usual:.1f} fois ta sortie habituelle".replace(".", ",") if me > usual * 1.15 else "moins que ta sortie habituelle" if me < usual * 0.85 \
        else "comme ta sortie habituelle"


def _comment_reps(reps: list[Bloc], niv, fmax, bien: list[str], mieux: list[str], rpe) -> str:
    pace = sum(b.sec for b in reps) / 60 / sum(b.km for b in reps)
    hr = [b.hr for b in reps if b.hr]
    verdict = f"{structure(reps)} à {allure(pace)}/km de moyenne, soit {_fr(60 / pace)} km/h."
    if niv:
        nom, but = _effort_nom(tq._vo2(1000 / pace) / niv.vdot)
        verdict += f" C'est ton allure « {nom} » : elle travaille {but}."
    meme_km = _cv([b.km for b in reps]) < 4                  # même distance : le chrono est plus sûr que le GPS
    same = meme_km or _cv([b.sec for b in reps]) < 4
    paces = [b.sec for b in reps] if meme_km else [b.allure for b in reps]
    gap = (max(paces) - min(paces)) * 60
    lim = f"de {_mn(min(paces))} à {_mn(max(paces))}" if meme_km else f"{gap:.0f} s/km d'écart entre la plus rapide et la plus lente"
    if same:
        if _cv(paces) < 1.6:
            bien.append(f"Régularité remarquable sur {len(reps)} répétitions : {lim}.")
        elif _cv(paces) < 3:
            bien.append(f"Bonne régularité : {lim}.")
        elif mean(paces[-2:]) < mean(paces[:2]):
            bien.append("Séance en progression" + (f" : de {_mn(max(paces))} à {_mn(min(paces))}." if meme_km else f" : {lim}."))
        else:
            mieux.append(f"Temps irréguliers : {lim}. Choisis une allure que tu peux tenir jusqu'à la dernière.")
        k = max(1, len(reps) // 3)
        fade = (mean(paces[-k:]) / mean(paces[:k]) - 1) * 100
        if fade > 2.5:
            mieux.append(f"Tu as ralenti de {fade:.0f} % entre le début et la fin. Pars {max(3, round(fade / 2 * pace * 0.6)):.0f} s/km plus lentement la "
                         "prochaine fois : finir fort fait plus progresser que partir vite.")
        elif fade < -1.5 and _cv(paces) < 3:
            bien.append(f"Tu as accéléré de {-fade:.0f} % sur la fin. C'est la bonne façon de gérer une séance.")
        elif abs(fade) <= 2.5 and _cv(paces) < 3:
            bien.append("Aucune baisse sur la fin : l'allure était bien choisie.")
    if len(hr) >= 3:
        txt = f"Cardio moyen de {mean(hr):.0f} pendant les répétitions" + (f", {mean(hr) / fmax * 100:.0f} % de ton max." if fmax else ".")
        bien.append(txt)
    drop = [b.chute for b in reps if b.chute is not None]
    if len(drop) >= 3:
        d = mean(drop)
        if d >= 20:
            bien.append(f"Bonne récupération : ton cardio perd {d:.0f} battements dans la minute qui suit chaque répétition.")
        elif d < 10:
            bien.append(f"Ton cardio ne perd que {d:.0f} battements dans la minute qui suit chaque répétition : tes récups trottinées sont actives, donc "
                        "le cœur travaille presque en continu.")
            rec = [b for b in reps if b.recup_sec and b.recup_km]
            if rec and fmax and hr and mean(hr) / fmax >= 0.92:
                mieux.append("Le cardio est très haut et redescend peu. Trottine plus lentement entre les répétitions si le but est d'aller vite.")
    cad = [b.cad for b in reps if b.cad]
    if len(cad) >= 4:
        k = max(1, len(cad) // 3)
        diff = mean(cad[-k:]) - mean(cad[:k])
        bien.append(f"Cadence de {mean(cad):.0f} pas/min sur les répétitions" + (", stable jusqu'au bout." if abs(diff) < 3 else
                    f", en hausse de {diff:.0f} sur la fin." if diff > 0 else f", en baisse de {-diff:.0f} sur la fin : signe de fatigue des jambes."))
    return verdict


def _comment_continu(conn, s, p, kms, part, hr, fmax, hilly, race, flat_pace, bien, mieux) -> str:
    pace = s.duration_min / s.distance_km if s.distance_km else 0
    z = s.hr_zone_min
    tot = sum(z)
    verdict = f"{_fr(s.distance_km)} km à {allure(pace)}/km" + (f", cardio moyen {hr:.0f}" if hr else "") + "."
    if hilly and flat_pace and kms:
        verdict += f" Ramenée au plat, ton allure vaut {allure(flat_pace)}/km."
    if part:
        nom, but = _effort_nom(part)
        if hr and fmax and hr / fmax >= 0.9 and s.duration_min >= 12:
            verdict += f" À {hr / fmax * 100:.0f} % de ton cardio max pendant {s.duration_min:.0f} min, c'est un effort de course."
            race = True
        elif nom == "footing" and hr and fmax and hr / fmax >= 0.8:
            verdict += " L'allure est celle d'un footing, mais ton corps a travaillé plus dur que ça."
        else:
            verdict += f" Cette allure correspond à ton « {nom} » : elle travaille {but}."
    pct = hr / fmax if hr and fmax else None
    if part and pct and not race:
        if part < 0.72 and pct >= 0.80:
            mieux.append(f"Cardio à {pct * 100:.0f} % de ton max pour un footing : fatigue, chaleur ou départ trop vif. Ralentis jusqu'à pouvoir parler.")
        elif part < 0.72:
            bien.append("Allure et cardio d'endurance : c'est ce type de sortie qui construit ton fond.")
        elif not p or p.intensity == "facile":
            mieux.append("C'était plus rapide qu'un footing. À faire exprès de temps en temps, pas à chaque sortie : le facile doit rester facile.")
    if tot > 5 and p and p.intensity == "facile" and sum(z[2:]) / tot > 0.4:
        mieux.append(f"Séance prévue facile, mais {sum(z[2:]) / tot * 100:.0f} % du temps en zone 3 ou plus.")
    full = [k for k in kms if k.km > 0.99]
    if len(full) >= 4:
        val = [(k.ajustee if hilly and k.ajustee else k.allure) for k in full]
        h = len(val) // 2
        diff = (mean(val[h:]) - mean(val[:h])) * 60
        avg = mean(val)
        fast_start = race and full[0].allure < mean(k.allure for k in full[1:]) * 0.95
        if fast_start:
            mieux.append(f"Départ trop rapide : premier kilomètre en {allure(full[0].allure)}, puis {allure(mean(k.allure for k in full[1:]))} de moyenne. "
                         f"Vise {allure(avg * 0.99)} à {allure(avg * 1.02)} au premier kilomètre : tu perdras moins sur la fin.")
        if race and kms[-1].km > 0.25 and kms[-1].allure < avg * 0.97:
            bien.append(f"Bonne fin de course : {allure(kms[-1].allure)}/km sur les derniers {kms[-1].km * 1000:.0f} m.")
        if fast_start:
            pass
        elif diff < -3:
            bien.append(f"Deuxième moitié plus rapide de {-diff:.0f} s/km : bonne gestion.")
        elif diff > 8:
            mieux.append(f"Deuxième moitié plus lente de {diff:.0f} s/km. Pars plus doucement.")
        else:
            bien.append("Allure égale entre la première et la deuxième moitié.")
        best = min(full, key=lambda k: k.allure)
        bien.append(f"Kilomètre le plus rapide : le {best.nom}, en {allure(best.allure)}.")
    d = bilan.drift([Tour(k.km, k.sec, k.hr, k.dplus) for k in kms])
    if d is not None:
        if d < 5:
            bien.append(f"Cardio stable : {max(d, 0):.0f} % de dérive seulement entre les deux moitiés. Ton endurance tient bien sur cette durée.")
        elif d > 8:
            mieux.append(f"Le cardio a dérivé de {d:.0f} % : même allure, cœur plus rapide. Bois dès le début et pars plus lentement.")
    e = bilan.efficiency(conn, s)
    if e is not None and abs(e) >= 3 and not race and s.distance_km >= 4:
        (bien if e > 0 else mieux).append(f"À cardio égal, tu vas {abs(e):.0f} % plus {'vite' if e > 0 else 'lentement'} que sur tes sorties des 8 dernières "
                                          "semaines" + ("." if e > 0 else ". À surveiller seulement si ça se répète."))
    if hilly:
        bien.append(f"Tu as grimpé {s.dplus_m / s.duration_min * 60:.0f} m par heure en moyenne, descentes comprises.")
    return verdict


def _suite(conn, s: DoneSession, high: float, race: bool, today: date, suite: list[str]) -> None:
    if race or high >= 25:
        suite.append(f"Grosse dose d'intensité ({high:.0f} min en zones 4 et 5). Laisse 48 h avant la prochaine séance dure : footing lent ou repos d'ici là.")
    elif high >= 10:
        suite.append(f"{high:.0f} min en zones 4 et 5 : demain, reste facile.")
    else:
        suite.append("Séance peu fatigante : tu peux enchaîner normalement demain si les jambes sont bonnes.")
    if high >= 10 or s.duration_min >= 75:
        suite.append("Ce soir : des glucides et des protéines dans les 2 heures, de l'eau, et une bonne nuit." if s.day == today else
                     "Après ce genre de séance : des glucides et des protéines dans les 2 heures, de l'eau, et une bonne nuit.")
    if s.day >= today - timedelta(days=2):
        nxt = next((x for x in storage.get_planned(conn, max(today, s.day + timedelta(days=1)), s.day + timedelta(days=7)) if x.status == "prevue"), None)
        if nxt:
            jour = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"][nxt.day.weekday()]
            suite.append(f"Prochaine séance prévue : {nxt.title}, {jour} {nxt.day:%d/%m}."
                         + (" Elle est dure : si tu sens encore la fatigue, dis « cuit » sur l'accueil." if nxt.intensity in HARD and high >= 10
                            and (nxt.day - s.day).days <= 2 else ""))


def sorties(conn, today: date, days: int = 180) -> list[DoneSession]:
    """De la plus récente à la plus ancienne."""
    return [s for s in reversed(storage.get_done_sessions(conn, today - timedelta(days=days), today)) if s.sport == "course"]


def texte(d: Debrief) -> str:
    """Version texte pour le coach."""
    out = [f"{d.titre} {d.sous_titre}".strip(), d.verdict, *(f"+ {x}" for x in d.bien), *(f"! {x}" for x in d.mieux)]
    out += [f"  rép. {i + 1} (série {b.serie}) : {b.km * 1000:.0f} m en {_mn(b.sec)} · {allure(b.allure)}/km · FC {b.hr or 0:.0f} max {b.hr_max or 0:.0f}"
            for i, b in enumerate(d.reps)]
    out += [f"  km {k.nom} : {allure(k.allure)}/km · FC {k.hr or 0:.0f} · +{k.dplus:.0f} m" for k in d.kms]
    return "\n".join(out)
