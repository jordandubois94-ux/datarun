"""Page « Aujourd'hui » : compte à rebours, profil, semaine à parcourir, séance du jour, check-in."""
from __future__ import annotations

import html
from datetime import date, datetime, timedelta

from nicegui import run, ui

from datarun import adapt, backup, bilan, courses, debrief, forecast, forme, garmin_sync, hebdo, load, montre, muscu, plan_engine as pe, sante, storage, volume
from datarun.config import DB_PATH, N_WEEKS, PLAN_START, RACE_DATE, RACE_DPLUS, RACE_KM
from datarun.models import RUNNING_KINDS, CheckIn
from datarun.ui import montre_view as mv, technique_view as tv, theme
from datarun.ui.profile_svg import render_profile_svg
from datarun.ui.seance_dessin import dessin, duree, titre_court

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


def _empreinte(conn, today: date) -> str:
    """Ce qui change la page d'accueil. Identique après la synchro = rien à redessiner."""
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return repr([(n, conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]) for n in tables]
                + [storage.get_done_sessions(conn, today - timedelta(days=28), today), storage.get_planned(conn, today - timedelta(days=14), today + timedelta(days=21)),
                   forme.score(conn, today)])


def _quand(iso: str, today: date) -> str:
    d = datetime.fromisoformat(iso)
    n = (today - d.date()).days
    return f"à {d:%H:%M}" if n == 0 else f"hier à {d:%H:%M}" if n == 1 else f"le {d.day} {MOIS[d.month - 1]}"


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


def session_block(s, big: bool = True, cible: str = "", partie: str = "") -> None:
    status = {"faite": "Faite en partie" if partie else "Faite", "ratee": "Ratée"}.get(s.status)
    with ui.row().classes("items-center gap-3 no-wrap"):
        ui.label(s.title).classes("dr-title" if big else "dr-h")
        if status:
            ui.html(theme.chip(status, (theme.MIEL if partie else theme.SAPIN) if s.status == "faite" else theme.BALISE), sanitize=False)
    if partie:
        ui.label(partie[0].upper() + partie[1:]).classes("dr-muted dr-small mt-1")
    art = dessin(s, cible)
    if art:
        ui.html(art, sanitize=False).classes("w-full mt-4")
    segs = _segments(s.description)
    if any(h for h, _ in segs):
        rows = "".join(f"<b>{html.escape(h)}</b><span>{html.escape(t)}</span>" for h, t in segs)
        ui.html(f'<div class="dr-seg mt-3">{rows}</div>', sanitize=False)
    elif s.description:
        ui.label(s.description).classes("mt-2")
    facts = [duree(s.duration_min)]
    if s.dplus_m:
        facts.append(f"{theme.nb(s.dplus_m)} m D+")
    hot = s.intensity in ("dur", "course")
    chips = "".join(f'<span class="dr-fact">{x}</span>' for x in facts)
    chips += f'<span class="dr-fact {"hot" if hot else ""}">{theme.INTENSITY_FR.get(s.intensity, s.intensity)}</span>'
    ui.html(f'<div class="dr-facts mt-3">{chips}</div>', sanitize=False)


