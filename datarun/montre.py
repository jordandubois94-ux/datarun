"""Envoyer une séance de course choisie sur la montre Garmin, et la retirer.

La séance est créée dans le compte Garmin puis posée à sa date dans le calendrier : la montre la récupère à la synchro suivante.
On ne retire que ce que l'appli a envoyé (table « montre ») : les séances créées ailleurs ne sont jamais touchées.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime

from datarun import storage, technique as tq
from datarun.models import RUNNING_KINDS, PlannedSession

UNITES = {"s": "secondes", "min": "minutes", "m": "mètres", "tour": "bouton « tour »"}
CIBLES = {"aucune": "Aucune", "allure": "Allure", "cardio": "Cardio"}
SPORT = {"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1}
MAX_ETAPES = 50


@dataclass
class Seance:
    nom: str
    echauff: float = 0               # minutes ; 0 = pas d'échauffement
    retour: float = 0
    fractionne: bool = False
    duree: float = 45                # sortie continue, minutes
    reps: int = 6
    effort: float = 1
    effort_u: str = "min"
    recup: float = 1
    recup_u: str = "min"
    series: int = 1
    entre: float = 2                 # minutes entre les séries
    cible: str = "aucune"
    bas: float | None = None         # allure : la plus rapide (s/km) ; cardio : le minimum
    haut: float | None = None        # allure : la plus lente (s/km) ; cardio : le maximum
    note: str = ""


def mmss(sec: float) -> str:
    s = int(round(sec))
    return f"{s // 60}'{s % 60:02d}"


def sec_km(text: str) -> float | None:
    """« 4'05 », « 4:05 », « 4.05 » → 245 secondes."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*['’:.hm]\s*([0-5]?\d)?\s*(?:/km)?\s*", text or "")
    return int(m[1]) * 60 + int(m[2] or 0) if m else None


# ---------- comprendre un texte ----------

_NB = r"(\d+(?:[.,]\d+)?)"


def _quantite(txt: str) -> tuple[float, str] | None:
    """« 600 m », « 1,5 km », « 45" », « 4' », « 1'30 », « 2 min » → (valeur, unité)."""
    t = txt.strip().lower().replace("’", "'").replace("”", '"').replace("″", '"').replace("′", "'").replace("''", '"')
    if m := re.match(r"(\d+)'\s*(\d{2})\b", t):
        return int(m[1]) * 60 + int(m[2]), "s"
    if m := re.match(rf"{_NB}\s*(?:'|min|mn)", t):
        return float(m[1].replace(",", ".")), "min"
    if m := re.match(rf'{_NB}\s*(?:"|s\b|sec)', t):
        return float(m[1].replace(",", ".")), "s"
    if m := re.match(rf"{_NB}\s*km\b", t):
        return float(m[1].replace(",", ".")) * 1000, "m"
    if m := re.match(rf"{_NB}\s*(m\b|m[èe]tres?)?", t):
        v = float(m[1].replace(",", "."))
        return (v, "m") if m[2] or v >= 100 else None
    return None


