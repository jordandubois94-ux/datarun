"""Bilan de la semaine, écrit tout seul le dimanche à partir de 17 h, puis figé le lundi.

Il est publié avec les bilans du coach (page Coach). Le coach peut l'enrichir : c'est une base chiffrée, pas une opinion.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from datarun import courses, debrief, descente, forme, load, plan_engine as pe, sante, storage, volume
from datarun.config import N_WEEKS, RACE_DATE
from datarun.models import HARD, RUNNING_KINDS

HEURE = 17
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def _j(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def _h(minutes: float) -> str:
    m = int(round(minutes))
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


def titre(lundi: date) -> str:
    d = lundi + timedelta(days=6)
    a = f"{lundi.day}" + (f" {MOIS[lundi.month - 1]}" if lundi.month != d.month else "")
    return f"Bilan de la semaine du {a} au {d.day} {MOIS[d.month - 1]}"


def _md(t: str) -> str:
    return "".join("\\" + c if c in "\\`*_{}[]<>#|" else c for c in t)


def rediger(conn, lundi: date, today: date) -> str:
    fin, nxt = lundi + timedelta(days=6), lundi + timedelta(days=7)
    done = storage.get_done_sessions(conn, lundi, min(fin, today))
    runs = [s for s in done if s.sport == "course"]
    w = pe.week_of(lundi)
    in_plan = 1 <= w <= N_WEEKS
    plan = [p for p in storage.get_planned(conn, lundi, fin) if p.status != "remplacee"] if in_plan else []
    ok = [p for p in plan if p.status == "faite"]
    parties = [p for p in ok if volume.en_partie(p, next((s for s in done if s.group_id == p.done_group_id), None))]
    lines: list[str] = []

    # --- en bref
    mins, dp = sum(s.duration_min for s in runs), sum(s.dplus_m for s in runs)
    down = next((x.fait for x in descente.semaines(conn, min(fin, today), 0, 0)), 0.0)
    other = [s for s in done if s.sport != "course"]
    head = (f"{len(runs)} sortie{'s' if len(runs) > 1 else ''}, {_h(mins)}, {sum(s.distance_km for s in runs):.0f} km, {dp:.0f} m montés et {down:.0f} m descendus."
            if runs else "Pas de course à pied cette semaine.")
    if other:
        head += f" Plus {len(other)} autre{'s' if len(other) > 1 else ''} séance{'s' if len(other) > 1 else ''} ({_h(sum(s.duration_min for s in other))})."
    lines.append(f"**En bref.** {head}")
    if plan:
        past = [p for p in plan if p.day <= today]
        lines.append(f"**Le plan.** {len(ok)} séance{'s' if len(ok) > 1 else ''} faite{'s' if len(ok) > 1 else ''} sur {len(past)} prévues" + (f", dont {len(parties)} en partie" if parties else "") + "." + (
            "" if len(ok) == len(past) else " Ne rattrape pas celles qui manquent : on repart sur la semaine suivante."))

    # --- ce qui ressort
    wins, care = [], []
    if runs:
        best = max(runs, key=load.session_load)
        d = debrief.analyse(conn, best, today)
        lines.append(f"**Ta séance clé.** {_j(best.day).capitalize()} : {"" if d.reps else _md(d.titre) + ". "}{_md(d.verdict)}")
        wins += d.bien[:1]
        care += d.mieux[:1]
        z = [sum(s.hr_zone_min[i] for s in runs) for i in range(5)]
        if sum(z) > 60:
            hard = sum(z[3:]) / sum(z)
            if hard > 0.30:
                care.append(f"{hard * 100:.0f} % du temps en zones 4 et 5 : c'est beaucoup. Tes footings doivent être plus lents.")
            elif sum(z[:2]) / sum(z) >= 0.7:
                wins.append("Bonne part d'endurance facile : c'est elle qui construit ton fond.")
    _, _, ratio = load.load_ratio(load.daily_loads(storage.get_done_sessions(conn, min(fin, today) - timedelta(days=27), min(fin, today))), min(fin, today))
    if ratio and ratio > 1.3:
        care.append(f"Ta charge a monté vite (ratio {ratio:.2f}".replace(".", ",") + ", zone sûre jusqu'à 1,3). Semaine prochaine, rien en plus du plan.")
    nuits = [n for n in forme.nights(conn, lundi, min(fin, today)) if n.sleep_min]
    if len(nuits) >= 3:
        m = sum(n.sleep_min for n in nuits) / len(nuits)
        (wins if m >= 450 else care).append(f"Sommeil : {forme.hm(m)} par nuit en moyenne" + ("." if m >= 450 else ". Vise 8 h, c'est ton meilleur entraînement."))
    e = descente.etat(conn, min(fin, today))
    if e.alerte:
        care.append(e.alerte)
    for p in sante.list_pains(conn, active_only=True):
        care.append(f"Douleur en cours : {p.label}, {p.intensity}/10. Pas de séance dure dessus, et fais-toi examiner si elle dure.")
    if wins:
        lines.append("**Ce qui va bien**\n\n" + "\n".join(f"- {_md(x)}" for x in wins[:3]))
    if care:
        lines.append("**À surveiller**\n\n" + "\n".join(f"- {_md(x)}" for x in care[:4]))

    # --- la suite
    nw = pe.week_of(nxt)
    if 1 <= nw <= N_WEEKS:
        np_ = [p for p in storage.get_planned(conn, nxt, nxt + timedelta(days=6)) if p.status == "prevue"]
        t = volume.cible(conn, nw)
        typ = pe.WEEK_TYPES[nw - 1]
        sens = {"recup": "semaine de récupération : le repos fait partie du travail", "cross": "semaine de course : arrive frais", "affutage1": "début de l'affûtage",
                "affutage2": "affûtage : tu dois te sentir trop reposé", "course": "c'est la semaine du Grand Ballon"}.get(typ, "semaine de travail")
        txt = f"**Semaine prochaine** (n° {nw}, {sens}). Objectif : {f'{t.hours:.1f}'.replace('.', ',')} h de course et {t.dplus:.0f} m de montée."
        key = [p for p in np_ if p.intensity in HARD or p.kind == "sortie_longue"]
        lines.append(txt + ("\n\n" + "\n".join(f"- {_j(p.day).capitalize()} : {_md(p.title)}, {p.duration_min} min" for p in key) if key else ""))
        if sum(p.duration_min for p in np_ if p.kind in RUNNING_KINDS) / 60 > max(mins / 60, 2) * 1.5 and runs:
            lines.append("Elle est nettement plus grosse que cette semaine. Commence tous les footings très lentement, et coupe si une gêne apparaît.")
    c = courses.prochaine(conn, fin)
    if c and 0 < (c.jour - fin).days <= 14:
        lines.append(f"**Course en vue.** {_md(c.nom)}, {_j(c.jour)}.")
    lines.append(f"Le Grand Ballon est dans {(RACE_DATE - fin).days} jours.")
    return "\n\n".join(lines)


def _etat(conn, lundi: date) -> dict:
    return json.loads(storage.get_setting(conn, f"hebdo_{lundi.isoformat()}", "{}"))


def a_ecrire(conn, now: datetime) -> date | None:
    """Lundi de la semaine dont le bilan doit être écrit ou mis à jour maintenant."""
    d = now.date()
    lundi = d - timedelta(days=d.weekday())
    if d.weekday() == 6 and now.hour >= HEURE:
        return lundi
    prec = lundi - timedelta(days=7)
    if d.weekday() <= 2 and not _etat(conn, prec).get("fini"):
        return prec
    return None


def ecrire(conn, lundi: date, today: date) -> int:
    """Crée le bilan, ou met à jour celui de cette semaine. Un bilan effacé ou retouché à la main n'est pas réécrit."""
    st = _etat(conn, lundi)
    text, fini = rediger(conn, lundi, today), today > lundi + timedelta(days=6)
    cur = conn.execute("SELECT text FROM coach_notes WHERE id=?", (st["id"],)).fetchone() if st.get("id") else None
    if st.get("id") and (cur is None or cur["text"] != st.get("text")):
        nid = st["id"]
    elif cur:
        nid = st["id"]
        conn.execute("UPDATE coach_notes SET text=? WHERE id=?", (text, nid))
        conn.commit()
    else:
        nid = storage.add_note(conn, titre(lundi), text)
    storage.set_setting(conn, f"hebdo_{lundi.isoformat()}", json.dumps({"id": nid, "text": text if not st.get("id") or (cur and cur["text"] == st.get("text")) else st.get("text"),
                                                                        "fini": fini}, ensure_ascii=False))
    return nid


def auto(conn, now: datetime) -> bool:
    lundi = a_ecrire(conn, now)
    if lundi is None or (pe.week_of(lundi) < 1 and not storage.get_done_sessions(conn, lundi, lundi + timedelta(days=6))):
        return False                     # avant le plan, une semaine sans séance ne mérite pas de bilan
    ecrire(conn, lundi, now.date())
    return True


def recent(conn, today: date) -> tuple[str, str] | None:
    """Bilan à montrer sur l'accueil, du dimanche soir au mardi."""
    if today.weekday() not in (6, 0, 1):
        return None
    lundi = today - timedelta(days=today.weekday() + (0 if today.weekday() == 6 else 7))
    st = _etat(conn, lundi)
    r = conn.execute("SELECT title, text FROM coach_notes WHERE id=?", (st["id"],)).fetchone() if st.get("id") else None
    return (r["title"], r["text"]) if r else None
