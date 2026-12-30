"""Commandes du coach.

    python -m datarun.coach_tools sync
    python -m datarun.coach_tools contexte [--jours 14]
    python -m datarun.coach_tools seance 2027-01-13
    python -m datarun.coach_tools modifier ID [--date D] [--type K] [--duree MIN] [--dplus M] [--titre T]
                                              [--description T] [--intensite I] --raison R [--force]
    python -m datarun.coach_tools ajouter --date D --type K --duree MIN --intensite I --titre T
                                          [--dplus M] [--description T] --raison R [--force]
    python -m datarun.coach_tools supprimer ID --raison R [--force]
    python -m datarun.coach_tools regenerer --depuis D --raison R
    python -m datarun.coach_tools supprimer-douleur ID
    python -m datarun.coach_tools course-ajouter --nom N --date D --km K [--dplus M] [--niveau N] [--type T] [--force]
    python -m datarun.coach_tools note --titre T --texte T
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta

from datarun import (adapt, backup, bilan, courses, debrief, descente, forecast, forme, garmin_sync, hebdo,
                     journal, load, montre, muscu, niveau, plan_edit, plan_engine as pe, race_plan, sante, storage, volume)
from datarun.config import DB_PATH, PLAN_START, RACE_DATE, RACE_NAME
from datarun.models import INTENSITIES, KINDS, RUNNING_KINDS, PlannedSession

STATUS_LABEL = {"prevue": "prévue", "faite": "FAITE", "ratee": "RATÉE", "remplacee": "remplacée"}


def _fmt_session(s: PlannedSession) -> str:
    d = f" · +{s.dplus_m} m" if s.dplus_m else ""
    return (f"- #{s.id} {s.day:%a %d/%m} · {s.title} · {s.duration_min}'{d} · {s.intensity} · {s.kind}"
            f" · {STATUS_LABEL.get(s.status, s.status)}")


def _pace(km: float, minutes: float) -> str:
    if not km:
        return "-"
    p = minutes / km
    return f"{int(p)}'{int((p % 1) * 60):02d}/km"


def cmd_contexte(conn, today: date, jours: int) -> None:
    w = pe.week_of(today)
    print(f"# Contexte coach — {today:%A %d/%m/%Y}")
    print(f"{RACE_NAME} : J-{(RACE_DATE - today).days}")
    if w == 0:
        print(f"Avant le plan : la semaine 1 commence le {PLAN_START:%d/%m/%Y}.")
        wk = 1
    else:
        wk = min(w, 20)
        print(f"Semaine {wk}/20 · phase {pe.PHASE_LABEL[pe.phase_of_week(wk)]} · type {pe.WEEK_TYPES[wk - 1]}")
    t = volume.cible(conn, wk)
    ws = pe.week_start(wk)
    week = storage.get_planned(conn, ws, ws + timedelta(days=6))
    done = storage.get_done_sessions(conn, ws, ws + timedelta(days=6))
    dh = sum(s.duration_min for s in done if s.sport == "course") / 60
    dd = sum(s.dplus_m for s in done if s.sport == "course")
    print(f"Cible semaine : {t.hours:.1f} h / {t.dplus:.0f} m D+ · prévu {pe.week_hours(week):.1f} h · "
          f"fait {dh:.1f} h / {dd:.0f} m")
    reel = volume.reference(conn, today)
    if reel:
        print(f"PLAN PAS SUIVI : {reel[0]:.1f} h courues au mieux ces 3 dernières semaines. La semaine en cours et la suivante sont recalées dessus après chaque synchro.")
    loads = load.daily_loads(storage.get_done_sessions(conn, today - timedelta(days=27), today))
    a, c, r = load.load_ratio(loads, today)
    print(f"Charge 7 j {a:.0f} · 28 j (moy./sem.) {c:.0f} · ratio {r:.2f}" if r else
          f"Charge 7 j {a:.0f} · pas assez d'historique pour le ratio")
    f = forecast.forecast(conn, today)
    if f:
        print(f"Pronostic course : {forecast.hm(f.race_min, 5)} (fourchette {forecast.hm(f.low, 5)} à {forecast.hm(f.high, 5)}, "
              f"aujourd'hui {forecast.hm(f.today_min, 5)}) · objectif de l'athlète "
              f"{forecast.hm(journal.race_cfg(conn)['target_min']) if journal.race_cfg(conn).get('target_min') else 'non fixé'}")
    plan, timing, _ = race_plan.plan_time(conn, today)
    print(f"Plan de course : {'modifié par l' + chr(39) + 'athlète' if plan.perso else 'proposition'}, {len(plan.troncons)} tronçons, arrivée "
          f"{timing.legs[-1].heure} ({forecast.hm(timing.total)}) · nourriture remplie sur {timing.remplis}/{len(plan.troncons)}"
          + (" · TRACÉ CHANGÉ depuis" if plan.trace_changee else ""))
    last_sync = storage.get_setting(conn, "last_sync", "jamais")
    print(f"Dernière synchro Garmin : {last_sync}")
    fo = forme.score(conn, today)
    print(f"Forme ce matin : {fo.score}/100 ({fo.label}) · " + " · ".join(f"{p.name} {p.value}" + (f" ({p.usual})" if p.usual else "")
          for p in fo.parts) if fo else "Forme ce matin : pas de données de la nuit")
    nv = niveau.analyse(conn, today)
    print(f"Niveau : {nv.titre} · " + " · ".join(f"{a.nom} {a.score}/100 ({a.valeur}, il y a 3 mois {a.avant})" for a in nv.axes))
    for x in nv.phrases:
        print("  ", x)
    ds = descente.etat(conn, today)
    print(f"Descente : {ds.semaine.fait:.0f} m cette semaine (max des 3 d'avant {ds.reference:.0f}, prudent jusqu'à {ds.limite:.0f}) · plus grosse en une sortie "
          f"{ds.grosse[1] if ds.grosse else 0:.0f} m" + (f" · ALERTE : {ds.alerte}" if ds.alerte else ""))
    envois = montre.liste(conn)
    if envois:
        print("Envoyées sur la montre : " + " ; ".join(f"{x.nom} ({x.jour:%d/%m}{', modifiée depuis' if montre.changee(conn, x) else ''})" for x in envois))
    print("\n## Courses avant le Grand Ballon")
    for c in courses.liste(conn):
        est, res = courses.estimate(conn, c, today), courses.result(conn, c) if c.jour <= today else None
        print(f"- #{c.id} {c.jour:%a %d/%m} · {c.nom} · {c.km:g} km · +{c.dplus} m · {courses.NIVEAUX[c.niveau][0]} · "
              + ("plan adapté autour" if courses.adaptee(conn, c) else "posée dans le plan" if courses.session(conn, c) else "PAS dans le plan")
              + (f" · résultat {forecast.hm(res)}" if res else f" · estimation {forecast.hm(est[0])}" if est else "")
              + (f" · objectif {forecast.hm(c.objectif_min)}" if c.objectif_min else ""))

    print("\n## Semaine en cours")
    for s in week:
        print(_fmt_session(s))
    print("\n## 7 prochains jours")
    for s in storage.get_planned(conn, today, today + timedelta(days=6)):
        print(_fmt_session(s))
    print(f"\n## Séances faites ({jours} derniers jours)")
    metas = journal.all_meta(conn)
    for s in storage.get_done_sessions(conn, today - timedelta(days=jours - 1), today):
        z = "/".join(f"{m:.0f}" for m in s.hr_zone_min)
        m = metas.get(s.group_id)
        ressenti = ""
        if m and (m.rpe or m.feeling or m.comment):
            ressenti = f" · ressenti : effort {m.rpe or '-'}/10, {m.feeling or '-'}" + (f", « {m.comment} »" if m.comment else "")
        print(f"- {s.day:%a %d/%m} {s.start:%H:%M} · {s.sport} · {s.duration_min:.0f}' · {s.distance_km:.1f} km · "
              f"{_pace(s.distance_km, s.duration_min)} · +{s.dplus_m:.0f} m · zones Z1–Z5 (min) {z} · "
              f"charge {load.session_load(s):.0f}" + (" · saisie à la main" if s.group_id < 0 else "") + ressenti)
        if (today - s.day).days <= 7:
            b = bilan.make(conn, s)
            print(f"    bilan affiché : {b.phrase}" + "".join(f" {d}" for d in b.details))
    print("\n## Muscu (détail des 4 dernières)")
    for m in muscu.seances_faites(conn)[:4]:
        print(f"- {m.day:%d/%m} {m.nom}" + (f" · effort {m.rpe}/10" if m.rpe else "") + " · " + " ; ".join(
            f"{e.nom} " + "/".join(f"{x.reps}" + (f"×{x.kg:g}kg" if x.kg else "") for x in e.series) for e in m.exos))
    print("\n## Check-ins (7 derniers)")
    for ci in storage.get_checkins(conn, today - timedelta(days=6), today):
        print(f"- {ci.day:%d/%m} forme {ci.forme} · fatigue {ci.fatigue} · sommeil {ci.sommeil} · "
              f"douleur {ci.douleur or 'non'} · envie {ci.envie or '-'}")
    print("\n## Douleurs (page Santé)")
    pains = sante.list_pains(conn)
    active = [p for p in pains if p.active]
    if not active:
        print("- aucune douleur en cours")
    for p in active:
        flags = ", ".join(sante.FLAGS[f] for f in sorted(p.flags)) or "aucun signe associé"
        print(f"- #{p.id} EN COURS {p.label} · {p.intensity}/10 · {p.kind} · {p.moment} · depuis {p.since_days} j · "
              f"{p.evolution} · {flags} · niveau {sante.LEVELS[p.level][0]} (signalée le {p.day:%d/%m})"
              + (f" · note : {p.note}" if p.note else ""))
    for lab, n in sante.recurring(conn, today):
        print(f"- RÉCURRENTE {lab} : {n} fois en 4 semaines")
    for p in [p for p in pains if not p.active][:5]:
        print(f"- #{p.id} guérie {p.label} · {p.intensity}/10 · du {p.day:%d/%m} au {p.resolved_day:%d/%m}")
    print("\n## Changements du plan (14 derniers jours)")
    for ch in storage.get_changes(conn, datetime.combine(today - timedelta(days=13), datetime.min.time())):
        print(f"- {ch.created_at:%d/%m %H:%M} · {ch.author} · {ch.reason}" + (" · FORCÉ" if ch.forced else ""))


def cmd_seance(conn, day: date, today: date) -> None:
    print(f"# Séance du {day:%A %d/%m/%Y}")
    for s in storage.get_planned(conn, day, day):
        print("Prévu :", _fmt_session(s), "\n  ", s.description)
    acts = storage.get_activities(conn, day, day)
    if not acts:
        print("Aucune activité Garmin ce jour-là.")
    for a in acts:
        km, mn = a.distance_m / 1000, a.duration_s / 60
        z = "/".join(f"{v / 60:.0f}" for v in a.hr_zone_s)
        print(f"- {a.start:%H:%M} {a.type_key} « {a.name} » · {km:.2f} km · {mn:.0f}' · {_pace(km, mn)} · "
              f"+{a.dplus_m:.0f} m · FC moy {a.avg_hr or '-'} max {a.max_hr or '-'} · zones (min) {z} · groupe {a.group_id}")

    for s in storage.get_done_sessions(conn, day, day):
        if s.sport == "course":
            print("\n## Analyse affichée dans l'appli")
            print(debrief.texte(debrief.analyse(conn, s, today)))


def _report(msgs: list[str], forced: bool) -> int:
    if msgs and not forced:
        print("REFUSÉ — limites de sécurité :")
        for m in msgs:
            print(" -", m)
        print("Ajoute --force seulement si l'athlète le demande explicitement.")
        return 2
    if msgs:
        print("Appliqué en FORÇANT :", "; ".join(msgs))
    else:
        print("Appliqué.")
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="coach_tools")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync")
    c = sub.add_parser("contexte")
    c.add_argument("--jours", type=int, default=14)
    s = sub.add_parser("seance")
    s.add_argument("jour", type=date.fromisoformat)
    for name in ("modifier", "ajouter"):
        m = sub.add_parser(name)
        if name == "modifier":
            m.add_argument("id", type=int)
        req = name == "ajouter"
        m.add_argument("--date", type=date.fromisoformat, required=req)
        m.add_argument("--type", choices=sorted(KINDS), required=req)
        m.add_argument("--duree", type=int, required=req)
        m.add_argument("--intensite", choices=sorted(INTENSITIES), required=req)
        m.add_argument("--titre", required=req)
        m.add_argument("--dplus", type=int)
        m.add_argument("--description")
        m.add_argument("--raison", required=True)
        m.add_argument("--force", action="store_true")
    d = sub.add_parser("supprimer")
    d.add_argument("id", type=int)
    d.add_argument("--raison", required=True)
    d.add_argument("--force", action="store_true")
    r = sub.add_parser("regenerer")
    r.add_argument("--depuis", type=date.fromisoformat, required=True)
    r.add_argument("--raison", required=True)
    x = sub.add_parser("supprimer-douleur")
    x.add_argument("id", type=int)
    k = sub.add_parser("course-ajouter")
    k.add_argument("--nom", required=True)
    k.add_argument("--date", type=date.fromisoformat, required=True)
    k.add_argument("--km", type=float, required=True)
    k.add_argument("--dplus", type=int, default=0)
    k.add_argument("--type", choices=sorted(courses.TYPES), default="trail")
    k.add_argument("--niveau", choices=sorted(courses.NIVEAUX), default="preparation")
    k.add_argument("--force", action="store_true")
    n = sub.add_parser("note")
    n.add_argument("--titre", required=True)
    n.add_argument("--texte", required=True)
    return p


def main(argv: list[str], conn=None, today: date | None = None) -> int:
    args = _parser().parse_args(argv)
    if conn is None and (err := backup.run(date.today())):
        print(err)
    conn = conn or storage.connect(DB_PATH)
    today = today or date.today()

    if args.cmd == "sync":
        try:
            res = garmin_sync.sync(conn, garmin_sync.login_client())
        except Exception as e:
            res = garmin_sync.SyncResult(0, False, f"Synchro Garmin impossible : {e}")
        print(res.message)
        if pe.ensure_plan(conn):
            print("Plan de 20 semaines créé.")
        for m in adapt.run_all(conn, today):
            print("-", m)
        hebdo.auto(conn, datetime.combine(today, datetime.now().time()))
        return 0 if res.ok else 1
    if args.cmd == "contexte":
        cmd_contexte(conn, today, args.jours)
        return 0
    if args.cmd == "seance":
        cmd_seance(conn, args.jour, today)
        return 0
    if args.cmd == "modifier":
        before = storage.get_planned_by_id(conn, args.id)
        if not before:
            print(f"Séance #{args.id} introuvable.")
            return 1
        changes = {k: v for k, v in {"day": args.date, "kind": args.type, "duration_min": args.duree,
                                     "dplus_m": args.dplus, "title": args.titre, "description": args.description,
                                     "intensity": args.intensite}.items() if v is not None}
        after = replace(before, **changes)
        return _report(pe.apply_change(conn, "coach", args.raison, before, after, args.force, today), args.force)
    if args.cmd == "ajouter":
        w = max(pe.week_of(args.date), 1)
        new = PlannedSession(None, args.date, w, pe.phase_of_week(min(w, 20)), args.type, args.titre, args.duree,
                             args.dplus or 0, args.intensite, args.description or "", source="coach")
        return _report(pe.apply_change(conn, "coach", args.raison, None, new, args.force, today), args.force)
    if args.cmd == "supprimer":
        before = storage.get_planned_by_id(conn, args.id)
        if not before:
            print(f"Séance #{args.id} introuvable.")
            return 1
        return _report(pe.apply_change(conn, "coach", args.raison, before, None, args.force, today), args.force)
    if args.cmd == "regenerer":
        if args.depuis < today:
            print("Impossible de régénérer le passé : --depuis doit être aujourd'hui ou plus tard.")
            return 1
        n = courses.regenerate(conn, args.depuis, args.raison, "coach")
        print(f"{n} séance(s) recréée(s) à partir du {args.depuis:%d/%m}.")
        return 0
    if args.cmd == "supprimer-douleur":
        p = next((p for p in sante.list_pains(conn) if p.id == args.id), None)
        if p is None:
            print(f"Douleur #{args.id} introuvable.")
            return 1
        sante.delete_pain(conn, p.id, today)
        print(f"Douleur supprimée : {p.label}, {p.intensity}/10 du {p.day:%d/%m}.")
        back = plan_edit.softened(conn, today)
        msgs = plan_edit.restore_softened(conn, today, author="coach")
        if msgs:
            return _report(msgs, False)
        for _, s in back:
            print(f"Séance remise : {s.day:%d/%m} {s.title}, {s.duration_min} min")
        return 0
    if args.cmd == "course-ajouter":
        c = courses.Course(None, args.nom, args.date, args.km, args.dplus, args.type, args.niveau)
        for m in courses.warnings(c):
            print("Attention :", m)
        cid, msgs = courses.save(conn, c, today)
        if cid is None:
            print("REFUSÉ :", *msgs)
            return 2
        lines, _ = courses.preview(conn, courses.get(conn, cid), today)
        msgs = courses.put_in_plan(conn, cid, today, args.force)
        print(f"Course #{cid} ajoutée au calendrier.")
        if msgs:
            print("Le plan n'a PAS été adapté :")
            return _report(msgs, False)
        for x in lines:
            print(" -", x)
        return 0
    if args.cmd == "note":
        storage.add_note(conn, args.titre, args.texte)
        print("Note publiée.")
        return 0
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