def comprendre(txt: str, base: Seance) -> Seance | None:
    """Lit « 20' échauffement, 2 x 5 x 600 m, récup 200 m, 2'40 entre les séries, allure 4'00 ». None si aucune répétition."""
    t = (txt or "").lower().replace("×", "x").replace("*", "x").replace("’", "'")
    t = t.replace("''", '"')
    m = re.search(r"(?:(\d+)\s*x\s*\(?\s*)?(\d+)\s*x\s*(\d+(?:[.,]\d+)?\s*(?:'\s*\d{0,2}|\"|km\b|min|mn|sec|s\b|m\b|m[èe]tres?)?)", t)
    q = _quantite(m[3]) if m else None
    if not q or not 1 <= int(m[2]) <= 40 or not 1 <= int(m[1] or 1) <= 10:
        return None
    s = replace(base, fractionne=True, series=int(m[1] or 1), reps=int(m[2]), effort=q[0], effort_u=q[1])
    if w := re.search(r"(\d+)\s*(?:'|min)?\s*(?:d'|de )?\s*[ée]chauf", t) or re.search(r"[ée]chauf\w*\s*(?:de\s*)?(\d+)", t):
        s.echauff = float(w[1])
    if w := re.search(r"(\d+)\s*(?:'|min)?\s*(?:de )?retour au calme", t) or re.search(r"retour au calme\s*(?:de\s*)?(\d+)", t):
        s.retour = float(w[1])
    rest = t[m.end():]
    if w := re.search(rf"({_NB}[^,;·]*?)\s*entre", rest):
        e = _quantite(w[1])
        if e and e[1] != "m":
            s.entre = e[0] if e[1] == "min" else round(e[0] / 60, 2)
            rest = rest[:w.start()] + rest[w.end():]
    if w := re.search(r"(?:r[ée]cup\w*|\br)\s*[:=]?\s*(?:de\s*)?(\d[^,;·]*)", rest):
        r = _quantite(w[1])
        if r:
            s.recup, s.recup_u = r
    elif re.search(r"r[ée]cup\w*\s+(?:en\s+)?(?:la\s+)?descente", rest):
        s.recup, s.recup_u = 0, "tour"
    if w := re.search(r"(?:allure|[àa]|en)\s*(\d{1,2}\s*['’:]\s*\d{2})", rest):
        p = sec_km(w[1])
        if p and 150 <= p <= 600:
            s.cible, s.bas, s.haut = "allure", p - 4, p + 4
    return s


def proposer(conn, p: PlannedSession, today: date) -> Seance:
    """Séance prête à envoyer, d'après le contenu prévu. L'athlète peut tout changer avant l'envoi."""
    zones = tq.fc_zones(conn, today)
    niv = tq.niveau(conn, today)
    s = Seance(p.title[:60], duree=p.duration_min, note=p.description[:400])
    r = comprendre(p.description, replace(s, echauff=15, retour=10))
    if r:
        if p.kind in ("seuil_montee",) and zones:
            r.cible, r.bas, r.haut = "cardio", zones[3][1], zones[3][2]
        elif r.cible == "aucune" and p.kind != "cotes" and niv and r.effort_u != "tour":
            sec = r.effort * 60 if r.effort_u == "min" else r.effort if r.effort_u == "s" else r.effort / 1000 * 240
            a, b = (0.86, 0.89) if sec >= 300 else (0.95, 1.0) if sec >= 90 else (1.03, 1.12)
            r.cible, r.haut, r.bas = "allure", round(tq.allure(niv.vdot, a) * 60), round(tq.allure(niv.vdot, b) * 60)
        return r
    if p.intensity in ("facile", "modere") and p.kind != "club" and zones:
        s.cible, s.bas, s.haut = "cardio", zones[0][1] - 15, zones[1 if p.intensity == "facile" else 2][2]
    return s


# ---------- vérifier, décrire, traduire pour Garmin ----------

def check(s: Seance) -> list[str]:
    if not s.nom.strip():
        return ["Donne un nom à la séance."]
    if not (0 <= s.echauff <= 120 and 0 <= s.retour <= 120):
        return ["L'échauffement et le retour au calme vont de 0 à 120 min."]
    if not s.fractionne:
        if not 3 <= s.duree <= 900:
            return ["La durée va de 3 min à 15 h."]
    else:
        if s.effort_u not in UNITES or s.recup_u not in UNITES:
            return ["Unité inconnue."]
        if not (1 <= s.reps <= 40 and 1 <= s.series <= 10):
            return ["Entre 1 et 40 répétitions, et 1 à 10 séries."]
        for nom, v, u in (("L'effort", s.effort, s.effort_u), ("La récup", s.recup, s.recup_u)):
            lo, hi = {"s": (5, 7200), "min": (0.1, 120), "m": (20, 42000), "tour": (-1, 1e9)}[u]
            if not lo <= (v or 0) <= hi:
                return [f"{nom} : vérifie la valeur et l'unité."]
        if s.series > 1 and not 0.1 <= s.entre <= 60:
            return ["La pause entre les séries va de 6 s à 60 min."]
        if len(etapes(s)) > MAX_ETAPES:
            return ["Trop d'étapes pour la montre : réduis le nombre de séries."]
    if s.cible != "aucune":
        lo, hi = (120, 900) if s.cible == "allure" else (60, 230)
        if s.bas is None or s.haut is None or not lo <= s.bas <= hi or not lo <= s.haut <= hi:
            return ["Indique une cible réaliste, par exemple de 3'55 à 4'05." if s.cible == "allure" else "Indique une cible entre 60 et 230 battements."]
        if s.bas >= s.haut:
            return ["L'allure rapide doit être plus rapide que l'allure lente." if s.cible == "allure" else "Le minimum doit être sous le maximum."]
    return []


