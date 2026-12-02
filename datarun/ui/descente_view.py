"""Onglet « Descentes » de la page Charge."""
from __future__ import annotations

from nicegui import ui

from datarun import descente as ds
from datarun.config import RACE_DPLUS
from datarun.ui import theme


def render(conn, today_fn) -> None:
    @ui.refreshable
    def view():
        today = today_fn()
        e = ds.etat(conn, today)
        sem = ds.semaines(conn, today)
        if e.alerte:
            ui.label(e.alerte).classes("dr-alert bad")
        cells = [("Cette semaine", f"{e.semaine.fait:.0f}", "m descendus", f"prudent jusqu'à {e.limite:.0f} m"),
                 ("Plus grosse descente", f"{e.grosse[1]:.0f}" if e.grosse else "–", "m", f"le {e.grosse[0]:%d/%m}, en une sortie" if e.grosse else "ces 4 derniers mois"),
                 ("Part de la course", f"{e.part * 100:.0f}", "%", f"le Grand Ballon descend {RACE_DPLUS} m"),
                 ("Objectif de la semaine", f"{e.semaine.prevu:.0f}" if e.semaine.prevu is not None else "–", "m", "d'après ton plan" if e.semaine.prevu is not None else "le plan commence le 7 décembre")]
        ui.html('<div class="drd-kpi">' + "".join(f'<div><div class="dr-label">{a}</div><div class="v">{v}<small>{u}</small></div><div class="n">{n}</div></div>' for a, v, u, n in cells)
                + "</div>", sanitize=False).classes("w-full")
        with theme.panel():
            ui.label("Mètres descendus par semaine").classes("dr-h2")
            ui.label("Barres : fait. Trait : ce que ton plan te fera descendre, tapis exclu.").classes("dr-muted dr-small")
            o = theme.echart_base()
            o["xAxis"]["data"] = [f"{s.debut:%d/%m}" for s in sem]
            o["series"] = [{"name": "Fait", "type": "bar", "data": [round(s.fait) if s.debut <= today else None for s in sem], "color": theme.JONQUILLE, "barWidth": "58%",
                            "itemStyle": {"borderRadius": 5}},
                           {"name": "Plan", "type": "line", "data": [round(s.prevu) if s.prevu is not None else None for s in sem], "color": theme.BRUME, "symbol": "none"}]
            ui.echart(o).classes("w-full mt-2").style("height:260px")
        todo = ds.a_ajouter(conn, today)
        with theme.panel():
            ui.label("Préparer tes cuisses").classes("dr-h2")
            for t in ("En descente, les quadriceps freinent en s'étirant : c'est ce qui donne les grosses courbatures. S'y habituer petit à petit les réduit. "
                      "Pour un ultra entier, l'effet n'est pas prouvé, mais le risque d'y aller sans préparation est réel.",
                      "Petits pas rapides, buste droit, pose sous toi. Monte les mètres descendus doucement, jamais deux grosses descentes à moins de 3 jours.",
                      "Arrête tout de suite si le genou ou le tendon fait mal."):
                ui.label(t).classes("dr-small mt-2")
            if todo:
                def add():
                    n = ds.ajouter(conn, today_fn())
                    ui.notify(f"{n} séances complétées. Tu peux annuler dans Plan.", type="positive")
                    view.refresh()

                ui.label(f"Je peux ajouter une consigne de descente à {len(todo)} séances (côtes et sorties longues, semaines 6 à 17), avec une dose qui monte puis redescend. "
                         "La durée et la montée ne changent pas.").classes("mt-4")
                theme.btn("Ajouter à mon plan", add).classes("mt-3")
            elif today.isoformat() < "2027-04-04":
                ui.html(theme.chip("Consignes de descente dans ton plan", theme.SAPIN), sanitize=False).classes("mt-4")

    view()
