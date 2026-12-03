"""Page « Matériel » : usure des chaussures, checklist du matériel obligatoire."""
from __future__ import annotations

from datetime import date

from nicegui import ui

from datarun import journal
from datarun.ui import theme


def build(conn_factory, today_fn) -> None:
    @ui.page("/materiel")
    def materiel_page():
        conn = conn_factory()

        def gear_dialog(g: journal.Gear | None = None):
            g = g or journal.Gear(None, "", start_day=today_fn(), is_default=not journal.list_gear(conn))
            with ui.dialog() as dlg, ui.card().classes("p-5 gap-2").style("max-width:440px;width:100%"):
                ui.label("Chaussures" if g.id is None else g.name).classes("dr-h")
                name = ui.input("Modèle", value=g.name).props("outlined dense").classes("w-full")
                kind = ui.select(["Trail", "Route", "Tapis / polyvalente"], value=g.kind if g.kind != "chaussures"
                                 else "Trail", label="Usage").props("outlined dense").classes("w-full")
                with ui.row().classes("w-full gap-2 no-wrap"):
                    start = ui.input("Mise en service", value=(g.start_day or today_fn()).isoformat()) \
                        .props("outlined dense type=date").classes("w-1/2")
                    init = ui.number("Km déjà faits", value=g.initial_km, min=0).props("outlined dense") \
                        .classes("w-1/2")
                limit = ui.number("Changer vers", value=g.limit_km, min=200, max=2000, step=50, suffix="km") \
                    .props("outlined dense").classes("w-full")
                default = ui.checkbox("Paire par défaut (reçoit les sorties non affectées)", value=g.is_default)
                retired = ui.checkbox("Retirée", value=g.retired) if g.id else None

                def ok():
                    if not name.value:
                        ui.notify("Indique le modèle", type="negative")
                        return
                    ng = journal.Gear(g.id, name.value, kind.value, date.fromisoformat(start.value),
                                      float(init.value or 0), float(limit.value or 700), default.value,
                                      bool(retired.value) if retired else False)
                    journal.update_gear(conn, ng) if g.id else journal.add_gear(conn, ng)
                    dlg.close()
                    shoes.refresh()

                theme.btn("Enregistrer", ok).classes("mt-2")
            dlg.open()

        @ui.refreshable
        def shoes():
            gears = journal.list_gear(conn)
            km = journal.gear_km(conn)
            if not gears:
                ui.label("Ajoute tes paires : l'appli compte les kilomètres de chaque sortie et te prévient quand il "
                         "faut changer.").classes("dr-muted dr-small")
            for g in gears:
                k = km.get(g.id, 0)
                ratio = k / g.limit_km if g.limit_km else 0
                with ui.element("div").classes("dr-row cursor-pointer").on("click", lambda _=None, g=g: gear_dialog(g)):
                    with ui.column().classes("gap-1 grow"):
                        with ui.row().classes("items-center gap-2"):
                            ui.label(g.name).classes("dr-h2" + (" dr-faint" if g.retired else ""))
                            if g.is_default:
                                ui.html(theme.chip("par défaut", theme.OCRE), sanitize=False)
                            if g.retired:
                                ui.html(theme.chip("retirée"), sanitize=False)
                        ui.html(theme.meter(k, g.limit_km), sanitize=False).classes("w-full").style("max-width:380px")
                        msg = f"{k:.0f} km sur {g.limit_km:.0f}, {g.kind.lower()}"
                        if ratio >= 1 and not g.retired:
                            msg += ". À changer : l'amorti n'est plus fiable."
                        elif ratio >= 0.85 and not g.retired:
                            msg += ". Bientôt en fin de vie : rode une nouvelle paire maintenant."
                        ui.label(msg).classes("dr-small " + ("dr-balise" if ratio >= 1 else "dr-muted"))
                    ui.label(f"{k:.0f}").classes("dr-num n-m" + (" dr-balise" if ratio >= 1 else " dr-ocre"))

        @ui.refreshable
        def count(n: int | None = None, total: int | None = None):
            if n is None:
                items = journal.list_checklist(conn)
                n, total = sum(1 for i in items if i["done"]), len(items)
            ui.label("Tout est prêt" if total and n == total else f"{n} sur {total} prêts").classes("dr-small mt-2 " + ("dr-sapin" if total and n == total else "dr-muted"))
            ui.html(theme.meter(n, total), sanitize=False).classes("w-full mt-1")

        @ui.refreshable
        def checklist():
            items = journal.list_checklist(conn)
            n_done = sum(1 for i in items if i["done"])
            count(n_done, len(items))
            cat = None
            for it in items:
                if it["category"] != cat:
                    cat = it["category"]
                    ui.label(cat).classes("dr-label mt-3")
                with ui.row().classes("w-full items-center no-wrap"):
                    ui.checkbox(it["item"], value=bool(it["done"]),
                                on_change=lambda e, i=it["id"]: (journal.set_checked(conn, i, e.value), count.refresh(None, None))) \
                        .props("dense").classes("grow")
                    ui.button(icon="close", on_click=lambda _=None, i=it["id"]: (
                        journal.delete_row(conn, "checklist", i), checklist.refresh())) \
                        .props("flat dense round size=sm").classes("dr-faint")
            with ui.row().classes("w-full no-wrap gap-2 mt-3"):
                new = ui.input("Ajouter un élément").props("outlined dense").classes("grow")
                theme.btn("Ajouter", lambda: (journal.add_checklist_item(conn, new.value), checklist.refresh())
                          if new.value else None, "ghost")

        with theme.page("Matériel", "Matériel", "Usure des chaussures et sac du jour J."):
            with ui.element("div").classes("dr-grid halves"):
                with theme.panel():
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label("Chaussures").classes("dr-h2")
                        theme.btn("Ajouter une paire", gear_dialog, "ghost")
                    shoes()
                    ui.label("Ne fais jamais la course avec une paire neuve : au moins 2 sorties longues avec avant le "
                             "24 avril.").classes("dr-faint dr-small mt-3")
                with theme.panel():
                    ui.label("Sac de course").classes("dr-h2")
                    ui.label("Liste type d'un ultra en montagne : vérifie-la avec le règlement officiel.") \
                        .classes("dr-muted dr-small")
                    checklist()
