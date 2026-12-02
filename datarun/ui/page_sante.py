"""Page « Corps » : corps humain 3D (muscles, os, ligaments), signalement d'une douleur, niveau d'alerte, suivi et récupération."""
from __future__ import annotations

import json
from datetime import date, timedelta

from nicegui import ui

from datarun import analytics, anatomie, plan_edit, sante
from datarun.ui import theme


def _level_chip(level: str) -> str:
    return theme.chip(sante.LEVELS[level][0], theme.LEVEL_COLOR[level])


def build(conn_factory, today_fn) -> None:
    @ui.page("/sante")
    async def sante_page(structure: str = ""):
        conn = conn_factory()
        client = ui.context.client  # garde le client : les boutons qui appellent push_marks sont détruits avant

        def marks() -> list[dict]:
            return [{"zone": p.zone, "side": p.side or "", "level": p.level}
                    for p in sante.list_pains(conn, active_only=True)]

        async def push_marks():
            await client.run_javascript(
                f"(document.getElementById('dr-body')||{{}})._dr && "
                f"document.getElementById('dr-body')._dr.setMarks({json.dumps(marks())})", timeout=5)

        def call(js: str) -> str:
            return f"document.getElementById('dr-body')._dr&&document.getElementById('dr-body')._dr.{js}"

        with theme.page("Corps", "Où as-tu mal ?",
                        "Passe le curseur sur le corps : il zoome et te montre le muscle, l'os ou le tendon. Clique à l'endroit "
                        "qui fait mal pour adapter ton plan."):
            with ui.element("div").classes("dr-grid two body"):
                # --- corps 3D
                with ui.column().classes("gap-3 w-full"):
                    layers = "".join(f'<button type="button" data-layer="{k}" onclick="{call(f"setLayer(&quot;{k}&quot;)")}">'
                                     f'{n}</button>' for k, n in (("muscles", "Muscles"), ("os", "Os"), ("peau", "Peau")))
                    views = "".join(f'<button type="button" onclick="{call(f"setView(&quot;{k}&quot;)")}">{n}</button>'
                                    for k, n in (("face", "Face"), ("dos", "Dos"), ("droite", "Droite"), ("gauche", "Gauche")))
                    ui.html(f'''<div id="dr-body" class="dra"><div class="dra-load">Le corps se charge…</div>
 <div class="dra-tabs" role="group" aria-label="Couche affichée">{layers}</div><div class="dra-card" aria-live="polite"></div>
 <div class="dra-views" role="group" aria-label="Point de vue">{views}
  <button type="button" data-desk class="on" onclick="{call("toggleZoom(this)")}">Zoom au survol</button></div>
</div>''',
                            sanitize=False).classes("w-full")
                    ui.label("Fais glisser pour tourner. Une fois zoomé, approche le curseur du bord pour glisser le long du corps.") \
                        .classes("dr-small dr-muted dra-tip")
                    legend = "".join(theme.chip(sante.LEVELS[k][0], theme.LEVEL_COLOR[k]) for k in sante.LEVEL_ORDER)
                    ui.html(f'<div class="dr-facts">{legend}</div>', sanitize=False)
                    ui.html('<div class="dr-faint" style="font-size:12.5px">Modèle 3D : Z-Anatomy (CC BY-SA 4.0), dérivé de '
                            'BodyParts3D © The Database Center for Life Science. Auteur et licence de chaque image sur sa fiche.'
                            '</div>', sanitize=False)

                # --- formulaire / résultat
                with ui.column().classes("gap-3 w-full"):
                    side_panel = ui.column().classes("dr-panel gap-0 dr-form")
                    history = ui.column().classes("gap-3 w-full")

            with ui.element("div").classes("dr-grid halves mt-4"):
                recov = ui.column().classes("dr-panel gap-0")
                with theme.panel():
                    ui.label("Prévenir plutôt que guérir").classes("dr-h2")
                    for t in ("Un seul changement par semaine : volume, D+, nouvelle séance ou nouvelles chaussures.",
                              "Les descentes cassent les quadriceps : renfo excentrique 2 fois par semaine "
                              "(page Muscu).",
                              "Une douleur qui change ta foulée : on arrête la séance, même si elle est faible.",
                              "Moins de 7 h de sommeil plusieurs nuits de suite : allège la séance dure suivante."):
                        ui.label(t).classes("dr-small mt-2")

        def form(zone: str, side: str, structure: str = ""):
            side_panel.clear()
            name = sante.zone_label(zone, side or None)
            part = anatomie.STRUCTURES.get(structure)
            with side_panel:
                ui.label("Tu as mal ici").classes("dr-label")
                ui.label(name).classes("dr-title dr-ocre mt-1")
                if part and part[0] != name:
                    ui.label(f"Point visé : {part[0]}").classes("dr-small dr-muted mt-1")
                cur = next((x for x in sante.list_pains(conn, active_only=True) if x.zone == zone and (x.side or "") == (side or "")), None)
                if cur:
                    with ui.column().classes("dr-alert mt-3 gap-2"):
                        ui.label(f"Déjà signalée le {cur.day:%d/%m}, {cur.intensity}/10. C'est fini, ou c'était une erreur ?")
                        with ui.row().classes("gap-2"):
                            theme.btn("Guérie", lambda: resolve(cur.id))
                            theme.btn("Supprimer", lambda: ask_delete(cur), "ghost")
                    ui.label("Sinon, refais un bilan :").classes("dr-label mt-3")
                v = {"intensity": 3, "kind": "Sourde", "moment": "Pendant tout l'effort", "since": 0,
                     "evolution": "Stable", "flags": set()}
                ui.label("Intensité, de 0 (rien) à 10 (insupportable)").classes("dr-label mt-4")
                with ui.row().classes("w-full items-center no-wrap gap-3"):
                    val = ui.label("3").classes("dr-num n-m dr-ocre").style("min-width:42px")
                    ui.slider(min=0, max=10, step=1, value=3,
                              on_change=lambda e: (v.__setitem__("intensity", int(e.value)),
                                                   val.set_text(str(int(e.value))))) \
                        .props("color=primary markers snap").classes("w-full")
                ui.label("Type de douleur").classes("dr-label mt-3")
                ui.select(sante.KINDS, value="Sourde", on_change=lambda e: v.__setitem__("kind", e.value)) \
                    .props("outlined dense").classes("w-full")
                ui.label("Quand est-ce qu'elle apparaît ?").classes("dr-label mt-3")
                ui.select(sante.MOMENTS, value="Pendant tout l'effort",
                          on_change=lambda e: v.__setitem__("moment", e.value)).props("outlined dense").classes("w-full")
                with ui.row().classes("w-full gap-3 no-wrap mt-3"):
                    with ui.column().classes("gap-1 w-1/2"):
                        ui.label("Depuis (jours)").classes("dr-label")
                        ui.number(value=0, min=0, max=365, step=1,
                                  on_change=lambda e: v.__setitem__("since", int(e.value or 0))) \
                            .props("outlined dense").classes("w-full")
                    with ui.column().classes("gap-1 w-1/2"):
                        ui.label("Évolution").classes("dr-label")
                        ui.select(sante.EVOLUTIONS, value="Stable",
                                  on_change=lambda e: v.__setitem__("evolution", e.value)) \
                            .props("outlined dense").classes("w-full")
                ui.label("Signes associés").classes("dr-label mt-3")
                with ui.column().classes("gap-0"):
                    for k, lab in sante.FLAGS.items():
                        ui.checkbox(lab, on_change=lambda e, k=k: v["flags"].add(k) if e.value else
                                    v["flags"].discard(k)).props("dense").classes("dr-small")
                note = ui.input("Note (facultatif)").props("outlined dense").classes("w-full mt-3")
                with ui.row().classes("gap-2 mt-4"):
                    theme.btn("Évaluer et enregistrer", lambda: submit(zone, side, v, note.value, structure))
                    theme.btn("Annuler", reset, "ghost")

        def show_result(t: sante.Triage, msgs: list[str], name: str):
            side_panel.clear()
            col = theme.LEVEL_COLOR[t.level]
            with side_panel:
                ui.label(name).classes("dr-label")
                with ui.row().classes("items-center gap-3 mt-1 no-wrap"):
                    ui.html(f'<div style="width:20px;height:20px;border-radius:50%;background:{col}"></div>', sanitize=False)
                    ui.label(t.title).classes("dr-title").style(f"color:{col}")
                ui.label(t.summary).classes("dr-h2 mt-2")
                if t.urgent_call:
                    ui.label("Urgence : 15 (SAMU) ou 112").classes("dr-alert bad mt-3").style("font-weight:700")
                ui.label("Pourquoi ce niveau").classes("dr-label mt-4")
                for r in t.reasons:
                    ui.label(f"– {r}").classes("dr-small mt-1")
                ui.label("Que faire").classes("dr-label mt-4")
                for a in t.actions:
                    ui.label(a).classes("dr-small mt-2")
                ui.label("Ton plan").classes("dr-label mt-4")
                for m in msgs:
                    ui.label(m).classes("dr-alert mt-2")
                ui.label(sante.DISCLAIMER).classes("dr-faint dr-small mt-4")
                theme.btn("Signaler une autre zone", reset, "ghost").classes("mt-3")

        def reset():
            side_panel.clear()
            with side_panel:
                ui.label("Aucune zone choisie").classes("dr-h")
                ui.label("Clique sur le corps à l'endroit où tu as mal. Tu décris ensuite la douleur et l'appli te dit "
                         "si tu peux t'entraîner, s'il faut demander un avis ou consulter vite. Ton plan s'adapte "
                         "tout seul.").classes("dr-muted dr-small mt-2")
                ui.label("Pas un diagnostic : un niveau d'alerte basé sur des signaux reconnus.") \
                    .classes("dr-faint dr-small mt-3")

        async def submit(zone, side, v, note_txt, structure=""):
            part = anatomie.STRUCTURES.get(structure)
            note_txt = " · ".join(x for x in (f"Point visé : {part[0]}" if part else "", (note_txt or "").strip()) if x)
            p = sante.PainReport(zone, side or None, v["intensity"], v["kind"], v["moment"], v["since"],
                                 set(v["flags"]), v["evolution"], note_txt or "")
            t, msgs = sante.record_pain(conn, p, today_fn())
            show_result(t, msgs, sante.zone_label(zone, side or None))
            draw_history()
            await push_marks()

        async def resolve(pid: int):
            sante.resolve_pain(conn, pid, today_fn())
            ui.notify("Douleur marquée comme guérie", type="positive")
            reset()
            draw_history()
            await push_marks()

        async def restore_plan():
            msgs = plan_edit.restore_softened(conn, today_fn())
            if msgs:
                ui.notify("Séances pas remises : " + " ".join(msgs) + " Passe par la page Plan.", type="warning", timeout=8000)
            else:
                ui.notify("Tes séances d'origine sont remises", type="positive")

        def ask_delete(p: sante.Pain):
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:480px;width:100%"):
                ui.label("Supprimer cette douleur ?").classes("dr-h")
                ui.label(f"{p.label}, {p.intensity}/10, signalée le {p.day:%d/%m}.").classes("dr-label")
                ui.label("À faire si tu l'as signalée par erreur ou pour essayer. Elle disparaît de l'historique et ton coach n'en "
                         "tient plus compte. Si tu as vraiment eu mal et que c'est passé, garde-la et marque-la « guérie » : ça aide à "
                         "repérer une douleur qui revient.").classes("dr-small")
                back = ui.checkbox("Remettre les séances qu'elle avait allégées", value=True)

                async def go():
                    dlg.close()
                    sante.delete_pain(conn, p.id, today_fn())
                    ui.notify("Douleur supprimée", type="positive")
                    others = sante.list_pains(conn, active_only=True)
                    if back.value and others:
                        ui.notify("Une autre douleur est en cours : les séances restent allégées.", type="warning")
                    elif back.value and plan_edit.softened(conn, today_fn()):
                        await restore_plan()
                    reset()
                    draw_history()
                    await push_marks()

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Supprimer", go, "danger")
                    theme.btn("Garder", dlg.close, "ghost")
            dlg.open()

        def draw_history():
            history.clear()
            pains = sante.list_pains(conn)
            active = [p for p in pains if p.active]
            with history:
                with theme.panel():
                    ui.label("Douleurs en cours").classes("dr-h2")
                    if not active:
                        ui.label("Aucune. Continue comme ça.").classes("dr-muted dr-small mt-1")
                    for p in active:
                        with ui.element("div").classes("dr-row"):
                            with ui.column().classes("gap-0 grow"):
                                ui.label(p.label).style("font-weight:700")
                                ui.label(f"{p.intensity}/10, {p.kind.lower()}, signalée le {p.day:%d/%m}") \
                                    .classes("dr-muted dr-small")
                            ui.html(_level_chip(p.level), sanitize=False)
                            ui.button("Guérie", on_click=lambda _=None, i=p.id: resolve(i)) \
                                .props("flat dense no-caps").classes("dr-sapin")
                            ui.button("Supprimer", on_click=lambda _=None, x=p: ask_delete(x)).props("flat dense no-caps")
                    rec = sante.recurring(conn, today_fn())
                    for lab, n in rec:
                        ui.label(f"{lab} : signalée {n} fois en 4 semaines. Parles-en à ton coach ou à un kiné.") \
                            .classes("dr-alert bad mt-2")
                past = [p for p in pains if not p.active][:8]
                if past:
                    with theme.panel("quiet"):
                        ui.label("Historique").classes("dr-h2")
                        for p in past:
                            with ui.element("div").classes("dr-row dr-small"):
                                ui.label(f"{p.day:%d/%m}").classes("dr-muted dr-tab").style("min-width:44px")
                                ui.label(p.label).classes("grow")
                                ui.label(f"{p.intensity}/10").classes("dr-tab")
                                ui.label(f"guérie le {p.resolved_day:%d/%m}").classes("dr-sapin")
                                ui.button("Supprimer", on_click=lambda _=None, x=p: ask_delete(x)).props("flat dense no-caps")

        def draw_recovery():
            recov.clear()
            today = today_fn()
            cis = analytics.checkin_series(conn, today, 42)
            with recov:
                ui.label("Récupération, 6 dernières semaines").classes("dr-h2")
                ui.label("Tes check-ins : forme, fatigue et sommeil de 1 à 5.").classes("dr-muted dr-small")
                if len(cis) < 2:
                    ui.label("Fais ton check-in chaque matin (page Aujourd'hui) pour voir tes tendances ici.") \
                        .classes("dr-small mt-3")
                    return
                o = theme.echart_base()
                o["xAxis"]["data"] = [f"{c.day:%d/%m}" for c in cis]
                o["yAxis"].update({"min": 1, "max": 5, "interval": 1})
                o["series"] = [
                    {"name": "Forme", "type": "line", "smooth": 0.35, "data": [c.forme for c in cis],
                     "color": theme.SAPIN, "symbol": "circle", "symbolSize": 7},
                    {"name": "Fatigue", "type": "line", "smooth": 0.35, "data": [c.fatigue for c in cis],
                     "color": theme.BALISE, "symbol": "circle", "symbolSize": 7},
                    {"name": "Sommeil", "type": "line", "smooth": 0.35, "data": [c.sommeil for c in cis],
                     "color": theme.OCRE, "symbol": "circle", "symbolSize": 7},
                ]
                ui.echart(o).classes("w-full").style("height:240px")

        reset()
        draw_history()
        draw_recovery()

        def on_pick(e):
            a = e.args if isinstance(e.args, dict) else (e.args[0] if e.args else {})
            zone, side = a.get("zone"), a.get("side", "")
            if zone in sante.ZONES and side in ("", "droit", "gauche"):
                form(zone, side, a.get("structure", ""))
                ui.run_javascript("if (innerWidth < 980) setTimeout(() => document.querySelector('.dr-form')"
                                  ".scrollIntoView({behavior: 'smooth', block: 'start'}), 1100)")

        ui.on("dr_body_pick", on_pick)
        await ui.context.client.connected()
        v = int((theme.STYLE.parent / "anatomie.js").stat().st_mtime)
        ui.run_javascript(
            f"import('/dr/anatomie.js?v={v}').then(m => m.mount('dr-body', {{marks: {json.dumps(marks())}}}))"
            + (f".then(() => {{ const a = document.getElementById('dr-body')._dr; a.setLayer('{'os' if anatomie.STRUCTURES[structure][1] == 'Os' else 'muscles'}'); "
               f"a.focus('{structure}'); }})" if structure in anatomie.STRUCTURES else "") +
            ".catch(e => { console.error(e); const l = document.querySelector('.dra-load');"
            " if (l) l.textContent = 'Le corps 3D ne peut pas démarrer sur cet appareil.'; })")
