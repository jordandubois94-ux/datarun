"""Bloc « Mon plan de course » de la page Jour de course : tronçons modifiables, horaires, consignes, nourriture à remplir."""
from __future__ import annotations

from dataclasses import replace

from nicegui import ui

from datarun import course_profile as cp, journal, race_plan as rp
from datarun.config import RACE_KM, RACE_LIMIT_H
from datarun.ui import theme

EFFORT_COLOR = {"facile": "#59d499", "regulier": "#57b6ff", "marche": "#ffc24b", "souple": "#b59cff", "relance": "#ff6b6b"}


def _hm(m: float) -> str:
    m = int(round(m))
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


def _n(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def mini_profile(a: float, b: float, color: str) -> str:
    """Profil du tronçon, à la même échelle d'altitude pour tous."""
    n, w, h = 24, 160, 58
    pts = [(i / n * w, h - 4 - (cp.altitude_at(a + (b - a) * i / n) - 350) / 1050 * (h - 10)) for i in range(n + 1)]
    return (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
            f'<path d="{theme.smooth_path(pts)}L{w} {h}L0 {h}Z" fill="{color}"/></svg>')


def render(conn, today_fn, on_change=None) -> ui.refreshable:
    """Affiche le plan ; renvoie la vue à rafraîchir quand les réglages changent."""

    def done(msg: str):
        ui.notify(msg, type="positive")
        view.refresh()
        if on_change:
            on_change()

    def show_errors(box, msgs: list[str]):
        box.clear()
        with box:
            for m in msgs:
                ui.label(m).classes("dr-alert bad mt-2")

    def set_pace(key: str):
        cfg = journal.race_cfg(conn)
        cfg["allure"] = key
        journal.set_json(conn, "race_cfg", cfg)
        view.refresh()

    # ---------- modifier un tronçon
    def edit(leg: rp.Leg, last: bool):
        t = leg.t
        with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:600px;width:100%"):
            ui.label(f"Du km {_n(leg.debut)} au km {_n(t.fin)}, {leg.dplus:.0f} m de montée, {leg.dmoins:.0f} m de descente") \
                .classes("dr-label dr-ocre")
            with ui.row().classes("w-full gap-2 no-wrap"):
                nom = ui.input("Point d'arrivée du tronçon", value=t.nom).props("outlined dense").classes("grow")
                fin = ui.number("Km", value=t.fin, min=0.5, max=RACE_KM, step=0.1).props("outlined dense") \
                    .classes("w-1/4")
                if last:
                    fin.disable()
            effort = ui.select(dict(rp.EFFORTS), value=t.effort, label="Effort").props("outlined dense").classes("w-full")
            consigne = ui.textarea("Ce que je dois faire", value=t.consigne).props("outlined dense autogrow").classes("w-full")
            with ui.row().classes("w-full gap-2 no-wrap"):
                minutes = ui.number("Temps imposé", value=t.minutes, min=1, max=600, step=1, suffix="min",
                                    placeholder=f"calculé : {leg.minutes:.0f}") \
                    .props("outlined dense stack-label clearable").classes("w-1/2")
                barriere = ui.input("Barrière horaire", value=t.barriere or "").props("outlined dense type=time stack-label") \
                    .classes("w-1/2")
            with ui.row().classes("w-full gap-2 no-wrap"):
                ravito = ui.select(dict(rp.RAVITO), value=t.ravito, label="Ravitaillement").props("outlined dense").classes("w-1/2")
                arret = ui.number("Arrêt", value=t.arret, min=0, max=120, step=1, suffix="min").props("outlined dense") \
                    .classes("w-1/2")
            ui.label("Nourriture").classes("dr-h2 mt-2")
            ui.label(f"Besoin estimé sur ce tronçon : {leg.besoin_glucides:.0f} g de glucides et {_n(round(leg.besoin_eau / 1000, 1))} L.") \
                .classes("dr-small dr-muted")
            manger = ui.textarea("Ce que je mange et bois", value=t.manger,
                                 placeholder="À remplir quand tu auras testé. Ex. : 1 gel, 1 compote, 500 ml de boisson") \
                .props("outlined dense autogrow stack-label").classes("w-full")
            with ui.row().classes("w-full gap-2 no-wrap"):
                glu = ui.number("Glucides", value=t.glucides, min=0, max=1000, step=5, suffix="g").props("outlined dense clearable") \
                    .classes("w-1/2")
                eau = ui.number("Boisson", value=t.eau, min=0, max=10000, step=50, suffix="ml").props("outlined dense clearable") \
                    .classes("w-1/2")
            box = ui.column().classes("w-full gap-0")

            def num(f):
                return None if f.value in (None, "") else int(f.value)

            def ok():
                new = replace(t, nom=nom.value or "", fin=float(fin.value or 0), effort=effort.value, consigne=consigne.value or "",
                              minutes=num(minutes), arret=num(arret) or 0, ravito=ravito.value, barriere=barriere.value or None,
                              manger=manger.value or "", glucides=num(glu), eau=num(eau))
                msgs = rp.save_troncon(conn, new)
                if msgs:
                    show_errors(box, msgs)
                    return
                dlg.close()
                done("Plan de course enregistré")

            def remove():
                msgs = rp.delete_troncon(conn, t.id)
                if msgs:
                    show_errors(box, msgs)
                    return
                dlg.close()
                done("Point supprimé. Tu peux annuler.")

            with ui.row().classes("w-full gap-2 mt-3"):
                theme.btn("Enregistrer", ok)
                theme.btn("Fermer", dlg.close, "ghost")
                if not last:
                    ui.space()
                    theme.btn("Supprimer ce point", remove, "ghost")
        dlg.open()

    def add():
        with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:460px;width:100%"):
            ui.label("Ajouter un point").classes("dr-h")
            ui.label("Il coupe en deux le tronçon où il se trouve. Utile pour un ravito ou une barrière horaire.") \
                .classes("dr-small dr-muted")
            nom = ui.input("Nom", placeholder="Ravito de…").props("outlined dense").classes("w-full")
            km = ui.number("Km", value=20, min=0.5, max=RACE_KM - 0.5, step=0.1).props("outlined dense").classes("w-full")
            box = ui.column().classes("w-full gap-0")

            def ok():
                msgs = rp.add_troncon(conn, nom.value or "", float(km.value or 0))
                if msgs:
                    show_errors(box, msgs)
                    return
                dlg.close()
                done("Point ajouté")

            with ui.row().classes("gap-2 mt-2"):
                theme.btn("Ajouter", ok)
                theme.btn("Fermer", dlg.close, "ghost")
        dlg.open()

    def rules(text: str):
        with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:560px;width:100%"):
            ui.label("Mes règles de course").classes("dr-h")
            ui.label("Une par ligne. Garde-les courtes : c'est ce que tu te répéteras quand ce sera dur.").classes("dr-small dr-muted")
            f = ui.textarea(value=text).props("outlined autogrow").classes("w-full")

            def ok():
                rp.save_rules(conn, f.value or "")
                dlg.close()
                done("Règles enregistrées")

            with ui.row().classes("gap-2 mt-2"):
                theme.btn("Enregistrer", ok)
                theme.btn("Fermer", dlg.close, "ghost")
        dlg.open()

    def reset():
        with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:460px;width:100%"):
            ui.label("Repartir de ma proposition ?").classes("dr-h")
            ui.label("Tes tronçons, tes consignes et ta nourriture seront remplacés. Tu pourras encore annuler juste après.") \
                .classes("dr-small")

            def ok():
                rp.reset(conn)
                dlg.close()
                done("Plan remis à la proposition")

            with ui.row().classes("gap-2 mt-2"):
                theme.btn("Remplacer", ok, "danger")
                theme.btn("Garder mon plan", dlg.close, "ghost")
        dlg.open()

    def undo():
        if rp.undo(conn):
            done("Dernier changement annulé")

    def keep():
        rp.keep_after_new_route(conn)
        done("Ton plan est gardé")

    # ---------- une ligne
    def row(leg: rp.Leg, i: int, last: bool):
        t = leg.t
        with ui.element("div").classes("drs").props('role="button" tabindex="0"') as r:
            with ui.element("div").classes("when"):
                ui.label(leg.heure).classes("clock")
                ui.label(_hm(leg.minutes) + (", imposé" if t.minutes is not None else "")).classes("dr-small dr-muted")
            with ui.element("div").classes("shape"):
                ui.html(mini_profile(leg.debut, t.fin, EFFORT_COLOR[t.effort]), sanitize=False)
                ui.label(f"{_n(round(leg.km, 1))} km, +{leg.dplus:.0f} −{leg.dmoins:.0f} m").classes("dr-small dr-muted dr-tab")
            with ui.element("div").classes("what"):
                with ui.row().classes("items-center gap-2"):
                    ui.label(t.nom).classes("dr-h2")
                    ui.label(f"km {_n(t.fin)}").classes("dr-muted dr-small dr-tab")
                ui.label(t.consigne).classes("dr-small mt-1")
                with ui.element("div").classes("dr-facts mt-2"):
                    ui.label(rp.EFFORTS[t.effort]).classes("dr-fact")
                    if leg.nuit:
                        ui.label("Frontale").classes("dr-fact")
                    if t.ravito != "non" or t.arret:
                        txt = rp.RAVITO[t.ravito] if t.ravito != "non" else "Arrêt"
                        ui.label(txt + (f", {t.arret} min" if t.arret else "")).classes("dr-fact" + (" yes" if t.ravito == "confirme" else ""))
                    if leg.marge is not None:
                        late = leg.marge < 0
                        ui.label(f"Barrière {t.barriere} : " + (f"{_hm(-leg.marge)} de retard" if late else f"{_hm(leg.marge)} d'avance")) \
                            .classes("dr-fact" + (" hot" if leg.marge < 20 else ""))
            with ui.element("div").classes("food" + ("" if t.manger or t.glucides else " todo")):
                if t.manger or t.glucides:
                    ui.label(t.manger or "Nourriture").classes("dr-small").style("white-space:pre-line")
                    if t.glucides is not None:
                        ui.label(f"{t.glucides} g sur {leg.besoin_glucides:.0f} g").classes("dr-small dr-muted")
                else:
                    ui.label("Nourriture à remplir").classes("dr-small").style("font-weight:600")
                    ui.label(f"Vise {leg.besoin_glucides:.0f} g et {_n(round(leg.besoin_eau / 1000, 1))} L").classes("dr-small dr-muted")
        r.on("click", lambda _=None: edit(leg, last))
        r.on("keydown.enter", lambda _=None: edit(leg, last))

    @ui.refreshable
    def view():
        today = today_fn()
        cfg = journal.race_cfg(conn)
        p = rp.load(conn)
        sc = rp.scenarios(conn, today, cfg.get("target_min"))
        key, minutes = rp.chosen(conn, today, cfg)
        c = rp.compute(p, minutes, cfg["start"], cfg["carbs"], cfg["water"])
        with theme.panel("mt-5"):
            with ui.row().classes("w-full items-start justify-between gap-4"):
                with ui.column().classes("gap-1"):
                    ui.label("Mon plan de course").classes("dr-title")
                    ui.label("Clique un tronçon pour le modifier : effort, temps, arrêt, consigne, nourriture.").classes("dr-muted")
                ui.toggle({k: f"{n}, {_hm(m)}" for k, n, m in sc}, value=key, on_change=lambda e: set_pace(e.value)) \
                    .props("unelevated no-caps toggle-color=primary toggle-text-color=white")
            if p.trace_changee:
                with ui.column().classes("dr-alert bad mt-4 gap-2"):
                    ui.label("Le tracé a changé depuis que tu as fait ce plan. Vérifie les km de chaque point, ou repars d'une "
                             "proposition calculée sur le nouveau tracé.")
                    with ui.row().classes("gap-2"):
                        theme.btn("Nouvelle proposition", reset)
                        theme.btn("Garder mon plan", keep, "ghost")
            elif cp.is_provisional():
                ui.label("Basé sur le tracé provisoire. Les barrières intermédiaires et l'emplacement des ravitos ne sont pas encore "
                         "publiés : seul celui d'Oderen est annoncé, les 6 autres sont mes suppositions.").classes("dr-alert mt-4")
            if key == "but" and len(sc) > 1 and minutes < sc[0][2] - 60:
                ui.label(f"Ton objectif est {_hm(sc[0][2] - minutes)} plus rapide que le pronostic. Je te conseille de courir sur "
                         "l'allure du pronostic et d'accélérer après Saint-Amarin si tu es bien.").classes("dr-alert bad mt-3")
            if c.total > minutes + 1:
                ui.label(f"Avec tes temps imposés, l'arrivée passe à {_hm(c.total)} au lieu de {_hm(minutes)}.").classes("dr-alert mt-3")
            if c.marge_finale < 0:
                ui.label(f"Ce plan dépasse la limite de {RACE_LIMIT_H} h de {_hm(-c.marge_finale)}.").classes("dr-alert bad mt-3")

            with ui.element("div").classes("drs-rules mt-5"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Mes règles").classes("dr-h2")
                    ui.button("Modifier", on_click=lambda: rules(p.regles)).props("flat dense no-caps")
                for line in [x for x in p.regles.splitlines() if x.strip()]:
                    ui.label(line).classes("dr-small mt-1")

            with ui.row().classes("items-baseline gap-3 mt-6 mb-1"):
                ui.label(f"{c.legs[0].depart:%H:%M}").classes("drs-start")
                ui.label("Départ du Markstein").classes("dr-h2")
            for i, leg in enumerate(c.legs):
                row(leg, i, i == len(c.legs) - 1)
            with ui.row().classes("w-full gap-x-8 gap-y-1 mt-4 dr-small dr-muted"):
                ui.label(f"Total {_hm(c.total)}, dont {c.arrets} min d'arrêt")
                ui.label(f"Nourriture : {c.remplis} tronçon(s) sur {len(c.legs)} rempli(s)")
                ui.label(f"{c.glucides_prevus} g de glucides prévus sur {c.besoin_glucides:.0f} g")
                ui.label(f"Environ {_n(round(c.besoin_eau / 1000, 1))} L à boire")
            with ui.row().classes("gap-2 mt-5"):
                theme.btn("Ajouter un point", add)
                if rp.can_undo(conn):
                    theme.btn("Annuler mon dernier changement", undo, "ghost")
                if p.perso:
                    theme.btn("Repartir de la proposition", reset, "ghost")

    view()
    return view
