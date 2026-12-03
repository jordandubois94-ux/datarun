"""Page « Analyse » : le datacoach (volume, charge, forme, intensité, records, estimation)."""
from __future__ import annotations

from nicegui import ui

from datarun import analytics, forecast
from datarun.ui import descente_view, forecast_view, technique_view as tv, theme
from datarun.ui.page_journal import ZONE_COLORS


def _hm(m: float) -> str:
    return f"{int(m // 60)} h {int(m % 60):02d}"


def build(conn_factory, today_fn) -> None:
    @ui.page("/analyse")
    def analyse_page(vue: str = "charge"):
        conn = conn_factory()
        today = today_fn()
        if vue in ("technique", "recup"):
            with theme.page({"technique": "Technique", "recup": "Récupération"}[vue], {"technique": "Technique", "recup": "Récupération"}[vue],
                            {"technique": "Ta façon de courir et tes allures, d'après ta montre.",
                                                   "recup": "Ton sommeil et ta récupération, nuit après nuit."}[vue]):
                (tv.technique_tab if vue == "technique" else tv.recovery_tab)(conn, today)
            return
        vue = "charge"
        rows = analytics.weekly_rows(conn, today)
        series = analytics.load_series(conn, today, 120)

        with theme.page("Charge", "Charge d'entraînement", "Ce que tu fais, et ce que ton corps encaisse."):
            # --- chiffres clés
            est = forecast.forecast(conn, today)
            done, total = analytics.regularity(conn, today)
            last = series[-1] if series else None
            with ui.element("div").classes("dr-grid three"):
                with theme.panel():
                    ui.label("Pronostic pour la course").classes("dr-label")
                    if est:
                        ui.label(forecast.hm(est.race_min, 5)).classes("dr-num n-l dr-ocre mt-2")
                        ui.label(f"Entre {forecast.hm(est.low, 5)} et {forecast.hm(est.high, 5)}.").classes("dr-muted dr-small mt-2")
                        ui.link("Voir le détail", "/course").classes("dr-small dr-ocre")
                    else:
                        ui.label("–").classes("dr-num n-l mt-2")
                        ui.label("Il faut une sortie d'au moins 20 km-effort dans l'année.").classes("dr-muted dr-small mt-2")
                with theme.panel():
                    ui.label("Fraîcheur du jour").classes("dr-label")
                    if last:
                        col = theme.SAPIN if last.freshness > -10 else (theme.MIEL if last.freshness > -25
                                                                         else theme.BALISE)
                        ui.label(f"{last.freshness:+.0f}").classes("dr-num n-l mt-2").style(f"color:{col}")
                        ui.label(f"Fond {last.fitness:.0f}, fatigue {last.fatigue:.0f}. Négatif = tu encaisses de la "
                                 "charge ; il doit remonter avant la course.").classes("dr-muted dr-small mt-2")
                with theme.panel():
                    ui.label("Régularité").classes("dr-label")
                    ui.label(f"{done * 100 // total} %" if total else "–").classes("dr-num n-l dr-ocre mt-2")
                    ui.label(f"{done} séances faites sur {total} prévues jusqu'à hier." if total
                             else "Le plan démarre le 7 décembre.").classes("dr-muted dr-small mt-2")

            s_ = theme.sections(["Volume", "Descentes", "Fatigue", "Intensité"], gap="mt-5")
            with s_["Volume"]:
                # --- volume
                with ui.element("div").classes("dr-grid halves"):
                    with theme.panel():
                        ui.label("Temps de course par semaine").classes("dr-h2")
                        ui.label("Barres : fait. Trait : objectif du plan.").classes("dr-muted dr-small")
                        o = theme.echart_base()
                        o["xAxis"]["data"] = [f"S{r.week}" for r in rows]
                        o["yAxis"]["name"] = "h"
                        o["series"] = [
                            {"name": "Fait", "type": "bar", "data": [round(r.done_h, 2) if r.start <= today else None
                                                                     for r in rows], "color": theme.JONQUILLE,
                             "barWidth": "62%", "itemStyle": {"borderRadius": 5}},
                            {"name": "Objectif", "type": "line", "smooth": 0.35, "data": [round(r.target_h, 2)
                                                                                            for r in rows],
                             "color": theme.BRUME, "symbol": "none", "lineStyle": {"type": "solid"}},
                        ]
                        ui.echart(o).classes("w-full").style("height:250px")
                    with theme.panel():
                        ui.label("Dénivelé positif par semaine").classes("dr-h2")
                        ui.label("Objectif pic : 3 500 à 4 000 m vers les semaines 15–16.").classes("dr-muted dr-small")
                        o = theme.echart_base()
                        o["xAxis"]["data"] = [f"S{r.week}" for r in rows]
                        o["yAxis"]["name"] = "m"
                        o["series"] = [
                            {"name": "Fait", "type": "bar", "data": [round(r.done_dplus) if r.start <= today else None
                                                                     for r in rows], "color": theme.OR_SOMBRE,
                             "barWidth": "62%", "itemStyle": {"borderRadius": 5}},
                            {"name": "Objectif", "type": "line", "smooth": 0.35, "data": [round(r.target_dplus)
                                                                                            for r in rows],
                             "color": theme.BRUME, "symbol": "none", "lineStyle": {"type": "solid"}},
                        ]
                        ui.echart(o).classes("w-full").style("height:250px")

                with ui.element("div").classes("mt-4 w-full"):
                    forecast_view.trend(conn, today)

            with s_["Descentes"]:
                descente_view.render(conn, today_fn)
            with s_["Fatigue"]:
                # --- charge
                with ui.element("div").classes("dr-grid halves"):
                    with theme.panel():
                        ui.label("Ratio de charge, 4 derniers mois").classes("dr-h2")
                        ui.label("7 derniers jours divisés par la moyenne sur 28. Bande : zone sûre.") \
                            .classes("dr-muted dr-small")
                        o = theme.echart_base()
                        o["xAxis"]["data"] = [f"{p.day:%d/%m}" for p in series]
                        o["yAxis"].update({"min": 0, "max": 2})
                        o["series"] = [{
                            "name": "Ratio", "type": "line", "data": [round(p.ratio, 2) if p.ratio else None for p in series],
                            "color": theme.OCRE, "symbol": "none", "connectNulls": False,
                            "markArea": {"silent": True, "itemStyle": {"color": "rgba(89,212,153,.09)"},
                                         "data": [[{"yAxis": 0.8}, {"yAxis": 1.3}]]},
                            "markLine": {"silent": True, "symbol": "none", "lineStyle": {"color": theme.BALISE,
                                                                                         "type": "solid"},
                                         "label": {"color": theme.BALISE, "formatter": "risque", "position": "insideEndTop"},
                                         "data": [{"yAxis": 1.5}]},
                        }]
                        ui.echart(o).classes("w-full").style("height:250px")
                    with theme.panel():
                        ui.label("Fond, fatigue et fraîcheur").classes("dr-h2")
                        ui.label("Fond : charge moyenne sur 6 semaines. Fatigue : sur 1 semaine.") \
                            .classes("dr-muted dr-small")
                        o = theme.echart_base()
                        o["xAxis"]["data"] = [f"{p.day:%d/%m}" for p in series]
                        o["series"] = [
                            {"name": "Fond", "type": "line", "data": [round(p.fitness, 1) for p in series],
                             "color": theme.SAPIN, "symbol": "none"},
                            {"name": "Fatigue", "type": "line", "data": [round(p.fatigue, 1) for p in series],
                             "color": theme.BALISE, "symbol": "none"},
                            {"name": "Fraîcheur", "type": "bar", "data": [round(p.freshness, 1) for p in series],
                             "color": theme.COURBE, "itemStyle": {"borderRadius": 4}},
                        ]
                        ui.echart(o).classes("w-full").style("height:250px")

            with s_["Intensité"]:
                # --- intensité + records
                with ui.element("div").classes("dr-grid two"):
                    with theme.panel():
                        ui.label("Répartition de l'intensité").classes("dr-h2")
                        past = [r for r in rows if r.start <= today]
                        easy = sum(r.zones_min[0] + r.zones_min[1] for r in past)
                        tot = sum(sum(r.zones_min) for r in past)
                        ui.label(f"{easy / tot * 100:.0f} % du temps en zones 1–2 depuis le début du plan. "
                                 "En trail long, vise environ 80 %." if tot else
                                 "Minutes par zone cardio, semaine par semaine.").classes("dr-muted dr-small")
                        o = theme.echart_base()
                        o["xAxis"]["data"] = [f"S{r.week}" for r in rows]
                        o["yAxis"]["name"] = "min"
                        o["series"] = [{"name": f"Z{i + 1}", "type": "bar", "stack": "z", "color": ZONE_COLORS[i],
                                        "data": [round(r.zones_min[i]) if r.start <= today else None for r in rows]}
                                       for i in range(5)]
                        ui.echart(o).classes("w-full").style("height:260px")
                    with theme.panel():
                        ui.label("Records").classes("dr-h2")
                        recs = analytics.records(conn, today)
                        if not recs:
                            ui.label("Tes records apparaîtront après la première synchro.").classes("dr-muted dr-small")
                        for r in recs:
                            with ui.element("div").classes("dr-row"):
                                with ui.column().classes("gap-0 grow"):
                                    ui.label(r.label).classes("dr-small dr-muted")
                                    ui.label(r.value).style("font-weight:700;font-size:17px")
                                if r.day:
                                    ui.label(f"{r.day:%d/%m/%y}").classes("dr-faint dr-small dr-tab")