def _q(v: float, u: str) -> str:
    if u == "tour":
        return "jusqu'au bouton « tour »"
    if u == "m":
        return f"{v:.0f} m"
    sec = v * 60 if u == "min" else v
    return f"{sec:.0f} s" if sec < 60 else f"{sec / 60:.0f} min" if sec % 60 == 0 else mmss(sec)


def cible_txt(s: Seance) -> str:
    return "" if s.cible == "aucune" else f"de {mmss(s.bas)} à {mmss(s.haut)}/km" if s.cible == "allure" else f"entre {s.bas:.0f} et {s.haut:.0f} battements"


def resume(s: Seance) -> list[str]:
    out = [f"Échauffement : {s.echauff:g} min"] if s.echauff else []
    c = f", {cible_txt(s)}" if s.cible != "aucune" else ""
    if s.fractionne:
        out.append((f"{s.series} séries de " if s.series > 1 else "") + f"{s.reps} × {_q(s.effort, s.effort_u)}{c}")
        out.append(f"Récup : {_q(s.recup, s.recup_u)}" + (f", et {_q(s.entre, 'min')} entre les séries" if s.series > 1 else ""))
    else:
        out.append(f"Course : {s.duree:g} min{c}")
    return out + ([f"Retour au calme : {s.retour:g} min"] if s.retour else [])


_TYPE = {"warmup": 1, "cooldown": 2, "interval": 3, "recovery": 4}


def _etape(typ: str, v: float, u: str, s: Seance | None = None) -> dict:
    cond = {"tour": (1, "lap.button"), "m": (3, "distance")}.get(u, (2, "time"))
    e = {"type": "ExecutableStepDTO", "stepType": {"stepTypeId": _TYPE[typ], "stepTypeKey": typ, "displayOrder": _TYPE[typ]},
         "endCondition": {"conditionTypeId": cond[0], "conditionTypeKey": cond[1], "displayOrder": cond[0], "displayable": True},
         "targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1}}
    if u != "tour":
        e["endConditionValue"] = float(v * 60 if u == "min" else v)
    if s and s.cible == "allure":            # la montre attend des mètres par seconde
        e["targetType"] = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6}
        e["targetValueOne"], e["targetValueTwo"] = round(1000 / s.haut, 4), round(1000 / s.bas, 4)
    elif s and s.cible == "cardio":
        e["targetType"] = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone", "displayOrder": 4}
        e["targetValueOne"], e["targetValueTwo"] = float(s.bas), float(s.haut)
    return e


def etapes(s: Seance) -> list[dict]:
    out = [_etape("warmup", s.echauff, "min")] if s.echauff else []
    if not s.fractionne:
        out.append(_etape("interval", s.duree, "min", s))
    else:
        for k in range(s.series):
            # la dernière répétition est à part : sa récup est la pause entre les séries, ou le retour au calme
            if s.reps > 1:
                out.append({"type": "RepeatGroupDTO", "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
                            "numberOfIterations": s.reps - 1, "smartRepeat": False, "endConditionValue": float(s.reps - 1),
                            "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations", "displayOrder": 7, "displayable": False},
                            "workoutSteps": [_etape("interval", s.effort, s.effort_u, s), _etape("recovery", s.recup, s.recup_u)]})
            out.append(_etape("interval", s.effort, s.effort_u, s))
            if k < s.series - 1:
                out.append(_etape("recovery", s.entre, "min"))
    return out + ([_etape("cooldown", s.retour, "min")] if s.retour else [])


def _minutes(v: float, u: str) -> float:
    return {"min": v, "s": v / 60, "m": v / 1000 * 5}.get(u, 1.5)


def duree(s: Seance) -> float:
    if not s.fractionne:
        return s.echauff + s.duree + s.retour
    n = s.reps * s.series
    return s.echauff + s.retour + n * _minutes(s.effort, s.effort_u) + (n - s.series) * _minutes(s.recup, s.recup_u) + (s.series - 1) * s.entre


