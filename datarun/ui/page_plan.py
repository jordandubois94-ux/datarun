"""Page « Plan » : les 20 semaines, modifiables (clic, glisser-déposer), avec export vers l'agenda du téléphone."""
from __future__ import annotations

import html
from dataclasses import replace
from datetime import date, datetime, timedelta

from fastapi.responses import Response
from nicegui import app, ui

from datarun import montre, muscu, plan_edit, plan_engine as pe, sante, storage
from datarun.config import N_WEEKS, PLAN_START, RACE_DATE, RACE_NAME
from datarun.models import HARD, RUNNING_KINDS, PlannedSession
from datarun.ui import montre_view as mv, theme
from datarun.ui.seance_dessin import dessin, duree, titre_court

DAYS = ["L", "M", "M", "J", "V", "S", "D"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
STATUS_FR = {"prevue": "prévue", "faite": "faite", "ratee": "ratée", "remplacee": "retirée"}
KIND_FR = {"footing": "Footing", "recup": "Récupération", "cotes": "Côtes", "seuil_montee": "Seuil en montée",
           "tapis_incline": "Tapis incliné", "sortie_longue": "Sortie longue", "sortie_dplus": "Sortie D+",
           "club": "Séance du club", "muscu": "Muscu", "natation": "Natation", "course": "Compétition"}
KIND_INTENSITY = {"club": "dur", "course": "course"}
INT_FR = {"facile": "Facile", "modere": "Modéré", "dur": "Dur", "course": "Course"}
WHO = {"moteur": "l'appli", "coach": "ton coach", "utilisateur": "toi"}


def _cell_class(sessions: list[PlannedSession]) -> str:
    live = [s for s in sessions if s.status != "remplacee"]
    if not sessions:
        return "vide"
    if not live:
        return "remplacee"
    main = next((s for s in live if s.kind in RUNNING_KINDS), live[0])
    cls = main.status if main.status in ("faite", "ratee") else ""
    if any(s.intensity in HARD for s in live):
        cls += " hard"
    return cls


def plan_ics(conn) -> str:
    """Plan au format iCalendar (journées entières) : à importer dans Google Agenda / Calendrier."""
    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DATARUN//plan//FR", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{esc('DATARUN · ' + RACE_NAME)}"]
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    for s in storage.get_planned(conn, pe.week_start(1), pe.week_start(N_WEEKS) + timedelta(days=6)):
        if s.status == "remplacee":
            continue
        desc = f"{s.description}\n{s.duration_min} min, {theme.INTENSITY_FR.get(s.intensity)}" + \
               (f", {s.dplus_m} m D+" if s.dplus_m else "")
        lines += ["BEGIN:VEVENT", f"UID:datarun-{s.id}@local", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{s.day:%Y%m%d}", f"DTEND;VALUE=DATE:{s.day + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{esc(s.title)}", f"DESCRIPTION:{esc(desc)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _jour(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d:%d/%m}"


def _arg(e) -> dict:
    a = e.args if isinstance(e.args, dict) else (e.args[0] if e.args else {})
    return a if isinstance(a, dict) else {}


def _fr(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def build(conn_factory, today_fn) -> None:
    @app.get("/plan.ics")
    def ics():
        conn = conn_factory()
        return Response(plan_ics(conn), media_type="text/calendar",
                        headers={"Content-Disposition": 'attachment; filename="datarun-plan.ics"'})

    @ui.page("/plan")
    def plan_page(seance: int | None = None):
        conn = conn_factory()
        pe.ensure_plan(conn)
        targets = pe.weekly_targets(float(storage.get_setting(conn, "start_hours", "4.5")),
                                    float(storage.get_setting(conn, "start_dplus", "400")))
        cells: dict[int, ui.html] = {}
        sums: dict[int, ui.label] = {}

        # ---------- affichage
        def modified_ids() -> set[int]:
            return {c.session_id for c in storage.get_changes(conn, datetime(2000, 1, 1)) if c.session_id and (
                c.author != "moteur" or (c.before and c.after and c.before.get("day") != c.after.get("day")))}

        def week_html(w: int, modified: set[int]) -> str:
            today, ws = today_fn(), pe.week_start(w)
            week = storage.get_planned(conn, ws, ws + timedelta(days=6))
            out = []
            for i in range(7):
                d = ws + timedelta(days=i)
                ss = [s for s in week if s.day == d]
                items = ""
                for s in ss:
                    if s.status == "remplacee" and any(x.status != "remplacee" for x in ss):
                        continue
                    free = (s.status == "prevue" and d >= today and not plan_edit.is_race(s)
                            and not plan_edit.is_linked(s))
                    dot = '<span class="dr-dot" title="Modifiée"></span>' if s.id in modified else ""
                    title = html.escape(titre_court(s.title))             # la durée est écrite dessous
                    items += (f'<button type="button" class="dr-ses" title="{html.escape(s.title, quote=True)}" data-id="{s.id}" draggable="{str(free).lower()}">'
                              f'{title if s.status != "remplacee" else f"<s>{title}</s>"}{dot}<small>{duree(s.duration_min)}</small></button>')
                open_ = ' data-open="1"' if d >= today and d != RACE_DATE else ""
                cls = _cell_class(ss) + (" today" if d == today else "")
                live = next((s for s in ss if s.status != "remplacee" and s.kind in RUNNING_KINDS), next((s for s in ss if s.status != "remplacee"), None))
                tint = f' style="--k:{theme.SEANCE_COL.get(live.kind, theme.BRUME)}"' if live else ""
                out.append(f'<div class="dr-day {cls}"{tint} data-day="{d.isoformat()}"{open_}><div class="d">{DAYS[i]} {d.day}'
                           f'</div><div class="l">{items}{"" if ss else "<span class=dr-rest>repos</span>"}</div></div>')
            return "".join(out)

        def week_sum(w: int) -> str:
            ws, t = pe.week_start(w), targets[w - 1]
            runs = [s for s in storage.get_planned(conn, ws, ws + timedelta(days=6))
                    if s.kind in RUNNING_KINDS and s.status != "remplacee" and not plan_edit.is_race(s)]
            done = sum(x.duration_min for x in storage.get_done_sessions(conn, ws, ws + timedelta(days=6))
                       if x.sport == "course") / 60
            return (f"{_fr(sum(s.duration_min for s in runs) / 60)} h de course prévues, objectif {_fr(t.hours)} h et "
                    f"{theme.nb(t.dplus)} m D+" + (f". Fait : {_fr(done)} h" if done else ""))

        def overview() -> str:
            """Une barre par semaine : sa hauteur est le temps de course prévu, l’or ce qui est fait."""
            today = today_fn()
            now, rows = pe.week_of(today), []
            for w in range(1, N_WEEKS + 1):
                ws = pe.week_start(w)
                plan = [s for s in storage.get_planned(conn, ws, ws + timedelta(days=6)) if s.kind in RUNNING_KINDS and s.status != "remplacee" and not plan_edit.is_race(s)]
                done = sum(x.duration_min for x in storage.get_done_sessions(conn, ws, min(ws + timedelta(days=6), today)) if x.sport == "course") / 60 if ws <= today else 0
                rows.append((w, ws, sum(s.duration_min for s in plan) / 60, done, sum(s.dplus_m for s in plan)))
            top_h = max(max(p, d) for _, _, p, d, _ in rows) or 1
            out = ""
            for w, ws, p, d, up in rows:
                race = ws <= RACE_DATE <= ws + timedelta(days=6)
                tip = f"Semaine {w}, du {ws:%d/%m} au {ws + timedelta(days=6):%d/%m}\n" + (RACE_NAME if race else f"Prévu : {_fr(p)} h et {theme.nb(up)} m") + (f"\nFait : {_fr(d)} h" if d else "")
                h = max(p, d)
                out += (f'<button type="button" class="{"now " if w == now else ""}{"race" if race else ""}" data-w="{w}" data-tip="{tip}" aria-label="{tip}">'
                        f'<i style="height:{100 if race else h / top_h * 100:.0f}px"><i style="height:{d / h * 100 if h and not race else 0:.0f}%"></i></i><span>{w}</span></button>')
            for ph in dict.fromkeys(pe.phase_of_week(w) for w in range(1, N_WEEKS + 1)):
                ws_ = [w for w in range(1, N_WEEKS + 1) if pe.phase_of_week(w) == ph]
                out += f'<div class="ph{" on" if now in ws_ else ""}{" s" if len(ws_) < 3 else ""}" style="grid-column:span {len(ws_)}" title="{pe.PHASE_LABEL[ph]}">{pe.PHASE_LABEL[ph]}</div>'
            return f'<div class="drv">{out}</div>'

        def redraw():
            view.set_content(overview())
            mod = modified_ids()
            for w in cells:
                cells[w].set_content(week_html(w, mod))
                sums[w].set_text(week_sum(w))
            top.refresh()

        # ---------- résultat d'une action : fait, ou avertissement qu'on peut assumer
        def warn_body(msgs, again):
            can = again and not plan_edit.blocking(msgs)
            with ui.column().classes("dr-alert bad gap-1 mt-3"):
                for m in msgs:
                    ui.label(m)
                if can:
                    ui.label("C'est une limite anti-blessure. Tu peux passer outre, c'est toi qui décides.").classes("dr-small")
            if can:
                theme.btn("Garder quand même", again, "danger").classes("mt-2")

        def outcome(msgs: list[str], ok: str, again, box=None) -> bool:
            if not msgs:
                ui.notify(ok, type="positive")
                redraw()
                return True
            if box is not None:
                box.clear()
                with box:
                    warn_body(msgs, again)
                return False
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-1").style("max-width:460px;width:100%"):
                ui.label("Attention").classes("dr-h")

                def go():
                    dlg.close()
                    again()

                warn_body(msgs, go)
                theme.btn("Laisser comme avant", dlg.close, "ghost").classes("mt-2")
            dlg.open()
            return False

        # ---------- fiche d'une séance
        def open_session(sid: int):
            s = storage.get_planned_by_id(conn, sid)
            if not s:
                redraw()
                return
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:560px;width:100%"):
                ui.label(f"{_jour(s.day).capitalize()}, {STATUS_FR[s.status]}").classes("dr-label dr-ocre")
                if s.status in ("prevue", "remplacee") and s.day >= today_fn() and not plan_edit.is_race(s) \
                        and not plan_edit.is_linked(s):
                    form(dlg, s)
                else:
                    ui.label(s.title).classes("dr-h")
                    if art := dessin(s):
                        ui.html(art, sanitize=False).classes("w-full my-2")
                    ui.label(s.description).classes("dr-small")
                    ui.label(f"{s.duration_min} min, {theme.INTENSITY_FR.get(s.intensity, s.intensity)}"
                             + (f", {s.dplus_m} m D+" if s.dplus_m else "")).style("font-weight:700")
                    if plan_edit.is_race(s):
                        ui.label("Le jour de la course ne se modifie pas.").classes("dr-muted dr-small")
                    if plan_edit.is_linked(s):
                        theme.btn("Modifier dans Courses", lambda: ui.navigate.to("/courses")).classes("mt-2")
                    theme.btn("Fermer", dlg.close, "ghost").classes("mt-2")
                if montre.possible(s, today_fn()) or montre.envoi_de(conn, s.id):
                    ui.separator().classes("mt-2")
                    ui.label("Sur la montre : la séance telle qu'elle est enregistrée.").classes("dr-muted dr-small")
                    mv.controls(conn, s, today_fn, lambda: (dlg.close(), open_session(s.id)), big=False)
                hist = [c for c in storage.get_changes(conn, datetime(2000, 1, 1)) if c.session_id == s.id]
                if hist:
                    with ui.expansion("Ce qui a changé").classes("w-full dr-label"):
                        for c in reversed(hist[-8:]):
                            ui.label(f"{c.created_at:%d/%m à %H:%M}, par {WHO.get(c.author, c.author)} : {c.reason}") \
                                .classes("dr-muted dr-small")
            dlg.open()

        def add_session(day: date):
            s = PlannedSession(None, day, pe.week_of(day), "", "footing", "Footing facile", 40, 0, "facile",
                               "40' en endurance, aisance respiratoire.")
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:560px;width:100%"):
                ui.label(f"Ajouter une séance, {_jour(day)}").classes("dr-label dr-ocre")
                form(dlg, s)
            dlg.open()

        def form(dlg, s: PlannedSession):
            title = ui.input("Nom", value=s.title).props("outlined dense").classes("w-full")
            with ui.row().classes("w-full gap-2 no-wrap"):
                kind = ui.select(dict(KIND_FR), value=s.kind, label="Type").props("outlined dense").classes("w-1/2")
                day = ui.input("Jour", value=s.day.isoformat()).props(
                    f'outlined dense type=date min={max(today_fn(), PLAN_START).isoformat()} max={RACE_DATE.isoformat()}') \
                    .classes("w-1/2")
            with ui.row().classes("w-full gap-2 no-wrap"):
                dur = ui.number("Durée", value=s.duration_min, min=5, max=900, step=5, suffix="min") \
                    .props("outlined dense").classes("w-1/2")
                dp = ui.number("D+", value=s.dplus_m, min=0, max=6000, step=50, suffix="m").props("outlined dense") \
                    .classes("w-1/2")
            progs = {p.id: p for p in muscu.programmes(conn)}
            linked = muscu.programme_de(conn, s)
            which = ui.select({i: p.nom for i, p in progs.items()}, value=linked.id if linked else None, label="Quelle séance de muscu ?") \
                .props("outlined dense").classes("w-full").bind_visibility_from(kind, "value", value="muscu")
            ui.label("Intensité").classes("dr-label mt-1")
            inten = ui.toggle(dict(INT_FR), value=s.intensity) \
                .props("unelevated no-caps toggle-color=primary toggle-text-color=white")
            desc = ui.textarea("Contenu", value=s.description).props("outlined dense autogrow").classes("w-full mt-1")
            box = ui.column().classes("w-full gap-0")
            auto = {"title": s.title, "desc": s.description}   # textes d'origine ou proposés, donc remplaçables

            def on_kind():
                """Nouveau type : propose un nom et un contenu, sans écraser ce que l'athlète a écrit."""
                try:
                    t, d, i = pe._desc(kind.value, pe.phase_of_week(min(max(pe.week_of(s.day), 1), N_WEEKS)),
                                       int(dur.value or 40))
                except ValueError:
                    t, d, i = KIND_FR[kind.value], "", KIND_INTENSITY.get(kind.value, "facile")
                inten.value = i
                if title.value == auto["title"]:
                    title.value = auto["title"] = t
                if desc.value == auto["desc"]:
                    desc.value = auto["desc"] = d

            kind.on_value_change(on_kind)

            def on_muscu():
                p = progs.get(which.value)
                if p:
                    title.value = auto["title"] = muscu.titre(p)
                    desc.value = auto["desc"] = muscu.description(p)
                    dur.value, inten.value = p.minutes, "modere"

            which.on_value_change(on_muscu)

            def submit(force: bool = False):
                try:
                    d = date.fromisoformat(day.value or "")
                except ValueError:
                    box.clear()
                    with box:
                        ui.label("Choisis un jour.").classes("dr-alert bad mt-3")
                    return
                n = replace(s, day=d, kind=kind.value, title=(title.value or "").strip(), duration_min=int(dur.value or 0),
                            dplus_m=int(dp.value or 0), intensity=inten.value, description=(desc.value or "").strip())
                if s.id is None:
                    msgs = plan_edit.add(conn, n.day, n.kind, n.title, n.duration_min, n.dplus_m, n.intensity, n.description,
                                         force, today_fn())
                else:
                    msgs = plan_edit.save(conn, n, force, today_fn())
                if outcome(msgs, "Séance ajoutée" if s.id is None else "Séance enregistrée", lambda: submit(True), box):
                    dlg.close()

            def remove(force: bool = False):
                msgs = plan_edit.delete(conn, s.id, force, today_fn())
                if outcome(msgs, "Séance supprimée. Tu peux annuler en haut de la page.", lambda: remove(True), box):
                    dlg.close()

            with ui.row().classes("w-full gap-2 mt-3"):
                theme.btn("Ajouter" if s.id is None else "Enregistrer", lambda: submit())
                theme.btn("Fermer", dlg.close, "ghost")
                if s.id is not None and s.status == "prevue":
                    ui.space()
                    theme.btn("Supprimer", lambda: remove(), "ghost")

        # ---------- glisser-déposer
        def do_move(sid: int, day: date, swap: bool, force: bool = False):
            outcome(plan_edit.move(conn, sid, day, swap, force, today_fn()),
                    "Séances échangées" if swap else f"Séance déplacée au {_jour(day)}",
                    lambda: do_move(sid, day, swap, True))

        def on_move(e):
            a = _arg(e)
            try:
                sid, day = int(a["id"]), date.fromisoformat(a["day"])
            except (KeyError, TypeError, ValueError):
                return
            s = storage.get_planned_by_id(conn, sid)
            there = [x for x in storage.get_planned(conn, day, day) if x.status == "prevue" and x.id != sid]
            if not s or not there:
                do_move(sid, day, False)
                return
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-3").style("max-width:460px;width:100%"):
                ui.label(f"Il y a déjà une séance {_jour(day)}").classes("dr-h")
                ui.label(f"« {' » et « '.join(x.title for x in there)} ». Que fais-tu de « {s.title} » ?").classes("dr-small")

                def choose(swap):
                    dlg.close()
                    do_move(sid, day, swap)

                theme.btn(f"Échanger avec le {_jour(s.day)}", lambda: choose(True))
                theme.btn("Faire les deux le même jour", lambda: choose(False), "ghost")
                theme.btn("Ne rien changer", dlg.close, "ghost")
            dlg.open()

        def on_add(e):
            try:
                day = date.fromisoformat(_arg(e)["day"])
            except (KeyError, TypeError, ValueError):
                return
            add_session(day)

        def on_open(e):
            try:
                sid = int(_arg(e)["id"])
            except (KeyError, TypeError, ValueError):
                return
            open_session(sid)

        # ---------- haut de page
        def undo():
            ok, msg = plan_edit.undo_last(conn, today_fn())
            ui.notify(msg, type="positive" if ok else "warning")
            redraw()

        def restore(force: bool = False):
            outcome(plan_edit.restore_softened(conn, today_fn(), force), "Séances d'origine remises", lambda: restore(True))

        @ui.refreshable
        def top():
            soft = plan_edit.softened(conn, today_fn())
            if soft:
                last = next((p for p in sante.list_pains(conn) if p.resolved_day), None)
                with ui.column().classes("dr-panel now gap-2 mb-4"):
                    ui.label("1 séance a été allégée à cause d'une douleur" if len(soft) == 1 else
                             f"{len(soft)} séances ont été allégées à cause d'une douleur").classes("dr-h")
                    if last:
                        ui.label(f"{last.label}, {last.intensity}/10, marquée guérie le {last.resolved_day:%d/%m}. "
                                 + ("Elle avait le niveau « avis d'un pro » ou plus : remets ces séances seulement si tu cours "
                                    "sans douleur et après avoir demandé conseil à un médecin ou un kiné."
                                    if last.level in ("orange", "rouge") else
                                    "Remets ces séances si tu cours sans aucune gêne.")).classes("dr-small")
                    else:
                        ui.label("Cette douleur n'est plus dans ton historique. Tu peux remettre tes séances.").classes("dr-small")
                    ui.label("À l'origine : " + ", ".join(f"{o.title} ({o.day:%d/%m})" for _, o in soft[:6])
                             + ("…" if len(soft) > 6 else ".")).classes("dr-small dr-muted")
                    theme.btn("Remettre les séances d'origine", lambda: restore()).classes("mt-1")
            with ui.row().classes("gap-2 mb-2"):
                if plan_edit.can_undo(conn):
                    theme.btn("Annuler mon dernier changement", undo, "ghost")
                theme.btn("Ajouter à mon agenda (.ics)", lambda: ui.navigate.to("/plan.ics", new_tab=True), "ghost")
            ui.html('<div class="dr-legend"><i style="background:var(--or);border-radius:0;transform:rotate(45deg)"></i>séance dure<i style="background:var(--encre)"></i>séance modifiée'
                    "<span>Clique un jour de repos pour ajouter une séance.</span></div><div class=\"dr-legend mt-1\">"
                    + "".join(f'<b><i class="t" style="background:{c}"></i>{n}</b>' for n, c in theme.SEANCE_LEG) + "</div>", sanitize=False).classes("mb-2")

        with theme.page("Plan", "Plan sur 20 semaines",
                        "Clique une séance pour la modifier, ou glisse-la vers un autre jour."):
            with theme.panel("mb-4"):
                ui.label("Temps de course par semaine").classes("dr-h2")
                ui.label("En or, ce que tu as fait. Clique une semaine pour y aller.").classes("dr-muted dr-small mb-1")
                view = ui.html(overview(), sanitize=False).classes("w-full")
            top()
            mod = modified_ids()
            current_phase, box, today = None, None, today_fn()
            for w in range(1, N_WEEKS + 1):
                phase = pe.phase_of_week(w)
                if phase != current_phase:
                    current_phase = phase
                    first = [x for x in range(1, N_WEEKS + 1) if pe.phase_of_week(x) == phase]
                    a, z = pe.week_start(first[0]), pe.week_start(first[-1]) + timedelta(days=6)
                    near = first[0] <= min(max(pe.week_of(today), 1), N_WEEKS) <= first[-1]
                    name = f"{pe.PHASE_LABEL[phase]}, semaine{'s' if len(first) > 1 else ''} {first[0]}" + (f" à {first[-1]}" if len(first) > 1 else "")
                    with ui.expansion(name, caption=f"Du {a:%d/%m} au {z:%d/%m}" + (", en cours" if a <= today <= z else ", terminée" if z < today else ""),
                                      value=near).classes("dr-phase w-full"):
                        box = ui.element("div").classes("dr-grid halves")
                ws = pe.week_start(w)
                is_now = ws <= today <= ws + timedelta(days=6)
                with box, ui.column().classes("dr-panel gap-0" + f" dr-s{w}" + (" now" if is_now else "")):
                    with ui.row().classes("w-full justify-between items-baseline no-wrap"):
                        ui.label(f"Semaine {w}" + (" (en cours)" if is_now else "")).classes("dr-h2")
                        ui.label(f"du {ws:%d/%m} au {ws + timedelta(days=6):%d/%m}").classes("dr-muted dr-small")
                    sums[w] = ui.label(week_sum(w)).classes("dr-muted dr-small mt-1 mb-3")
                    cells[w] = ui.html(week_html(w, mod), sanitize=False).classes("dr-week")
        if seance:
            ui.timer(0.5, lambda: open_session(seance), once=True)
        ui.on("dr_plan_open", on_open)
        ui.on("dr_plan_add", on_add)
        ui.on("dr_plan_move", on_move)
        v = int((theme.STYLE.parent / "plan.js").stat().st_mtime)
        ui.add_body_html(f'<script src="/dr/plan.js?v={v}" defer></script>')
