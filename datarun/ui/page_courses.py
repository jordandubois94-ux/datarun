"""Page « Courses » : les autres courses avant le Grand Ballon, leur place dans le plan et leurs résultats."""
from __future__ import annotations

import html
from dataclasses import replace
from datetime import date

from nicegui import ui

from datarun import courses as cs, forecast, plan_edit
from datarun.config import PLAN_START, RACE_DATE, RACE_DPLUS, RACE_KM, RACE_NAME
from datarun.ui import theme
from datarun.ui.page_course import date_fr


def _km(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _hm(m: float) -> str:
    m = int(round(m))
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


def timeline(items: list[cs.Course], today: date) -> str:
    start = min([today, PLAN_START] + [c.jour for c in items if (today - c.jour).days < 60])
    span = (RACE_DATE - start).days or 1
    x = lambda d: max(0.0, min(100.0, (d - start).days / span * 100))  # noqa: E731
    pts = [(x(today), "now", "Aujourd'hui", "")]
    pts += [(x(c.jour), "", c.nom, f"{c.jour:%d/%m}") for c in items if c.jour >= start]
    pts.append((100, "end", "Grand Ballon", f"{RACE_DATE:%d/%m}"))
    out, side = "", 0
    for px, cls, a, b in sorted(pts, key=lambda p: p[0]):
        edge = " first" if px < 6 else " last" if px > 94 else ""
        a = a if len(a) <= 18 else a[:17] + "…"
        out += (f'<div class="p {cls}{edge}" style="left:{px:.2f}%"><span class="{("up", "down")[side % 2]}"><b>{html.escape(a)}</b>'
                f'{"<br>" + b if b else ""}</span></div>')
        side += 1
    return f'<div class="drc"><div class="line"></div><div class="past" style="width:{x(today):.2f}%"></div>{out}</div>'


def build(conn_factory, today_fn) -> None:
    @ui.page("/courses")
    def courses_page():
        conn = conn_factory()

        def form(c: cs.Course | None = None):
            new = c is None
            c = c or cs.Course(None, "", max(today_fn(), PLAN_START), 20, 500)
            past = c.jour < today_fn() and not new
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:560px;width:100%"):
                ui.label("Ajouter une course" if new else c.nom).classes("dr-h")
                nom = ui.input("Nom", value=c.nom).props("outlined dense").classes("w-full")
                with ui.row().classes("w-full gap-2 no-wrap"):
                    jour = ui.input("Date", value=c.jour.isoformat()).props("outlined dense type=date").classes("w-1/2")
                    heure = ui.input("Départ", value=c.heure or "").props("outlined dense type=time").classes("w-1/2")
                with ui.row().classes("w-full gap-2 no-wrap"):
                    typ = ui.select(cs.TYPES, value=c.type, label="Type").props("outlined dense").classes("w-1/3")
                    km = ui.number("Distance", value=c.km, min=0.5, max=200, step=0.1, suffix="km").props("outlined dense").classes("w-1/3")
                    dp = ui.number("D+", value=c.dplus, min=0, max=15000, step=50, suffix="m").props("outlined dense").classes("w-1/3")
                ui.label("Son importance").classes("dr-label mt-1")
                niv = ui.toggle({k: v[0] for k, v in cs.NIVEAUX.items()}, value=c.niveau).props(
                    "unelevated no-caps toggle-color=primary toggle-text-color=white")
                ui.label().bind_text_from(niv, "value", lambda v: cs.NIVEAUX[v][1]).classes("dr-muted dr-small")
                with ui.row().classes("w-full gap-2 no-wrap items-center"):
                    th = ui.number("Objectif, heures", value=c.objectif_min // 60 if c.objectif_min else None, min=0, max=48) \
                        .props("outlined dense").classes("w-1/2")
                    tm = ui.number("minutes", value=c.objectif_min % 60 if c.objectif_min else None, min=0, max=59) \
                        .props("outlined dense").classes("w-1/2")
                if past:
                    r = c.resultat_min
                    with ui.row().classes("w-full gap-2 no-wrap items-center"):
                        rh = ui.number("Résultat, heures", value=int(r // 60) if r else None, min=0, max=48).props("outlined dense").classes("w-1/2")
                        rm = ui.number("minutes", value=round(r % 60, 2) if r else None, min=0, max=59.99).props("outlined dense").classes("w-1/2")
                lieu = ui.input("Lieu", value=c.lieu).props("outlined dense").classes("w-full")
                lien = ui.input("Lien (site, inscription)", value=c.lien).props("outlined dense").classes("w-full")
                note = ui.textarea("Notes", value=c.note).props("outlined dense autogrow").classes("w-full")
                box = ui.column().classes("w-full gap-1")

                def minutes(a, b):
                    return (a.value or 0) * 60 + (b.value or 0) or None

                def save():
                    box.clear()
                    try:
                        day = date.fromisoformat(jour.value or "")
                    except ValueError:
                        day = None
                    if day is None or not km.value:
                        with box:
                            ui.label("Indique la date et la distance.").classes("dr-alert bad")
                        return
                    goal = minutes(th, tm)
                    nc = replace(c, nom=nom.value or "", jour=day, heure=heure.value, type=typ.value, km=float(km.value),
                                 dplus=int(dp.value or 0), niveau=niv.value, objectif_min=int(goal) if goal else None,
                                 resultat_min=minutes(rh, rm) if past else c.resultat_min, lieu=lieu.value or "", lien=lien.value or "",
                                 note=note.value or "")
                    cid, msgs = cs.save(conn, nc, today_fn())
                    if cid is None:
                        with box:
                            for m in msgs:
                                ui.label(m).classes("dr-alert bad")
                        return
                    dlg.close()
                    content.refresh()
                    for m in msgs:
                        ui.notify(m, type="warning", multi_line=True)
                    if new:
                        adapt_plan(cid)
                    elif not msgs:
                        ui.notify("Course enregistrée", type="positive")

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Enregistrer", save)
                    theme.btn("Annuler", dlg.close, "ghost")
                    if not new:
                        theme.btn("Supprimer", lambda: (dlg.close(), ask_delete(c)), "danger")
            dlg.open()

        def ask_delete(c: cs.Course):
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:440px;width:100%"):
                ui.label(f"Supprimer « {c.nom} » ?").classes("dr-h")
                if c.jour >= today_fn() and cs.session(conn, c):
                    ui.label("Les séances d'origine reviennent dans ton plan." if cs.adaptee(conn, c) else
                             "Une sortie longue de 1 h 30 prend sa place dans ton plan.").classes("dr-muted")

                def go():
                    left = cs.delete(conn, c.id, today_fn())
                    dlg.close()
                    content.refresh()
                    ui.notify("Course supprimée" + (f". {left} séance(s) modifiée(s) depuis : laissées telles quelles." if left else ""), type="positive")

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Supprimer", go, "danger")
                    theme.btn("Garder", dlg.close, "ghost")
            dlg.open()

        def adapt_plan(cid: int):
            c = cs.get(conn, cid)
            lines, msgs = cs.preview(conn, c, today_fn())
            if not lines:
                ui.notify("Course ajoutée", type="positive")
                return
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:540px;width:100%"):
                ui.label("Adapter ton plan ?").classes("dr-h")
                ui.label(f"Voici ce que je changerais autour de « {c.nom} ». Tu peux l'annuler à tout moment.").classes("dr-muted")
                for m in cs.warnings(c):
                    ui.label(m).classes("dr-alert bad")
                with ui.column().classes("gap-1 w-full mt-1"):
                    for x in lines:
                        ui.label(x).classes("dr-small")
                blocked = plan_edit.blocking(msgs)
                if msgs:
                    with ui.column().classes("dr-alert bad gap-1 mt-2"):
                        for m in msgs:
                            ui.label(m)
                        if not blocked:
                            ui.label("C'est une limite anti-blessure. Tu peux passer outre, c'est toi qui décides.").classes("dr-small")

                def go():
                    bad = cs.put_in_plan(conn, cid, today_fn(), force=True)
                    dlg.close()
                    content.refresh()
                    ui.notify(bad[0] if bad else "Ton plan est adapté", type="negative" if bad else "positive")

                with ui.row().classes("gap-2 mt-2"):
                    if not blocked:
                        theme.btn("Adapter quand même" if msgs else "Adapter mon plan", go, "danger" if msgs else "")
                    theme.btn("Ne rien changer", dlg.close, "ghost")
            dlg.open()

        def card(c: cs.Course):
            today = today_fn()
            left = (c.jour - today).days
            with theme.panel():
                with ui.row().classes("w-full justify-between items-start no-wrap gap-4"):
                    with ui.column().classes("gap-1").style("min-width:0"):
                        ui.label(f"{date_fr(c.jour).capitalize()} {c.jour.year}" + (f" à {c.heure}" if c.heure else "")).classes("dr-label")
                        ui.label(c.nom).classes("dr-h")
                    with ui.column().classes("gap-0 items-end"):
                        if left >= 0:
                            ui.label(str(left) if left else "Jour J").classes("dr-num n-m")
                            if left:
                                ui.label("jour" if left == 1 else "jours").classes("dr-label")
                        elif res := cs.result(conn, c):
                            ui.label(_hm(res)).classes("dr-num n-m")
                            ui.label("résultat" if c.resultat_min else "temps de la montre").classes("dr-label")
                facts = [f"{_km(c.km)} km"] + ([f"{c.dplus} m D+"] if c.dplus else []) + [cs.TYPES[c.type], cs.NIVEAUX[c.niveau][0]] + ([c.lieu] if c.lieu else [])
                ui.html('<div class="dr-facts mt-3">' + "".join(f'<span class="dr-fact">{html.escape(x)}</span>' for x in facts) + "</div>", sanitize=False)
                est = cs.estimate(conn, c, today)
                rows = []
                if est:
                    rows.append(("Mon estimation", f"{_hm(est[0])}<small>entre {_hm(est[1])} et {_hm(est[2])}</small>"))
                if c.objectif_min:
                    rows.append(("Ton objectif", _hm(c.objectif_min)))
                if left >= 0:
                    rows.append(("Récupération ensuite", f"{cs.recovery_days(c)} jour{'s' if cs.recovery_days(c) > 1 else ''} facile{'s' if cs.recovery_days(c) > 1 else ''}"))
                if rows:
                    ui.html('<div class="dr-kv mt-4">' + "".join(f"<span>{a}</span><b>{b}</b>" for a, b in rows) + "</div>", sanitize=False).classes("w-full")
                if c.note:
                    ui.label(c.note).classes("dr-muted dr-small mt-3")
                if left >= 0:
                    for m in cs.warnings(c):
                        ui.label(m).classes("dr-alert bad mt-3")
                full, put = cs.adaptee(conn, c), cs.session(conn, c)
                with ui.row().classes("gap-2 mt-4 items-center"):
                    theme.btn("Modifier", lambda: form(c), "ghost")
                    if left >= 0 and not full and cs.plan_changes(conn, c, today):
                        theme.btn("Alléger les jours autour" if put else "Mettre dans mon plan", lambda: adapt_plan(c.id))
                    elif full:
                        ui.html(theme.chip("Plan adapté", theme.SAPIN), sanitize=False)
                    if c.lien:
                        ui.link("Site de la course", c.lien, new_tab=True).classes("dr-ocre")

        @ui.refreshable
        def content():
            today = today_fn()
            items = cs.liste(conn)
            nxt, done = [c for c in items if c.jour >= today], [c for c in reversed(items) if c.jour < today]
            with theme.panel():
                ui.html(timeline(items, today), sanitize=False).classes("w-full")
            with ui.element("div").classes("dr-grid halves mt-4"):
                for c in nxt:
                    card(c)
                with theme.panel():
                    ui.label(f"{date_fr(RACE_DATE).capitalize()} {RACE_DATE.year} à 5 h").classes("dr-label")
                    ui.label(RACE_NAME).classes("dr-h mt-1")
                    ui.html(f'<div class="dr-facts mt-3"><span class="dr-fact">{RACE_KM} km</span><span class="dr-fact">{RACE_DPLUS} m D+</span>'
                            '<span class="dr-fact">Ton grand objectif</span></div>', sanitize=False)
                    f = forecast.forecast(conn, today)
                    if f:
                        ui.html(f'<div class="dr-kv mt-4"><span>Mon pronostic</span><b>{forecast.hm(f.race_min, 5)}<small>entre {forecast.hm(f.low, 5)} et '
                                f'{forecast.hm(f.high, 5)}</small></b></div>', sanitize=False).classes("w-full")
                    theme.btn("Voir le plan de course", lambda: ui.navigate.to("/course"), "ghost").classes("mt-4")
                with theme.panel("quiet"):
                    ui.label("Mon conseil de coach").classes("dr-h2")
                    ui.label("Une course de préparation t'aiderait : un trail de 30 à 45 km avec 1 000 à 2 000 m de montée, entre fin février et "
                             "mi-mars. Tu y testes ton matériel, ta nourriture et ton allure, et il reste 6 semaines pour récupérer et finir ta "
                             "préparation. Évite de courir à fond dans les 4 dernières semaines.").classes("dr-small mt-2")
            if done:
                ui.label("Courses passées").classes("dr-h mt-8 mb-3")
                with ui.element("div").classes("dr-grid halves"):
                    for c in done:
                        card(c)

        with theme.page("Courses"):
            with ui.row().classes("w-full items-end justify-between gap-4 mb-6"):
                with ui.column().classes("gap-2"):
                    ui.label("Mes courses").classes("dr-title")
                    ui.label("Tes courses avant le Grand Ballon. Le plan s'allège avant et après chacune.").classes("dr-muted")
                theme.btn("Ajouter une course", lambda: form())
            content()
