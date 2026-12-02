"""Bloc « Pronostic » partagé par les pages Jour de course et Analyse."""
from __future__ import annotations

from datetime import date, timedelta

from nicegui import ui

from datarun import forecast as fc
from datarun.config import RACE_DATE, RACE_LIMIT_H
from datarun.ui import theme


def _arrival(start: str, minutes: float) -> str:
    hh, mm = (int(x) for x in start.split(":"))
    t = int(round((hh * 60 + mm + minutes) / 5) * 5)
    return f"{t // 60 % 24} h {t % 60:02d}"


def scale(f: fc.Forecast, target: float | None, start: str) -> str:
    """Règle des temps : fourchette, projection, objectif de l'athlète, barrière horaire."""
    lo, hi = min(f.low, target or f.low) - 45, RACE_LIMIT_H * 60 + 15
    x = lambda m: max(0.0, min(100.0, (m - lo) / (hi - lo) * 100))  # noqa: E731
    goal = ""
    if target:
        goal = (f'<div class="pin goal" style="left:{x(target):.1f}%"><span>Ton objectif<br><b>{fc.hm(target)}</b></span></div>')
    return (f'<div class="drf"><div class="track"></div>'
            f'<div class="span" style="left:{x(f.low):.1f}%;width:{x(f.high) - x(f.low):.1f}%"></div>'
            f'<div class="pin main" style="left:{x(f.race_min):.1f}%"></div>{goal}'
            f'<div class="pin end" style="left:{x(RACE_LIMIT_H * 60):.1f}%"><span>Barrière<br><b>{RACE_LIMIT_H} h</b></span></div>'
            f'<div class="lab" style="left:{x(f.low):.1f}%">{fc.hm(f.low, 5)}</div>'
            f'<div class="lab" style="left:{x(f.high):.1f}%">{fc.hm(f.high, 5)}</div></div>')


def empty() -> None:
    ui.label("Pas encore de pronostic").classes("dr-h")
    ui.label("Il me faut au moins une sortie de 20 km-effort (par exemple 15 km avec 500 m de montée) dans les 12 derniers "
             "mois.").classes("dr-muted dr-small mt-2")


