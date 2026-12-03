"""Pages « Muscu » : créer ses séances, les faire série par série, les placer dans le plan, suivre sa progression."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

from fastapi.responses import RedirectResponse
from nicegui import app, ui

from datarun import adapt, journal, muscu, plan_edit, storage
from datarun.config import PLAN_START, RACE_DATE
from datarun.muscu import Exo, Programme, Serie
from datarun.ui import theme

JOURS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]


def _errors(box, msgs: list[str]) -> None:
    box.clear()
    with box:
        for m in msgs:
            ui.label(m).classes("dr-alert bad mt-2")


def _int(v, default: int = 0) -> int:
    return default if v in (None, "") else int(v)


def build(conn_factory, today_fn) -> None:
    @app.get("/renfo")
    def old_address():
        return RedirectResponse("/muscu")

    def now() -> datetime:
        return datetime.combine(today_fn(), datetime.now().time())

    # ================================================================ mes séances
    @ui.page("/muscu")
    def muscu_page():
        conn = conn_factory()

        def begin(p: Programme):
            d = muscu.draft(conn)
            if d is None:
                muscu.start(conn, p.id, now())
                ui.navigate.to("/muscu/seance")
                return
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-3").style("max-width:440px;width:100%"):
                ui.label("Tu as déjà une séance en cours").classes("dr-h")
                ui.label(f"« {d.nom} », commencée le {d.debut:%d/%m à %H:%M}.").classes("dr-small")

                def restart():
                    muscu.start(conn, p.id, now())
                    ui.navigate.to("/muscu/seance")

                theme.btn("Reprendre celle en cours", lambda: ui.navigate.to("/muscu/seance"))
                theme.btn(f"L'abandonner et commencer « {p.nom} »", restart, "ghost")
            dlg.open()

        # ---------- créer / modifier
        def edit(p: Programme):
            rows: list[Exo] = [replace(e) for e in p.exos] or [Exo("")]
            with ui.dialog().props("persistent") as dlg, ui.card().classes("p-6 gap-2").style("max-width:780px;width:100%"):
                ui.label("Modifier la séance" if p.id else "Créer une séance de muscu").classes("dr-h")
                with ui.row().classes("w-full gap-2 no-wrap mt-1"):
                    nom = ui.input("Nom de la séance", value=p.nom, placeholder="Jambes lourdes").props("outlined dense").classes("grow")
                    minutes = ui.number("Durée", value=p.minutes, min=5, max=240, step=5, suffix="min").props("outlined dense") \
                        .style("width:130px")
                jambes = ui.checkbox("Elle fatigue les jambes (l'appli te préviendra si tu la mets la veille d'une séance dure)",
                                     value=p.jambes).props("dense").classes("dr-small")
                ui.label("Exercices").classes("dr-h2 mt-2")
                lst = ui.column().classes("w-full gap-3")

                def draw():
                    lst.clear()
                    with lst:
                        for i, e in enumerate(rows):
                            row(i, e)

                def swap(i: int, j: int):
                    if 0 <= j < len(rows):
                        rows[i], rows[j] = rows[j], rows[i]
                        draw()

                def drop(i: int):
                    rows.pop(i)
                    draw()

                def row(i: int, e: Exo):
                    with ui.element("div").classes("drm-exo"):
                        with ui.row().classes("w-full gap-1 no-wrap items-center"):
                            ui.input(f"Exercice {i + 1}", value=e.nom, autocomplete=muscu.EXERCICES,
                                     on_change=lambda ev: setattr(e, "nom", ev.value or "")).props("outlined dense").classes("grow")
                            ui.button(icon="arrow_upward", on_click=lambda: swap(i, i - 1)).props('flat dense round aria-label="Monter"')
                            ui.button(icon="arrow_downward", on_click=lambda: swap(i, i + 1)).props('flat dense round aria-label="Descendre"')
                            ui.button(icon="close", on_click=lambda: drop(i)).props('flat dense round aria-label="Retirer"')
                        with ui.element("div").classes("drm-fields mt-2"):
                            ui.number("Séries", value=e.series, min=1, max=12,
                                      on_change=lambda ev: setattr(e, "series", _int(ev.value))).props("outlined dense")
                            ui.number("Par série", value=e.reps, min=1, max=1000,
                                      on_change=lambda ev: setattr(e, "reps", _int(ev.value))).props("outlined dense")
                            ui.select(dict(muscu.UNITES), value=e.unite, on_change=lambda ev: setattr(e, "unite", ev.value)) \
                                .props("outlined dense")
                            ui.number("Charge", value=e.kg, min=0, max=500, step=2.5, suffix="kg",
                                      on_change=lambda ev: setattr(e, "kg", ev.value if ev.value not in (None, "") else None)) \
                                .props("outlined dense")
                        with ui.row().classes("w-full gap-3 items-center mt-1"):
                            ui.checkbox("Par côté", value=e.par_cote, on_change=lambda ev: setattr(e, "par_cote", ev.value)) \
                                .props("dense").classes("dr-small")
                            ui.input("Consigne (facultatif)", value=e.note, on_change=lambda ev: setattr(e, "note", ev.value or "")) \
                                .props("dense borderless").classes("grow")

                draw()

                def add_row():
                    rows.append(Exo(""))
                    draw()

                theme.btn("Ajouter un exercice", add_row, "ghost")
                box = ui.column().classes("w-full gap-0")

                def ok():
                    msgs = muscu.save_programme(conn, Programme(p.id, nom.value or "", _int(minutes.value), p.pourquoi, rows, jambes.value))
                    if msgs:
                        _errors(box, msgs)
                        return
                    dlg.close()
                    ui.notify("Séance enregistrée", type="positive")
                    cards.refresh()

                with ui.row().classes("gap-2 mt-3"):
                    theme.btn("Enregistrer", ok)
                    theme.btn("Annuler", dlg.close, "ghost")
            dlg.open()

        # ---------- placer dans le plan
        def plan(p: Programme):
            first = max(today_fn(), PLAN_START)
            st = {"days": {5}, "weeks": 1}
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:540px;width:100%"):
                ui.label(f"Mettre « {p.nom} » dans mon plan").classes("dr-h")
                ui.label("Quels jours ?").classes("dr-label mt-2")
                btns = {}
                with ui.element("div").classes("drm-days"):
                    for i, j in enumerate(JOURS):
                        btns[i] = ui.button(j, on_click=lambda _=None, i=i: toggle(i), color=None).props("flat no-caps")
                with ui.row().classes("w-full gap-2 no-wrap mt-2"):
                    start = ui.input("À partir du", value=first.isoformat()).props(
                        f"outlined dense type=date min={first.isoformat()} max={RACE_DATE.isoformat()}").classes("w-1/2")
                    weeks = ui.select({1: "1 semaine", 2: "2 semaines", 4: "4 semaines", 8: "8 semaines", 20: "Jusqu'à la course"},
                                      value=4, label="Pendant").props("outlined dense").classes("w-1/2")
                info = ui.column().classes("w-full gap-1 mt-1")
                box = ui.column().classes("w-full gap-0")

                def days() -> list[date]:
                    try:
                        d0 = max(date.fromisoformat(start.value or ""), first)
                    except ValueError:
                        return []
                    return muscu.jours(d0, st["days"], weeks.value)

                def toggle(i: int):
                    st["days"] ^= {i}
                    show()

                def show():
                    for i, b in btns.items():
                        b.classes(add="on" if i in st["days"] else "", remove="" if i in st["days"] else "on")
                    ds = days()
                    info.clear()
                    with info:
                        if ds:
                            ui.label(f"{len(ds)} séance{'s' if len(ds) > 1 else ''}, "
                                     + (f"le {ds[0]:%d/%m}" if len(ds) == 1 else f"du {ds[0]:%d/%m} au {ds[-1]:%d/%m}")
                                     + ". Les séances « Muscu » déjà prévues ces jours-là sont remplacées par celle-ci.").classes("dr-small")
                        for a in muscu.alertes(conn, p, ds):
                            ui.label(a).classes("dr-alert mt-1")
                        if len(st["days"]) > 3:
                            ui.label("Plus de 3 muscus par semaine avec ton volume de course, c'est beaucoup : commence par 2.") \
                                .classes("dr-alert mt-1")

                start.on_value_change(show)
                weeks.on_value_change(show)
                show()

                def ok(force: bool = False):
                    msgs = muscu.schedule(conn, p, days(), force, today_fn())
                    if msgs:
                        _errors(box, msgs)
                        if not plan_edit.blocking(msgs) and days():
                            with box:
                                theme.btn("Garder quand même", lambda: ok(True), "danger").classes("mt-2")
                        return
                    dlg.close()
                    ui.notify("C'est dans ton plan. Tu peux annuler sur la page Plan.", type="positive")
                    week.refresh()

                with ui.row().classes("gap-2 mt-3"):
                    theme.btn("Mettre dans mon plan", lambda: ok())
                    theme.btn("Fermer", dlg.close, "ghost")
            dlg.open()

        def ask_delete(p: Programme):
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:440px;width:100%"):
                ui.label(f"Supprimer « {p.nom} » ?").classes("dr-h")
                ui.label("Tes séances déjà faites et celles placées dans ton plan restent.").classes("dr-small")

                def ok():
                    muscu.delete_programme(conn, p.id)
                    dlg.close()
                    cards.refresh()

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Supprimer", ok, "danger")
                    theme.btn("Garder", dlg.close, "ghost")
            dlg.open()

        def copy(p: Programme):
            edit(muscu.duplicate(conn, p.id))
            cards.refresh()

        # ---------- blocs
        @ui.refreshable
        def week():
            today = today_fn()
            ws = today - timedelta(days=today.weekday())
            n = len([s for s in storage.get_done_sessions(conn, ws, ws + timedelta(days=6)) if s.sport == "muscu"])
            nxt = [s for s in storage.get_planned(conn, today, today + timedelta(days=13)) if s.kind == "muscu" and s.status == "prevue"][:4]
            d = muscu.draft(conn)
            if d:
                with ui.column().classes("dr-panel now gap-1 mb-4"):
                    ui.label(f"Séance en cours : {d.nom}").classes("dr-h")
                    ui.label(f"Commencée le {d.debut:%d/%m à %H:%M}. Rien n'est perdu.").classes("dr-small")
                    theme.btn("Reprendre", lambda: ui.navigate.to("/muscu/seance")).classes("mt-2")
            with ui.element("div").classes("dr-grid halves"):
                with theme.panel():
                    ui.label("Cette semaine").classes("dr-label")
                    with ui.row().classes("items-baseline gap-3 mt-1"):
                        ui.label(str(n)).classes("dr-num n-l " + ("dr-sapin" if n >= 2 else "dr-ocre"))
                        ui.label("séance de muscu faite" if n == 1 else "séances de muscu faites").classes("dr-small")
                    ui.label("Vise 2 par semaine, celle du club comprise.").classes("dr-muted dr-small mt-1")
                with theme.panel():
                    ui.label("À venir").classes("dr-label")
                    if not nxt:
                        ui.label("Aucune muscu prévue dans les 2 semaines.").classes("dr-small mt-2")
                    for s in nxt:
                        p = muscu.programme_de(conn, s)
                        with ui.row().classes("w-full items-center justify-between no-wrap mt-1"):
                            ui.label(f"{JOURS[s.day.weekday()]} {s.day:%d/%m}, {s.title}" + ("" if p else " (à choisir)")).classes("dr-small")
                            if p and s.day == today:
                                ui.button("Commencer", on_click=lambda _=None, p=p: begin(p)).props("flat dense no-caps")

        @ui.refreshable
        def cards():
            with ui.element("div").classes("dr-grid halves"):
                for p in muscu.programmes(conn):
                    with theme.panel():
                        with ui.row().classes("w-full justify-between items-start no-wrap"):
                            ui.label(p.nom).classes("dr-h")
                            with ui.button(icon="more_horiz", color=None).props('flat dense round aria-label="Autres actions"'), ui.menu():
                                ui.menu_item("Modifier", on_click=lambda _=None, p=p: edit(p))
                                ui.menu_item("Dupliquer", on_click=lambda _=None, p=p: copy(p))
                                ui.menu_item("Supprimer", on_click=lambda _=None, p=p: ask_delete(p))
                        ui.label(f"{p.minutes} min, {len(p.exos)} exercices" + (", fatigue les jambes" if p.jambes else "")) \
                            .classes("dr-muted dr-small")
                        if p.pourquoi:
                            ui.label(p.pourquoi).classes("dr-small mt-2")
                        with ui.element("div").classes("drm-list mt-3"):
                            for e in p.exos:
                                ui.label(e.nom + (f" ({e.note})" if e.note else ""))
                                ui.label(e.texte()).classes("dr-muted dr-tab")
                        with ui.row().classes("gap-2 mt-4"):
                            theme.btn("Commencer", lambda _=None, p=p: begin(p))
                            theme.btn("Mettre dans mon plan", lambda _=None, p=p: plan(p), "ghost")

        @ui.refreshable
        def progress():
            names = muscu.exercices_faits(conn)
            logs = muscu.seances_faites(conn)
            with ui.element("div").classes("dr-grid halves mt-6"):
                with theme.panel():
                    ui.label("Ma progression").classes("dr-h2")
                    if not names:
                        ui.label("Fais ta première séance avec « Commencer » : tes charges et tes répétitions apparaîtront ici.") \
                            .classes("dr-muted dr-small mt-2")
                    else:
                        chart = ui.column().classes("w-full gap-0")

                        def draw(name: str):
                            chart.clear()
                            pts = muscu.progression(conn, name)
                            loaded = any(x.kg for x in pts)
                            o = theme.echart_base()
                            o["xAxis"]["data"] = [f"{x.day:%d/%m}" for x in pts]
                            o["yAxis"].update({"name": "kg" if loaded else "meilleure série", "scale": True})
                            o["series"] = [{"name": "Charge la plus lourde" if loaded else "Meilleure série", "type": "line", "smooth": 0.3,
                                            "data": [x.kg if loaded else x.reps for x in pts], "color": theme.OCRE, "symbol": "circle",
                                            "symbolSize": 9}]
                            with chart:
                                ui.echart(o).classes("w-full").style("height:240px")

                        ui.select(names, value=names[0], on_change=lambda e: draw(e.value)).props("outlined dense").classes("w-full mt-2")
                        draw(names[0])
                with theme.panel():
                    ui.label("Dernières séances").classes("dr-h2")
                    if not logs:
                        ui.label("Aucune pour l'instant.").classes("dr-muted dr-small mt-2")
                    for s in logs[:6]:
                        with ui.expansion(f"{s.day:%d/%m}, {s.nom}").classes("w-full"):
                            for e in s.exos:
                                unit = "" if e.unite == "reps" else f" {e.unite}"
                                ui.label(f"{e.nom} : " + ", ".join(f"{x.reps}{unit}" + (f" à {muscu.kg_fr(x.kg)}" if x.kg else "") for x in e.series)) \
                                    .classes("dr-small")
                            bits = ([f"{s.volume:,.0f} kg soulevés".replace(",", " ")] if s.volume else []) + ([f"effort {s.rpe}/10"] if s.rpe else [])
                            ui.label(", ".join(bits)).classes("dr-muted dr-small mt-1")
                            if s.group_id < 0:
                                def remove(_=None, gid=s.group_id):
                                    journal.delete_manual_session(conn, gid)
                                    progress.refresh()
                                    week.refresh()

                                ui.button("Supprimer cette séance", on_click=remove).props("flat dense no-caps").classes("mt-1")

        with theme.page("Muscu", "Muscu", "Crée tes séances, fais-les série par série et garde tes charges d'une fois sur l'autre."):
            week()
            with ui.row().classes("w-full items-center justify-between mt-6 mb-3"):
                ui.label("Mes séances").classes("dr-h")
                theme.btn("Créer une séance", lambda: edit(Programme(None, "", 45, "", [], False)))
            cards()
            progress()
            ui.label("Douleur pendant un exercice : arrête-le et signale-la sur la page Corps.").classes("dr-faint dr-small mt-4")

    # ================================================================ séance en direct
    @ui.page("/muscu/seance")
    def live_page():
        conn = conn_factory()
        d = muscu.draft(conn)
        if d is None:
            with theme.page("Muscu", "Aucune séance en cours", "Choisis une séance pour commencer."):
                theme.btn("Voir mes séances", lambda: ui.navigate.to("/muscu"))
            return

        def save():
            muscu.save_draft(conn, d)
            total = sum(len(e.series) for e in d.exos)
            done = sum(s.fait for e in d.exos for s in e.series)
            bar.set_content(theme.meter(done, total) or "")
            count.set_text(f"{done} série{'s' if done > 1 else ''} sur {total}")

        @ui.refreshable
        def body():
            for i, e in enumerate(d.exos):
                with theme.panel("mb-4"):
                    with ui.row().classes("w-full justify-between items-start no-wrap"):
                        ui.label(e.nom).classes("dr-h")
                        ui.label(e.cible).classes("dr-muted dr-small")
                    if e.note:
                        ui.label(e.note[0].upper() + e.note[1:]).classes("dr-small")
                    if e.dernier:
                        ui.label(f"La dernière fois : {e.dernier}").classes("dr-muted dr-small mt-1")
                    if e.conseil:
                        ui.label(e.conseil).classes("dr-alert mt-2")
                    for j, s in enumerate(e.series):
                        line(e, j, s)
                    with ui.row().classes("gap-2 mt-2"):
                        ui.button("Série en plus", on_click=lambda _=None, e=e: more(e)).props("flat dense no-caps")
                        if len(e.series) > 1:
                            ui.button("Enlever la dernière", on_click=lambda _=None, e=e: less(e)).props("flat dense no-caps")

        def line(e: muscu.ExoFait, j: int, s: Serie):
            def put(field, v):
                setattr(s, field, (_int(v) if field == "reps" else (float(v) if v not in (None, "") else None)))
                save()

            def check():
                s.fait = not s.fait
                b.classes(add="on" if s.fait else "", remove="" if s.fait else "on")
                save()
                if s.fait:
                    rest(st["rest"])

            with ui.element("div").classes("drm-set"):
                ui.label(str(j + 1)).classes("dr-num n-m")
                ui.number({"reps": "Reps", "s": "Secondes", "m": "Mètres"}[e.unite], value=s.reps, min=0, max=1000,
                          on_change=lambda ev: put("reps", ev.value)).props("outlined dense inputmode=numeric")
                ui.number("Kg", value=s.kg, min=0, max=500, step=2.5, on_change=lambda ev: put("kg", ev.value)) \
                    .props("outlined dense inputmode=decimal")
                b = ui.button(icon="check", on_click=check, color=None).props('flat round aria-label="Série faite"') \
                    .classes("drm-ok" + (" on" if s.fait else ""))

        def more(e):
            last = e.series[-1]
            e.series.append(Serie(last.reps, last.kg))
            save()
            body.refresh()

        def less(e):
            e.series.pop()
            save()
            body.refresh()

        def add_exo():
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:420px;width:100%"):
                ui.label("Ajouter un exercice").classes("dr-h")
                nom = ui.input("Exercice", autocomplete=muscu.EXERCICES).props("outlined dense").classes("w-full")
                unite = ui.select(dict(muscu.UNITES), value="reps").props("outlined dense").classes("w-full")

                def ok():
                    if not (nom.value or "").strip():
                        ui.notify("Donne un nom à l'exercice", type="negative")
                        return
                    e = muscu._prepare(Exo(nom.value.strip(), 3, 10 if unite.value == "reps" else 30, unite.value), muscu.seances_faites(conn))
                    d.exos.append(e)
                    dlg.close()
                    save()
                    body.refresh()

                theme.btn("Ajouter", ok).classes("mt-2")
            dlg.open()

        # ---------- repos
        st = {"rest": 90, "end": None}

        def rest(seconds: int):
            st["rest"], st["end"] = seconds, datetime.now() + timedelta(seconds=seconds)
            tick()

        def tick():
            if st["end"] is None:
                return
            left = (st["end"] - datetime.now()).total_seconds()
            if left <= 0:
                st["end"] = None
                clock.set_text("C'est reparti")
                ui.run_javascript("navigator.vibrate && navigator.vibrate([200, 100, 200])")
            else:
                clock.set_text(f"Repos {int(left) // 60}:{int(left) % 60:02d}")

        # ---------- fin
        def end():
            elapsed = (now() - d.debut).total_seconds() / 60
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:460px;width:100%"):
                ui.label("Séance terminée ?").classes("dr-h")
                mins = ui.number("Durée", value=round(elapsed) if 5 <= elapsed <= 180 else d.minutes, min=1, max=300, suffix="min") \
                    .props("outlined dense").classes("w-full")
                ui.label("Effort ressenti, de 1 (très facile) à 10 (maximal)").classes("dr-label mt-2")
                rpe = ui.slider(min=1, max=10, step=1, value=6).props("markers snap label-always").classes("mt-4")
                com = ui.textarea("Commentaire").props("outlined dense autogrow").classes("w-full mt-2")
                left = sum(not s.fait for e in d.exos for s in e.series)
                if left:
                    ui.label(f"{left} série{'s' if left > 1 else ''} pas cochée{'s' if left > 1 else ''} : elles ne seront pas enregistrées.") \
                        .classes("dr-small dr-muted")
                box = ui.column().classes("w-full gap-0")

                def ok():
                    try:
                        muscu.finish(conn, d, float(mins.value or 0), int(rpe.value), com.value or "")
                    except ValueError as err:
                        _errors(box, [str(err)])
                        return
                    adapt.match_sessions(conn, today_fn())
                    ui.navigate.to("/muscu")

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Enregistrer", ok)
                    theme.btn("Continuer", dlg.close, "ghost")
            dlg.open()

        def give_up():
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:420px;width:100%"):
                ui.label("Abandonner cette séance ?").classes("dr-h")
                ui.label("Les séries cochées seront perdues.").classes("dr-small")

                def ok():
                    muscu.drop_draft(conn)
                    ui.navigate.to("/muscu")

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Abandonner", ok, "danger")
                    theme.btn("Continuer", dlg.close, "ghost")
            dlg.open()

        with theme.page("Muscu", d.nom):
            with ui.column().classes("w-full gap-0").style("max-width:640px"):
                count = ui.label().classes("dr-label")
                bar = ui.html("", sanitize=False).classes("w-full mt-2 mb-5")
                body()
                with ui.row().classes("gap-2"):
                    theme.btn("Ajouter un exercice", add_exo, "ghost")
                with ui.element("div").classes("drm-rest mt-5"):
                    clock = ui.label("Repos").classes("dr-h")
                    for s in (60, 90, 120):
                        ui.button(f"{s // 60}:{s % 60:02d}", on_click=lambda _=None, s=s: rest(s), color=None).props("flat no-caps")
                with ui.row().classes("gap-2 mt-5"):
                    theme.btn("Terminer la séance", end)
                    theme.btn("Abandonner", give_up, "ghost")
        save()
        ui.timer(1.0, tick)