def payload(s: Seance) -> dict:
    steps, n, g = etapes(s), 0, 0
    for e in steps:
        n += 1
        e["stepOrder"] = n
        if e["type"] == "RepeatGroupDTO":
            g += 1
            e["childStepId"] = g
            for x in e["workoutSteps"]:
                n += 1
                x["stepOrder"], x["childStepId"] = n, g
    return {"workoutName": s.nom.strip()[:60], "description": s.note[:500] or None, "sportType": SPORT, "estimatedDurationInSecs": int(duree(s) * 60),
            "workoutSegments": [{"segmentOrder": 1, "sportType": SPORT, "workoutSteps": steps}]}


# ---------- envoi et retrait ----------

@dataclass
class Envoi:
    id: int
    planned_id: int | None
    nom: str
    jour: date
    workout_id: int
    schedule_id: int | None
    seance: Seance
    prevue: str                      # la séance du plan au moment de l'envoi


def _row(r) -> Envoi:
    return Envoi(r["id"], r["planned_id"], r["nom"], date.fromisoformat(r["jour"]), r["workout_id"], r["schedule_id"], Seance(**json.loads(r["data"])), r["prevue"])


def liste(conn) -> list[Envoi]:
    return [_row(r) for r in conn.execute("SELECT * FROM montre ORDER BY jour, id").fetchall()]


def envoi_de(conn, planned_id: int | None) -> Envoi | None:
    return next((e for e in liste(conn) if planned_id and e.planned_id == planned_id), None)


def _empreinte(p: PlannedSession | None) -> str:
    return json.dumps([p.day.isoformat(), p.title, p.duration_min, p.description, p.kind], ensure_ascii=False) if p else ""


def changee(conn, e: Envoi) -> bool:
    """La séance du plan a bougé depuis l'envoi (déplacée, modifiée, allégée, supprimée)."""
    return bool(e.planned_id) and _empreinte(storage.get_planned_by_id(conn, e.planned_id)) != e.prevue


def possible(p: PlannedSession, today: date) -> bool:
    return p.kind in RUNNING_KINDS and p.status == "prevue" and p.day >= today


def _absent(e: Exception) -> bool:
    return "404" in str(e) or "not found" in str(e).lower()


def envoyer(conn, client, s: Seance, jour: date, planned_id: int | None = None) -> Envoi:
    bad = check(s)
    if bad:
        raise ValueError(bad[0])
    old = envoi_de(conn, planned_id)
    wid = int(client.upload_workout(payload(s))["workoutId"])
    try:
        sch = client.schedule_workout(wid, jour.isoformat()) or {}
    except Exception:
        client.delete_workout(wid)           # pas de séance orpheline dans le compte Garmin
        raise
    sid = sch.get("workoutScheduleId") or sch.get("scheduleId") or sch.get("id")
    cur = conn.execute("INSERT INTO montre (planned_id, nom, jour, workout_id, schedule_id, data, prevue, envoye) VALUES (?,?,?,?,?,?,?,?)",
                       (planned_id, s.nom.strip()[:60], jour.isoformat(), wid, int(sid) if sid else None, json.dumps(asdict(s), ensure_ascii=False),
                        _empreinte(storage.get_planned_by_id(conn, planned_id)) if planned_id else "", datetime.now().isoformat(timespec="seconds")))
    conn.commit()
    if old:
        retirer(conn, client, old.id)
    return _row(conn.execute("SELECT * FROM montre WHERE id=?", (cur.lastrowid,)).fetchone())


def retirer(conn, client, envoi_id: int) -> None:
    """Retire du calendrier et du compte Garmin une séance envoyée par l'appli. Déjà effacée là-bas : on l'oublie ici aussi."""
    r = conn.execute("SELECT * FROM montre WHERE id=?", (envoi_id,)).fetchone()
    if not r:
        return
    for job, x in ((client.unschedule_workout, r["schedule_id"]), (client.delete_workout, r["workout_id"])):
        if x:
            try:
                job(x)
            except Exception as e:
                if not _absent(e):
                    raise
    conn.execute("DELETE FROM montre WHERE id=?", (envoi_id,))
    conn.commit()