def render(conn, today: date, target: float | None, start: str, use_as_goal=None) -> None:
    """Grand bloc pronostic. use_as_goal(minutes) : appelé quand l'athlète adopte le pronostic comme objectif."""
    f = fc.forecast(conn, today)
    with theme.panel():
        if not f:
            empty()
            return
        with ui.element("div").classes("dr-grid two"):
            with ui.column().classes("gap-0 w-full"):
                ui.label("Mon pronostic pour le 24 avril" if today < RACE_DATE else "Mon pronostic").classes("dr-label")
                ui.label(fc.hm(f.race_min, 5)).classes("dr-num n-xxl mt-2")
                ui.label(f"Arrivée vers {_arrival(start, f.race_min)} si tu pars à {_arrival(start, 0)}, arrêts compris.") \
                    .classes("dr-h2 mt-3")
                ui.label(f"Fourchette probable : de {fc.hm(f.low, 5)} si tout va bien à {fc.hm(f.high, 5)} si la journée est dure "
                         "(boue, coup de mou, longs arrêts).").classes("dr-muted mt-1")
                ui.html(scale(f, target, start), sanitize=False).classes("w-full mt-8")
            with ui.column().classes("gap-0 w-full"):
                if target:
                    ui.label("Ton objectif").classes("dr-h2")
                    ui.label(fc.judge(target, f)).classes("mt-1")
                    if use_as_goal and abs(target - f.race_min) > 10:
                        theme.btn(f"Viser {fc.hm(f.race_min, 5)}", lambda: use_as_goal(int(round(f.race_min / 5) * 5)), "ghost") \
                            .classes("mt-3")
                ui.label("Ce qui le ferait baisser").classes("dr-h2" + (" mt-5" if target else ""))
                big = max(f.refs, key=lambda r: r.effort).session
                tips = [f"Si la course était demain : {fc.hm(f.today_min, 5)}. Suivre le plan vaut environ "
                        f"{max(round((f.today_min - f.race_min) / 5) * 5, 0)} min. C'est une hypothèse prudente, pas une mesure.",
                        f"Ta plus grosse sortie ({big.distance_km:.0f} km, {big.dplus_m:.0f} m D+) représente "
                        f"{f.longest_share * 100:.0f} % de l'effort de la course. Chaque longue sortie en montagne rendra le "
                        "pronostic plus sûr.",
                        "Arrêts courts : je compte 3 min à chacun des 7 ravitos. À 8 min, tu perds 35 min."]
                for t in tips:
                    ui.label(t).classes("dr-small mt-2")
        with ui.expansion("Comment je calcule").classes("w-full dr-label mt-4"):
            ui.label("Chaque sortie devient un effort : distance + 1 km par 100 m de montée. La course en vaut 115. J'extrapole tes "
                     "sorties des 12 derniers mois, en tenant compte du ralentissement quand l'effort s'allonge. Une sortie compte "
                     "plus si elle est longue, montagneuse et récente.").classes("dr-small")
            total = sum(r.weight for r in f.refs)
            rows = "".join(
                f"<tr><td>{r.session.day:%d/%m/%y}</td><td>{r.session.distance_km:.1f} km, {r.session.dplus_m:.0f} m D+</td>"
                f"<td>{fc.hm(r.session.duration_min)}</td><td>{fc.hm(r.predicted)}</td><td>{r.weight / total * 100:.0f} %</td></tr>"
                for r in f.refs)
            ui.html('<div style="overflow-x:auto"><table class="dr-table"><thead><tr><th>Sortie</th><th>Parcours</th><th>Temps</th>'
                    f"<th>Donnerait sur la course</th><th>Poids</th></tr></thead><tbody>{rows}</tbody></table></div>",
                    sanitize=False).classes("w-full mt-2")
            b = fc.backtest(conn, today)
            if b:
                gap = (b.predicted / b.session.duration_min - 1) * 100
                ui.label(f"Vérification : pour ta sortie du {b.session.day:%d/%m} ({b.session.distance_km:.1f} km, "
                         f"{b.session.dplus_m:.0f} m D+), le même calcul, avec seulement tes sorties d'avant, donnait "
                         f"{fc.hm(b.predicted)}. Tu as mis {fc.hm(b.session.duration_min)} : écart de {gap:+.0f} %.") \
                    .classes("dr-small mt-3")
            ui.label("Ce que je ne sais pas prévoir : la météo, la boue, une blessure, un problème de ventre. Et tu n'as encore "
                     "jamais couru aussi longtemps, donc la fin de course reste l'inconnue.").classes("dr-small dr-muted mt-2")


def trend(conn, today: date) -> None:
    """Évolution du pronostic « si c'était aujourd'hui »."""
    h = fc.history(conn, today)
    with theme.panel():
        ui.label("Évolution du pronostic").classes("dr-h2")
        ui.label("Ton temps si la course avait lieu ce jour-là. Plus la courbe descend, mieux c'est.").classes("dr-muted dr-small")
        if len(h) < 2:
            ui.label("La courbe apparaîtra avec tes prochaines sorties longues.").classes("dr-small mt-3")
            return
        o = theme.echart_base()
        o["xAxis"]["data"] = [f"{d:%d/%m}" for d, _ in h]
        vals = [round(m / 60, 2) for _, m in h]
        o["yAxis"].update({"min": int(min(vals) - 0.5), "max": int(max(vals) + 1.5), "minInterval": 1, "name": "heures"})
        o["series"] = [{"name": "Pronostic", "type": "line", "smooth": 0.3, "color": theme.OCRE, "symbol": "circle",
                        "symbolSize": 7, "data": vals}]
        o["tooltip"][":valueFormatter"] = ("v => Math.floor(v) + ' h ' + String(Math.round((v % 1) * 60)).padStart(2, '0')")
        ui.echart(o).classes("w-full").style("height:250px")