def build(conn_factory, today_fn) -> None:
    @ui.page("/")
    async def course_page():
        conn = conn_factory()
        state = {"messages": [], "err": "", "syncing": True, "busy": False, "jour": None, "sem": None}
        v = int((theme.STYLE.parent / "topo.js").stat().st_mtime)
        ui.add_body_html(f'<script type="module" src="/dr/topo.js?v={v}"></script>')          # la carte du relief derrière le compte à rebours

        @ui.refreshable
        def content():
            today = today_fn()
            pe.ensure_plan(conn)
            days_left = (RACE_DATE - today).days

            # --- hero : compte à rebours + profil
            with ui.element("div").classes("dr-hero drt"):
                ui.html('<canvas class="drt-map" aria-hidden="true"></canvas><canvas class="drt-route" aria-hidden="true"></canvas>'
                        '<div class="drt-fade"></div>', sanitize=False).classes("drt-bg")
                with ui.column().classes("drt-in gap-0"):
                    with ui.row().classes("items-center gap-x-4 gap-y-0"):
                        ui.label(date_fr(today).capitalize()).classes("dr-label")
                        sync_line()
                    ui.html(f'<h1 class="drt-sr">En route vers le Grand Ballon</h1><div class="drt-j" aria-label="{days_left} jours avant le départ">'
                            f'<span>J–</span><b>{days_left}</b></div><div class="drt-acc" aria-hidden="true">avant le départ</div>', sanitize=False)
                    ui.html('<dl class="drt-kv">'
                            f'<div><dt>Distance</dt><dd>{RACE_KM} km</dd></div><div><dt>Montée</dt><dd>{theme.nb(RACE_DPLUS)} m</dd></div>'
                            '<div><dt>Départ</dt><dd>Sam. 24 avril, 5 h</dd></div><div><dt>Lieu</dt><dd>Markstein</dd></div></dl>', sanitize=False)
                ui.html(render_profile_svg(progress(conn)), sanitize=False).classes("w-full")

            if state["err"]:
                ui.label(state["err"]).classes("dr-alert bad mt-3")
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

            week_panel()
            with ui.element("div").classes("dr-grid two mt-4"):
                # --- colonne gauche : le jour choisi et le check-in
                with ui.column().classes("gap-4 w-full"):
                    with theme.panel():
                        day_panel()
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

                # --- colonne droite : forme, charge, pronostic, bilan de la dernière séance
                with ui.column().classes("gap-4 w-full"):
                    tv.forme_panel(conn, today, take_back)
                    loads = load.daily_loads(storage.get_done_sessions(conn, today - timedelta(days=27), today))
                    _, _, r = load.load_ratio(loads, today)
                    verdict = ("pas encore assez d'historique" if r is None else "tu peux en faire un peu plus" if r < 0.8 else "zone sûre" if r <= 1.3
                               else "trop élevée : risque de blessure")
                    lines = [("Charge", f"{r:.2f}".replace(".", ",") if r else "–", verdict, "/analyse?onglet=Fatigue")]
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

        # ---------- la semaine : un clic sur un jour montre sa séance dessous
        def chosen() -> date:
            """Jour affiché : celui qu'on a cliqué, sinon aujourd'hui, ou le premier jour du plan s'il n'a pas commencé."""
            return state["jour"] or max(today_fn(), PLAN_START)

        def week_no() -> int:
            return min(max(state["sem"] or pe.week_of(chosen()), 1), N_WEEKS)

        def pick(d: date):
            state["jour"], state["sem"] = d, None
            week_panel.refresh()
            day_panel.refresh()

        def turn(n: int):
            state["sem"] = week_no() + n
            week_panel.refresh()

        @ui.refreshable
        def week_panel():
            today, wk = today_fn(), week_no()
            ws = pe.week_start(wk)
            we = ws + timedelta(days=6)
            t = volume.cible(conn, wk)
            done = storage.get_done_sessions(conn, ws, min(we, today)) if ws <= today else []
            runs = [x for x in done if x.sport == "course"]
            dh, dd = sum(x.duration_min for x in runs) / 60, sum(x.dplus_m for x in runs)
            week = [s for s in storage.get_planned(conn, ws, we) if s.status != "remplacee"]
            with theme.panel("mt-4 drw"):
                with ui.element("div").classes("drw-top"):
                    with ui.row().classes("items-center gap-1 no-wrap"):
                        for ic, n, lab, ok in (("chevron_left", -1, "Semaine précédente", wk > 1), ("chevron_right", 1, "Semaine suivante", wk < N_WEEKS)):
                            ui.button(icon=ic, on_click=lambda _=None, n=n: turn(n), color=None).props(f'flat dense round aria-label="{lab}"').set_enabled(ok)
                        with ui.column().classes("gap-0 ml-1"):
                            ui.label(f"Semaine {wk} sur {N_WEEKS}").classes("dr-h2")
                            ui.label(f"{pe.PHASE_LABEL[pe.phase_of_week(wk)]}, du {ws.day}{'' if ws.month == we.month else ' ' + MOIS[ws.month - 1]} au {we.day} {MOIS[we.month - 1]}").classes("dr-muted dr-small")
                    for name, val, tgt, txt in (("Temps de course", dh, t.hours, (f"{theme.nb(dh, 1)} / " if ws <= today else "") + f"{theme.nb(t.hours, 1)} h"),
                                                ("Dénivelé", dd, t.dplus, (f"{theme.nb(dd)} / " if ws <= today else "") + f"{theme.nb(t.dplus)} m")):
                        ui.html(f'<div class="l"><span>{name}</span><b>{txt}</b></div>{theme.meter(val, tgt)}', sanitize=False).classes("drw-m")
                with ui.element("div").classes("drw-days"):
                    for i in range(7):
                        d = ws + timedelta(days=i)
                        ss = [s for s in week if s.day == d]
                        ran = [x for x in done if x.day == d]
                        main = next((s for s in ss if s.kind in RUNNING_KINDS), ss[0] if ss else None)
                        cls = ("on " if d == chosen() else "") + ("today " if d == today else "") + (main.status if main and main.status in ("faite", "ratee") else "")
                        if main:
                            title = titre_court(main.title) + (" + " + ss[1 - ss.index(main)].title.split(" : ")[0].lower() if len(ss) == 2 else "")
                            col = theme.SEANCE_COL.get(main.kind, theme.BRUME)
                        else:
                            title, col = ("Course" if any(x.sport == "course" for x in ran) else "Séance libre") if ran else "Repos", theme.SAPIN if ran else "transparent"
                        km = sum(x.distance_km for x in ran if x.sport == "course")
                        note = (f"{theme.nb(km, 1)} km" if km else duree(sum(x.duration_min for x in ran))) if ran else "ratée" if main and main.status == "ratee" \
                            else duree(sum(s.duration_min for s in ss)) if ss else ""
                        if not main and not ran:
                            cls += " vide"
                        b = ui.element("button").props(f'type=button aria-pressed={str(d == chosen()).lower()} aria-label="{date_fr(d)} : {html.escape(title, quote=True)}"') \
                            .classes(f"drw-d {cls}").style(f"--k:{col}").on("click", lambda _=None, d=d: pick(d))
                        with b:
                            ui.html(f'<span class="j">{JOURS[i][:3]}<b>{d.day}</b></span><span class="t">{html.escape(title)}</span><span class="n">{note}</span>', sanitize=False)

        def target(s) -> str:
            """Le repère à tenir, le même que celui envoyé à la montre."""
            if s.status != "prevue" or s.kind not in RUNNING_KINDS or s.kind in ("course", "club"):
                return ""
            m = montre.proposer(conn, s, today_fn())
            if m.cible == "cardio" and not m.fractionne and s.intensity == "facile":
                return f"Reste sous {m.haut:.0f} battements"
            return f"Vise {montre.cible_txt(m)}" if m.cible != "aucune" else ""

        @ui.refreshable
        def day_panel():
            today, d = today_fn(), chosen()
            n = (d - today).days
            rel = {0: "Aujourd'hui", 1: "Demain", -1: "Hier"}.get(n, date_fr(d).capitalize())
            with ui.row().classes("w-full items-center justify-between no-wrap"):
                ui.label(f"{rel}, le plan commence" if d == PLAN_START and n > 0 else "Séance du jour" if not n else rel).classes("dr-label")
                if n and today >= PLAN_START:
                    ui.button("Revenir à aujourd'hui", on_click=lambda: pick(today), color=None).props("flat dense no-caps").classes("drw-back")
            sessions = [s for s in storage.get_planned(conn, d, d) if s.status != "remplacee"]
            done = storage.get_done_sessions(conn, d, d) if d <= today else []
            if not sessions:
                ui.label("Repos" if not done else "Rien de prévu, mais tu as bougé").classes("dr-title mt-1")
                if not done:
                    ui.label("Récupère : sommeil, mobilité douce, hydratation." if n >= 0 else "Pas de séance ce jour-là.").classes("dr-muted mt-2")
            for i, s in enumerate(sessions):
                with ui.column().classes("gap-0 w-full" + (" mt-6" if i else " mt-1")):
                    session_block(s, i == 0, target(s), volume.en_partie(s, next((x for x in done if x.group_id == s.done_group_id), None)) if s.status == "faite" else "")
                    if montre.possible(s, today):
                        with ui.element("div").classes("mt-4"):
                            mv.controls(conn, s, today_fn, day_panel.refresh)
                    if s.kind == "muscu" and s.status == "prevue" and s.day == today:
                        theme.btn("Faire cette séance", lambda _=None, s=s: start_muscu(s)).classes("mt-4")
            links = "".join(
                f'<a class="dr-line" href="{"/debrief" if x.sport == "course" else "/journal"}?seance={x.group_id}"><span>Ce que tu as fait</span>'
                f'<b>{f"{theme.nb(x.distance_km, 1)} km en " if x.distance_km else ""}{duree(x.duration_min)}'
                f'<small>{"voir le débrief" if x.sport == "course" else "voir la séance"}</small></b></a>' for x in done)
            if links:
                ui.html(links, sanitize=False).classes("w-full mt-4")
            elif n > 0 and sessions:
                ui.link("Modifier dans le plan", f"/plan?seance={sessions[0].id}").classes("dr-ocre dr-small mt-4")

        @ui.refreshable
        def sync_line():
            last = storage.get_setting(conn, "last_sync", None)
            txt = "Synchro Garmin…" if state["syncing"] else f"Garmin à jour {_quand(last, today_fn())}" if last and not state["err"] else \
                f"Garmin : dernière synchro {_quand(last, today_fn())}" if last else "Garmin jamais synchronisé"
            b = ui.element("button").props('type=button title="Synchroniser maintenant"').on("click", do_sync) \
                .classes("drh-sync" + (" run" if state["syncing"] else " bad" if state["err"] else ""))
            with b:
                ui.html(f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.500 12a7.500 7.500 0 1 1-2.200-5.300M19.500 3.500v4h-4"/></svg>{txt}', sanitize=False)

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
            if state["busy"]:
                return
            state["busy"], state["syncing"] = True, True
            sync_line.refresh()
            before = _empreinte(conn, today_fn())
            ok, message, msgs = await run.io_bound(_sync_job)
            err = "" if ok else message
            same = err == state["err"] and msgs == state["messages"] and _empreinte(conn, today_fn()) == before
            state.update(busy=False, syncing=False, err=err, messages=msgs)
            (sync_line if same else content).refresh()              # rien de neuf : la page ne bouge pas sous tes yeux

        with theme.page("Aujourd'hui"):
            content()
        ui.timer(0.2, do_sync, once=True)
