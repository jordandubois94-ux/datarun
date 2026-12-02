"""Page « Jour de course » : pronostic, plan de course modifiable, réglages et journal de nutrition."""
from __future__ import annotations

from datetime import date

from nicegui import ui

from datarun import forecast, journal
from datarun.config import RACE_START
from datarun.ui import forecast_view, race_plan_view, theme


def _hm(m: float) -> str:
    return f"{int(m // 60)} h {int(m % 60):02d}"


def build(conn_factory, today_fn) -> None:
    @ui.page("/course")
    def jourj_page():
        conn = conn_factory()

        def read_cfg() -> dict:
            c = journal.race_cfg(conn)            # relue à chaque fois : le plan de course y écrit aussi l'allure choisie
            if "target_min" not in c:
                est = forecast.forecast(conn, today_fn())
                c["target_min"] = int(round(est.race_min / 5) * 5) if est else 720
            return c

        def save_cfg(**kw):
            journal.set_json(conn, "race_cfg", {**read_cfg(), **kw, "start_ok": True})
            prono.refresh()
            plan_view.refresh()

        cfg = read_cfg()

        @ui.refreshable
        def prono():
            def adopt(m: int):
                h.value, mn.value = m // 60, m % 60
                ui.notify(f"Objectif réglé sur {_hm(m)}", type="positive")
                save_cfg(target_min=m)

            now = read_cfg()
            forecast_view.render(conn, today_fn(), now["target_min"], now["start"], adopt)

        @ui.refreshable
        def fuel_view():
            logs = journal.list_fuel(conn)
            good = [f for f in logs if f.tolerance >= 4]
            if good:
                best = max(good, key=lambda f: f.carbs_per_h)
                ui.label(f"Meilleur apport bien toléré : {best.carbs_per_h:.0f} g de glucides par heure "
                         f"({best.day:%d/%m}).").classes("dr-alert mt-1 mb-2")
            if not logs:
                ui.label("Note ce que tu manges et bois sur chaque sortie longue : c'est comme ça qu'on construit un "
                         "plan de ravitaillement qui passe le jour J.").classes("dr-muted dr-small")
            for f in logs[:12]:
                with ui.element("div").classes("dr-row dr-small"):
                    ui.label(f"{f.day:%d/%m}").classes("dr-tab dr-muted").style("min-width:44px")
                    with ui.column().classes("gap-0 grow"):
                        ui.label(f"{f.carbs_per_h:.0f} g/h, {f.water_per_h:.0f} ml/h sur {_hm(f.duration_min)}") \
                            .style("font-weight:700")
                        if f.items:
                            ui.label(f.items).classes("dr-muted")
                    ui.label(f"Tolérance {f.tolerance}/5").style(
                        f"color:{theme.SAPIN if f.tolerance >= 4 else theme.MIEL if f.tolerance == 3 else theme.BALISE}")
                    ui.button(icon="close", on_click=lambda _=None, i=f.id: (journal.delete_row(conn, "fuel_logs", i),
                                                                             fuel_view.refresh())) \
                        .props("flat dense round size=sm").classes("dr-muted")

        def add_fuel():
            with ui.dialog() as dlg, ui.card().classes("p-5 gap-2").style("max-width:460px;width:100%"):
                ui.label("Ravitaillement d'une sortie").classes("dr-h")
                d = ui.input("Date", value=today_fn().isoformat()).props("outlined dense type=date").classes("w-full")
                dur = ui.number("Durée de la sortie", value=150, min=10, suffix="min").props("outlined dense") \
                    .classes("w-full")
                with ui.row().classes("w-full gap-2 no-wrap"):
                    c = ui.number("Glucides", value=120, min=0, suffix="g").props("outlined dense").classes("w-1/2")
                    w = ui.number("Boisson", value=1000, min=0, suffix="ml").props("outlined dense").classes("w-1/2")
                items = ui.input("Quoi ? (gels, pâte de fruit, boisson…)").props("outlined dense").classes("w-full")
                ui.label("Tolérance digestive").classes("dr-label mt-1")
                tol = ui.toggle({1: "1", 2: "2", 3: "3", 4: "4", 5: "5"}, value=4) \
                    .props("unelevated toggle-color=primary toggle-text-color=white")

                def ok():
                    journal.add_fuel(conn, journal.FuelLog(None, date.fromisoformat(d.value), int(dur.value or 0),
                                                           int(c.value or 0), int(w.value or 0), items.value or "",
                                                           int(tol.value)))
                    dlg.close()
                    fuel_view.refresh()

                theme.btn("Enregistrer", ok).classes("mt-2")
            dlg.open()

        with theme.page("Jour de course", "Jour de course", "Ton pronostic, ton plan de course et ce que tu mangeras."):
            s_ = theme.sections(["Pronostic", "Plan de course", "Nutrition", "Feuille de route"])
            with s_["Pronostic"]:
                prono()
            with s_["Plan de course"]:
                plan_view = race_plan_view.render(conn, today_fn)
            with s_["Feuille de route"]:
                with ui.element("div").classes("dr-grid three"):
                    for k, name, txt in (("moi", "Complète", "Une page A4 : heures de passage, consignes, nourriture, barrières et tes règles."),
                                         ("poche", "De poche", "Une bande étroite à plier dans ta poche : km, heure, lieu."),
                                         ("proches", "Pour mes proches", "Où et quand te voir, avec une fourchette d'heures, et quoi faire en cas de souci.")):
                        with theme.panel():
                            ui.label(name).classes("dr-h2")
                            ui.label(txt).classes("dr-muted dr-small mt-1")
                            theme.btn("Ouvrir", lambda _=None, k=k: ui.navigate.to(f"/feuille?pour={k}"), "" if k == "moi" else "ghost").classes("mt-4")
                ui.label("Elle suit ton plan de course : change une heure ou un ravito, la feuille change aussi. Réimprime-la quand le parcours officiel sera sorti.") \
                    .classes("dr-muted dr-small")
            with s_["Nutrition"]:
                with ui.element("div").classes("dr-grid halves"):
                    with theme.panel():
                        ui.label("Objectif et besoins").classes("dr-h2")
                        with ui.row().classes("w-full gap-2 no-wrap mt-2"):
                            h = ui.number("Heures", value=cfg["target_min"] // 60, min=6, max=24).props("outlined dense").classes("w-1/3")
                            mn = ui.number("Minutes", value=cfg["target_min"] % 60, min=0, max=55, step=5).props("outlined dense") \
                                .classes("w-1/3")
                            s = ui.input("Départ", value=cfg["start"]).props("outlined dense type=time").classes("w-1/3")
                        with ui.row().classes("w-full gap-2 no-wrap mt-3"):
                            c = ui.number("Glucides / h", value=cfg["carbs"], min=20, max=120, suffix="g").props("outlined dense") \
                                .classes("w-1/2")
                            w = ui.number("Boisson / h", value=cfg["water"], min=200, max=1200, step=50, suffix="ml") \
                                .props("outlined dense").classes("w-1/2")
                        ui.label("Repères courants en ultra : 60 à 90 g de glucides et 400 à 800 ml par heure, selon la chaleur et ce "
                                 "que tu as testé. Départ annoncé : 5 h (vague 1) ou 5 h 15 (vague 2), arrivée avant 22 h 15.") \
                            .classes("dr-faint dr-small mt-3")

                        def apply():
                            save_cfg(target_min=int(h.value or 0) * 60 + int(mn.value or 0) or 720, start=s.value or RACE_START,
                                     carbs=int(c.value or 60), water=int(w.value or 500))
                            ui.notify("Plan de course mis à jour", type="positive")

                        theme.btn("Recalculer", apply).classes("mt-4")
                    with theme.panel():
                        with ui.row().classes("w-full justify-between items-center"):
                            ui.label("Tests de ravitaillement").classes("dr-h2")
                            theme.btn("Noter", add_fuel, "ghost")
                        fuel_view()
