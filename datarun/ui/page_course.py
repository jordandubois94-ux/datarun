"""Page « Aujourd'hui » : compte à rebours, profil, séance du jour, check-in, semaine."""
from __future__ import annotations

import html
from datetime import date, datetime, timedelta

from nicegui import run, ui

from datarun import adapt, backup, bilan, courses, debrief, forecast, forme, garmin_sync, hebdo, load, montre, muscu, plan_engine as pe, sante, storage
from datarun.config import DB_PATH, PLAN_START, RACE_DATE, RACE_DPLUS, RACE_KM
from datarun.models import CheckIn
from datarun.ui import montre_view as mv, technique_view as tv, theme
from datarun.ui.profile_svg import render_profile_svg

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def date_fr(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def progress(conn) -> float:
    plan = [s for s in storage.get_planned(conn, PLAN_START, RACE_DATE - timedelta(days=1))
            if s.status != "remplacee"]
    total = sum(load.planned_load(s) for s in plan)
    done = sum(load.planned_load(s) for s in plan if s.status == "faite")
    return done / total if total else 0.0


def _sync_job() -> tuple[bool, str, list[str]]:
    conn = storage.connect(DB_PATH)
    try:
        try:
            res = garmin_sync.sync(conn, garmin_sync.login_client())
        except Exception as e:
            res = garmin_sync.SyncResult(0, False, f"Synchro Garmin impossible : {e}")
        pe.ensure_plan(conn)
        msgs = adapt.run_all(conn, date.today())
        return res.ok, res.message, msgs
    finally:
        conn.close()


def _segments(description: str) -> list[tuple[str, str]]:
    """« 20' échauffement · 10 × 45\" en côte » → [("20'", "échauffement"), ("10 × 45\"", "en côte")]."""
    out = []
    for part in description.split("·"):
        part = part.strip()
        if not part:
            continue
        words = part.split(" ")
        if words[0][:1].isdigit():
            head = words[0]
            rest = words[1:]
            if len(rest) >= 2 and rest[0] == "×":
                head, rest = f"{head} × {rest[1]}", rest[2:]
            out.append((head, " ".join(rest)))
        else:
            out.append(("", part))
    return out


def session_block(s, big: bool = True) -> None:
    status = {"faite": "Faite", "ratee": "Ratée"}.get(s.status)
    with ui.row().classes("items-center gap-3 no-wrap"):
        ui.label(s.title).classes("dr-title" if big else "dr-h")
        if status:
            ui.html(theme.chip(status, theme.SAPIN if s.status == "faite" else theme.BALISE), sanitize=False)
    segs = _segments(s.description)
    if any(h for h, _ in segs):
        rows = "".join(f"<b>{html.escape(h)}</b><span>{html.escape(t)}</span>" for h, t in segs)
        ui.html(f'<div class="dr-seg mt-3">{rows}</div>', sanitize=False)
    elif s.description:
        ui.label(s.description).classes("mt-2")
    facts = [f"{s.duration_min} min"]
    if s.dplus_m:
        facts.append(f"{s.dplus_m} m D+")
    hot = s.intensity in ("dur", "course")
    chips = "".join(f'<span class="dr-fact">{x}</span>' for x in facts)
    chips += f'<span class="dr-fact {"hot" if hot else ""}">{theme.INTENSITY_FR.get(s.intensity, s.intensity)}</span>'
    ui.html(f'<div class="dr-facts mt-3">{chips}</div>', sanitize=False)


def build(conn_factory, today_fn) -> None:
    @ui.page("/")
    async def course_page():
        conn = conn_factory()
        state = {"messages": [], "syncing": True}

        @ui.refreshable
        def content():
            today = today_fn()
            pe.ensure_plan(conn)
            days_left = (RACE_DATE - today).days

            # --- hero : compte à rebours + profil
            with ui.element("div").classes("w-full"):
                with ui.row().classes("w-full items-end justify-between no-wrap gap-4"):
                    with ui.column().classes("gap-1"):
                        ui.label(date_fr(today).capitalize()).classes("dr-label")
                        ui.label("En route vers le Grand Ballon").classes("dr-title")
                        ui.label(f"{RACE_KM} km et {RACE_DPLUS:,} m".replace(",", " ")
                                 + " de montée. Départ du Markstein, samedi 24 avril à 5 h").classes("dr-muted").style("max-width:60ch")
                    with ui.column().classes("gap-0 items-end"):
                        ui.label(str(days_left)).classes("dr-num n-xl")
                        ui.label("jours avant le départ").classes("dr-label")
                ui.html(render_profile_svg(progress(conn)), sanitize=False).classes("w-full")

            if state["syncing"]:
                ui.label("Synchro Garmin en cours…").classes("dr-muted mt-3 dr-small")
            if backup.last_error:
                ui.label(backup.last_error).classes("dr-alert bad mt-3")
            for m in state["messages"]:
                ui.label(m).classes("dr-alert mt-2")
            for p in sante.list_pains(conn, active_only=True)[:3]:
                t = sante.LEVELS[p.level][0]
                with ui.row().classes("dr-alert bad mt-2 items-center justify-between no-wrap"):
                    ui.label(f"{p.label} : {t.lower()}, {p.intensity}/10")
                    ui.link("Voir", "/sante").classes("dr-ocre")

            week_note = hebdo.recent(conn, today)
            if week_note:
                with ui.column().classes("dr-panel gap-0 mt-4"):
                    ui.label("Ton bilan est prêt").classes("dr-label")
                    ui.label(week_note[0]).classes("dr-h mt-1")
                    with ui.expansion("Lire le bilan").classes("w-full dr-label mt-1"):
                        ui.markdown(week_note[1]).classes("dr-note")

            w = pe.week_of(today)
            with ui.element("div").classes("dr-grid two mt-5"):
                # --- colonne gauche : séance du jour + check-in, puis bilan de la dernière séance
                with ui.column().classes("gap-4 w-full"):
                    with theme.panel():
                        if today < PLAN_START:
                            ui.label("Avant le plan").classes("dr-label dr-ocre")
                            ui.label(f"Le plan commence le lundi {PLAN_START.day} décembre").classes("dr-h mt-1")
                            ui.label("Voici la première séance prévue :").classes("dr-muted mt-3 mb-2")
                            sessions = storage.get_planned(conn, PLAN_START, PLAN_START)
                        else:
                            wk = min(w, 20)
                            ui.label(f"Séance du jour, semaine {wk} sur 20, "
                                     f"{pe.PHASE_LABEL[pe.phase_of_week(wk)].lower()}").classes("dr-label dr-ocre")
                            sessions = [s for s in storage.get_planned(conn, today, today) if s.status != "remplacee"]
                            if not sessions:
                                ui.label("Repos").classes("dr-title mt-1")
                                ui.label("Récupère : sommeil, mobilité douce, hydratation.").classes("dr-muted mt-2")
                        for i, s in enumerate(sessions):
                            with ui.column().classes("gap-0 w-full" + (" mt-5" if i else " mt-1")):
                                session_block(s, big=i == 0)
                                if montre.possible(s, today):
                                    with ui.element("div").classes("mt-4"):
                                        mv.controls(conn, s, today_fn, content.refresh)
                                if s.kind == "muscu" and s.status == "prevue" and s.day == today:
                                    theme.btn("Faire cette séance", lambda _=None, s=s: start_muscu(s)).classes("mt-4")

                        ui.element("div").classes("mt-6")
                        ui.label("Comment tu te sens ?").classes("dr-h2")
                        with ui.element("div").classes("dr-feel mt-2"):
                            for label, envie in (("Cuit", "cuit"), ("Ok", "ok"), ("Frais", "frais"),
                                                 ("Envie de D+", "montagne"), ("Pressé", "presse")):
                                ui.button(label, on_click=lambda e=envie: quick(e), color=None).props("flat no-caps")
                        with ui.expansion("Check-in détaillé").classes("w-full mt-2 dr-label"):
                            detail_form()
                        ui.html('<div class="dr-links mt-3"><a href="/journal?ajout=1">Ajouter une séance faite</a><a href="/sante">Signaler une douleur</a></div>',
                                sanitize=False)
                    last_one = bilan.last(conn, today)
                    if last_one:
                        s, b = last_one
                        with theme.panel():
                            ui.label(f"Bilan de ta dernière séance, {date_fr(s.day)}").classes("dr-label")
                            d = debrief.analyse(conn, s, today) if s.sport == "course" else None
                            ui.label(d.titre if d else b.titre).classes("dr-h mt-1")
                            ui.label(d.verdict if d else b.phrase).classes("mt-2")
                            if d and d.mieux:
                                ui.label(d.mieux[0]).classes("dr-alert bad mt-3")
                            if s.sport == "course":
                                theme.btn("Voir l'analyse complète", lambda _=None, g=s.group_id: ui.navigate.to(f"/debrief?seance={g}")).classes("mt-4")
                            else:
                                ui.link("Toutes les données de la séance", f"/journal?seance={s.group_id}").classes("dr-ocre dr-small mt-3")

                # --- colonne droite : forme, semaine, charge, demain
                with ui.column().classes("gap-4 w-full"):
                    tv.forme_panel(conn, today, take_back)
                    wk = max(min(w, 20), 1)
                    h0 = float(storage.get_setting(conn, "start_hours", "4.5"))
                    d0 = float(storage.get_setting(conn, "start_dplus", "400"))
                    t = pe.weekly_targets(h0, d0)[wk - 1]
                    ws = pe.week_start(wk)
                    done = storage.get_done_sessions(conn, ws, ws + timedelta(days=6))
                    dh = sum(x.duration_min for x in done if x.sport == "course") / 60
                    dd = sum(x.dplus_m for x in done if x.sport == "course")
                    with theme.panel():
                        ui.label(f"Semaine {wk}, du {ws.day} {MOIS[ws.month - 1]} au "
                                 f"{(ws + timedelta(days=6)).day} {MOIS[(ws + timedelta(days=6)).month - 1]}") \
                            .classes("dr-h2")
                        for name, val, tgt, txt in (
                                ("Temps de course", dh, t.hours, f"{dh:.1f} / {t.hours:.1f} h"),
                                ("Dénivelé", dd, t.dplus, f"{dd:.0f} / {t.dplus:.0f} m")):
                            with ui.row().classes("w-full justify-between items-baseline mt-3"):
                                ui.label(name).classes("dr-label")
                                ui.label(txt).classes("dr-tab").style("font-weight:700")
                            ui.html(theme.meter(val, tgt), sanitize=False).classes("w-full mt-1")
                        week = storage.get_planned(conn, ws, ws + timedelta(days=6))
                        dots = []
                        for i in range(7):
                            d = ws + timedelta(days=i)
                            ss = [s for s in week if s.day == d and s.status != "remplacee"]
                            col = theme.COURBE
                            if any(s.status == "faite" for s in ss):
                                col = theme.SAPIN
                            elif any(s.status == "ratee" for s in ss):
                                col = theme.BALISE
                            elif ss:
                                col = theme.BRUME if d >= today else theme.ECORCE
                            ring = f";box-shadow:0 0 0 3px {theme.JONQUILLE}" if d == today else ""
                            dots.append(f'<div style="text-align:center"><div style="height:16px;border-radius:99px;background:{col}{ring}">'
                                        f'</div><div class="dr-small dr-muted" style="margin-top:4px">'
                                        f'{"LMMJVSD"[i]}</div></div>')
                        ui.html('<div style="display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin-top:16px">'
                                + "".join(dots) + "</div>", sanitize=False).classes("w-full")

                    tomorrow = [s for s in storage.get_planned(conn, today + timedelta(days=1), today + timedelta(days=1)) if s.status != "remplacee"]
                    loads = load.daily_loads(storage.get_done_sessions(conn, today - timedelta(days=27), today))
                    _, _, r = load.load_ratio(loads, today)
                    verdict = ("pas encore assez d'historique" if r is None else "tu peux en faire un peu plus" if r < 0.8 else "zone sûre" if r <= 1.3
                               else "trop élevée : risque de blessure")
                    lines = [("Demain", tomorrow[0].title if tomorrow else "Repos",
                              f"{tomorrow[0].duration_min} min, {theme.INTENSITY_FR.get(tomorrow[0].intensity)}" if tomorrow else "", "/plan"),
                             ("Charge", f"{r:.2f}".replace(".", ",") if r else "–", verdict, "/analyse?onglet=Fatigue")]
                    f = forecast.forecast(conn, today)
                    if f:
                        lines.append(("Pronostic", forecast.hm(f.race_min, 5), f"entre {forecast.hm(f.low, 5)} et {forecast.hm(f.high, 5)}", "/course"))
                    c = courses.prochaine(conn, today)
                    if c:
                        n = (c.jour - today).days
                        lines.append(("Prochaine course", c.nom, f"dans {n} jour{'s' if n > 1 else ''}" if n else "aujourd'hui", "/courses"))
                    with theme.panel():
                        ui.html("".join(f'<a class="dr-line" href="{u}"><span>{a}</span><b>{html.escape(v)}<small>{html.escape(note)}</small></b></a>'
                                        for a, v, note, u in lines), sanitize=False).classes("w-full")

                    last = storage.get_setting(conn, "last_sync", None)
                    with ui.row().classes("w-full justify-between items-center px-1"):
                        ui.label(f"Garmin synchronisé le {last.replace('T', ' à ')[:-3]}" if last
                                 else "Garmin jamais synchronisé").classes("dr-faint dr-small")
                        theme.btn("Synchroniser", do_sync, "ghost")

        def take_back():
            msgs = forme.take_back(conn, today_fn())
            state["messages"] = msgs or ["Séance d'origine reprise. Arrête-toi si l'échauffement ne te réveille pas."]
            content.refresh()

        def start_muscu(s):
            p = muscu.programme_de(conn, s)
            if p and muscu.draft(conn) is None:
                muscu.start(conn, p.id, datetime.combine(today_fn(), datetime.now().time()))
            ui.navigate.to("/muscu/seance" if muscu.draft(conn) else "/muscu")

        def detail_form():
            vals = {"forme": 3, "fatigue": 3, "sommeil": 3}
            for key, lab in (("forme", "Forme"), ("fatigue", "Fatigue"), ("sommeil", "Sommeil")):
                with ui.row().classes("items-center w-full no-wrap"):
                    ui.label(lab).classes("w-20 dr-label")
                    ui.toggle([1, 2, 3, 4, 5], value=3, on_change=lambda e, k=key: vals.__setitem__(k, e.value)) \
                        .props("unelevated toggle-color=primary toggle-text-color=white no-caps")
            ui.label("Une douleur ? Signale-la sur le corps, page Santé : le plan s'adapte.") \
                .classes("dr-muted dr-small mt-2")
            theme.btn("Enregistrer", lambda: save(CheckIn(today_fn(), vals["forme"], vals["fatigue"],
                                                          vals["sommeil"]))).classes("mt-2")

        def save(c: CheckIn):
            state["messages"] = adapt.apply_checkin(conn, c, today_fn())
            content.refresh()

        async def quick(envie: str):
            today = today_fn()
            if envie == "presse":
                with ui.dialog() as dlg, ui.card().classes("p-5 gap-3"):
                    ui.label("Combien de minutes tu as ?").classes("dr-h2")
                    n = ui.number(value=30, min=10, max=300, step=5, suffix="min").props("outlined dense")
                    theme.btn("Adapter la séance", lambda: dlg.submit(n.value))
                minutes = await dlg
                if not minutes:
                    return
                save(CheckIn(today, envie="presse", temps_dispo_min=int(minutes)))
            elif envie == "cuit":
                save(CheckIn(today, fatigue=4, envie="cuit"))
            elif envie == "frais":
                save(CheckIn(today, forme=5, fatigue=1, envie="frais"))
            else:
                save(CheckIn(today, envie=envie))

        async def do_sync():
            state["syncing"] = True
            content.refresh()
            ok, message, msgs = await run.io_bound(_sync_job)
            state["syncing"] = False
            state["messages"] = ([] if ok else [message]) + msgs
            content.refresh()

        with theme.page("Aujourd'hui"):
            content()
        ui.timer(0.2, do_sync, once=True)
