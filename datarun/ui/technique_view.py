"""Blocs forme, bilan et données techniques, partagés par Aujourd'hui, Séances et Analyse."""
from __future__ import annotations

import html
from datetime import date, timedelta

from nicegui import ui

from datarun import bilan, forme, technique as tq
from datarun.models import DoneSession
from datarun.ui import theme


def _n(v: float, d: int = 0) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def _pace(m: float) -> str:
    return bilan.allure(m)


def tile(label: str, value: str, unit: str = "", note: str = "") -> None:
    with theme.panel():
        ui.label(label).classes("dr-label")
        ui.html(f'{html.escape(value)}<span class="u">{html.escape(unit)}</span>', sanitize=False).classes("dr-num n-l mt-2")
        if note:
            ui.label(note).classes("dr-muted dr-small mt-2")


# ---------- forme du matin ----------

def ring(score: int) -> str:
    col = theme.JONQUILLE if score >= forme.MEDIUM else theme.MIEL if score >= forme.LOW else theme.BALISE
    r, c = 50, 314.16
    return (f'<div class="dr-ring" role="img" aria-label="Forme {score} sur 100"><svg viewBox="0 0 112 112">'
            f'<circle cx="56" cy="56" r="{r}" stroke="{theme.PISTE}"/><circle cx="56" cy="56" r="{r}" stroke="{col}" stroke-linecap="round" '
            f'stroke-dasharray="{c * score / 100:.1f} {c}"/></svg><b>{score}</b></div>')


def forme_panel(conn, today: date, on_take_back=None) -> None:
    f = forme.score(conn, today)
    with theme.panel():
        ui.label("Forme ce matin").classes("dr-label")
        if not f:
            ui.label("Pas de données cette nuit").classes("dr-h2 mt-1")
            ui.label("Dors avec ta montre, puis synchronise-la avec ton téléphone : ton score apparaîtra ici.").classes("dr-muted dr-small mt-1")
            return
        with ui.row().classes("items-center no-wrap gap-5 mt-3 w-full"):
            ui.html(ring(f.score), sanitize=False)
            with ui.column().classes("gap-1").style("min-width:0"):
                ui.label(f.label).classes("dr-h")
                ui.label(f.advice).classes("dr-small dr-muted")
        rows = "".join(f"<span>{html.escape(p.name)}</span><b>{html.escape(p.value)}<small>{html.escape(p.usual)}</small></b>" for p in f.parts)
        with ui.expansion("Sommeil, énergie, cardio").classes("w-full dr-label mt-2"):
            ui.html(f'<div class="dr-kv">{rows}</div>', sanitize=False).classes("w-full")
        if on_take_back and forme.eased(conn, today):
            ui.label("Ta séance du jour a été allégée.").classes("dr-small mt-4")
            theme.btn("Reprendre la séance prévue", on_take_back, "ghost").classes("mt-2")


# ---------- bilan d'une séance ----------

def bilan_body(b: bilan.Bilan, lines: bool = True) -> None:
    ui.label(b.phrase).classes("dr-alert bad mt-2" if b.ton == "attention" else "mt-2").style("width:100%")
    if lines and b.lignes:
        plan = any(p for _, p, _ in b.lignes)
        head = "<th></th><th>Prévu</th><th>Fait</th>" if plan else ""
        rows = "".join(f"<tr><td>{html.escape(n)}</td>" + (f"<td>{html.escape(p) or '–'}</td>" if plan else "")
                       + f'<td style="font-weight:600;text-align:{"left" if plan else "right"}">{html.escape(d)}</td></tr>' for n, p, d in b.lignes)
        ui.html(f'<table class="dr-table">{f"<thead><tr>{head}</tr></thead>" if plan else ""}<tbody>{rows}</tbody></table>',
                sanitize=False).classes("w-full mt-3")
    for d in b.details:
        ui.label(d).classes("dr-small dr-muted mt-2")


def tech_body(conn, s: DoneSession) -> None:
    """Données de la montre et tours d'une sortie."""
    tech = tq.of(conn, s.activity_ids)
    facts = []
    main = max(tech, key=lambda t: t.s1000 and -t.s1000 or -1e9) if tech else None
    cad, stride = [t.cadence for t in tech if t.cadence], [t.foulee_cm for t in tech if t.foulee_cm]
    if cad:
        facts.append(("Cadence", f"{sum(cad) / len(cad):.0f} pas/min"))
    if stride:
        facts.append(("Longueur de foulée", f"{_n(sum(stride) / len(stride) / 100, 2)} m"))
    hr = bilan._mean_hr(conn, s)
    if hr and s.distance_km:
        facts.append(("Rendement", f"{_n(s.distance_km * 1000 / s.duration_min / hr, 2)} m par battement"))
    if main and main.s1000:
        facts.append(("Meilleur kilomètre", tq.mmss(main.s1000)))
    if s.dplus_m >= 100:
        facts.append(("Montée par heure", f"{s.dplus_m / s.duration_min * 60:.0f} m/h"))
        down = sum(t.dminus or 0 for t in tech)
        if down:
            facts.append(("Descente", f"{down:.0f} m"))
    vo2 = [t.vo2max for t in tech if t.vo2max]
    if vo2:
        facts.append(("VO2max de la montre", _n(vo2[-1])))
    if facts:
        ui.label("Données techniques").classes("dr-label mt-4 mb-2")
        ui.html('<div class="dr-kv">' + "".join(f"<span>{a}</span><b>{b}</b>" for a, b in facts) + "</div>", sanitize=False).classes("w-full")
    laps = [x for x in bilan.laps(conn, s.activity_ids) if x.km >= 0.05]
    if len(laps) >= 2:
        ui.label("Tours").classes("dr-label mt-4")
        o = theme.echart_base()
        o["grid"] = {"left": 44, "right": 40, "top": 36, "bottom": 26}
        o["xAxis"]["data"] = [str(i + 1) for i in range(len(laps))]
        kmh = [round(60 / x.allure, 2) if x.allure else None for x in laps]
        o["yAxis"] = [{**o["yAxis"], "name": "km/h", "min": max(0, int(min(v for v in kmh if v) - 2))},
                      {"type": "value", "min": 100, "max": 210, "splitLine": {"show": False}, "axisLabel": {"color": theme.BRUME}}]
        o["series"] = [{"name": "Vitesse (km/h)", "type": "bar", "data": kmh, "color": theme.ECORCE, "itemStyle": {"borderRadius": 4}},
                       {"name": "Cardio", "type": "line", "yAxisIndex": 1, "data": [x.hr for x in laps], "color": theme.BALISE,
                        "symbol": "none", "smooth": 0.2}]
        ui.echart(o).classes("w-full").style("height:210px")
        rows = "".join(f"<tr><td>{i + 1}</td><td>{_n(x.km, 2)} km</td><td>{tq.mmss(x.sec)}</td><td>{_pace(x.allure)}</td>"
                       f"<td>{f'{x.hr:.0f}' if x.hr else '–'}</td><td>{x.dplus:.0f} m</td></tr>" for i, x in enumerate(laps))
        with ui.expansion("Détail des tours").classes("w-full dr-label"):
            ui.html('<div class="dr-scroll"><table class="dr-table"><thead><tr><th>Tour</th><th>Distance</th><th>Temps</th><th>Allure</th>'
                    f"<th>Cardio</th><th>D+</th></tr></thead><tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full")


# ---------- onglet Technique ----------

def _trend(title: str, sub: str, months, values, unit: str, d: int) -> None:
    with theme.panel():
        ui.label(title).classes("dr-h2")
        ui.label(sub).classes("dr-muted dr-small")
        vals = [round(v, d) if v else None for v in values]
        known = [v for v in vals if v]
        if len(known) < 2:
            ui.label("Pas encore assez de sorties.").classes("dr-small mt-3")
            return
        pad = (max(known) - min(known)) * 0.35 or 1
        o = theme.echart_base()
        o["grid"]["top"] = 22
        o["xAxis"]["data"] = months
        o["yAxis"].update({"min": round(min(known) - pad, d), "max": round(max(known) + pad, d), "splitNumber": 4})
        o["series"] = [{"name": unit, "type": "line", "data": vals, "color": {"Rendement": theme.SAPIN, "Cadence": theme.OR_CLAIR, "Longueur de foulée": theme.LICHEN}.get(title, theme.JONQUILLE), "symbol": "circle", "symbolSize": 7, "connectNulls": True,
                        "lineStyle": {"width": 2.5}}]
        ui.echart(o).classes("w-full mt-2").style("height:200px")


def technique_tab(conn, today: date) -> None:
    niv, vo2, hi, lo = tq.niveau(conn, today), tq.vo2max(conn, today), tq.fc_max(conn, today), tq.fc_repos(conn, today)
    if not niv:
        with theme.panel():
            ui.label("Pas encore de données techniques").classes("dr-h2")
            ui.label("Elles arrivent avec la prochaine synchro Garmin.").classes("dr-muted dr-small mt-1")
        return
    seuil = tq.allure(niv.vdot, 0.88)
    with ui.element("div").classes("dr-grid four"):
        tile("VO2max de la montre", _n(vo2[0]) if vo2 else "–", "ml/kg/min", "Estimation de Garmin, souvent un peu haute.")
        tile("Niveau calculé", _n(niv.vdot, 1), "VDOT", f"D'après ton {niv.source}, le {niv.day:%d/%m}.")
        tile("Allure au seuil", _pace(seuil), "/km", f"Soit {_n(60 / seuil, 1)} km/h sur le plat.")
        tile("Cardio max et repos", f"{hi or '–'}", f"/ {lo or '–'}", "Max estimé sur tes sorties, repos mesuré la nuit.")

    s_ = theme.sections(["Allures et zones", "Évolution", "Records"], gap="mt-5")
    with s_["Allures et zones"]:
        with ui.element("div").classes("dr-grid halves"):
            with theme.panel():
                ui.label("Tes allures de travail").classes("dr-h2")
                ui.label("Sur le plat, sans vent. En côte ou sur sentier, fie-toi au cardio et au souffle.").classes("dr-muted dr-small mb-2")
                for name, slow, fast, why in tq.allures(niv.vdot):
                    with ui.element("div").classes("dr-row"):
                        with ui.column().classes("gap-0 grow"):
                            ui.label(name).classes("dr-h2")
                            ui.label(why).classes("dr-muted dr-small")
                        ui.label(f"{_pace(fast)} à {_pace(slow)}").classes("dr-tab").style("font-weight:600;white-space:nowrap")
            with theme.panel():
                ui.label("Tes zones cardio").classes("dr-h2")
                zones = tq.fc_zones(conn, today)
                if zones:
                    ui.label("Calculées entre ton cardio de repos et ton max. Elles peuvent différer de celles de la montre.").classes("dr-muted dr-small mb-2")
                    for i, (name, a, b) in enumerate(zones):
                        with ui.element("div").classes("dr-row"):
                            ui.html(f'<i style="display:block;width:10px;height:26px;border-radius:5px;background:{theme.ZONES[i]}"></i>', sanitize=False)
                            ui.label(name).classes("grow")
                            ui.label(f"{a} à {b}").classes("dr-tab").style("font-weight:600")
                    ui.label(f"Pour tes footings, reste sous {zones[1][2]} battements.").classes("dr-alert mt-3")
                else:
                    ui.label("Il faut quelques nuits avec la montre et une dizaine de sorties avec cardio.").classes("dr-muted dr-small mt-1")

    with s_["Évolution"]:
        months = tq.par_mois(conn, today)
        lab = [m.label for m in months]
        with ui.element("div").classes("dr-grid halves"):
            _trend("Rendement", "Mètres parcourus à chaque battement, sorties plates. Plus c'est haut, mieux c'est.", lab,
                   [m.m_par_battement for m in months], "m par battement", 2)
            _trend("VO2max de la montre", "Moyenne de chaque mois.", lab, [m.vo2max for m in months], "ml/kg/min", 1)
            _trend("Cadence", "Pas par minute, sorties plates. Elle dépend de l'allure : regarde la tendance, pas un chiffre idéal.", lab,
                   [m.cadence for m in months], "pas/min", 0)
            _trend("Longueur de foulée", "En mètres, sorties plates.", lab, [m.foulee_m for m in months], "m", 2)

    with s_["Records"]:
        with ui.element("div").classes("dr-grid halves"):
            with theme.panel():
                ui.label("Meilleurs temps").classes("dr-h2")
                ui.label("Meilleur passage mesuré pendant une sortie, et temps équivalent à ton niveau actuel.").classes("dr-muted dr-small")
                best = {m.dist: m for m in tq.meilleurs(conn, today)}
                rows = ""
                for name, dist in (("1 km", 1000), *tq.EQUIV):
                    m = best.get(dist)
                    rows += (f"<tr><td>{name}</td><td>{tq.mmss(m.sec) if m else '–'}</td><td>{f'{m.day:%d/%m/%y}' if m else ''}</td>"
                             f'<td style="font-weight:600">{tq.mmss(tq.temps(niv.vdot, dist))}</td></tr>')
                ui.html('<div class="dr-scroll"><table class="dr-table"><thead><tr><th></th><th>Mesuré</th><th>Le</th><th>Équivalent</th></tr></thead>'
                        f"<tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-2")
                ui.label("Les équivalents sur semi et marathon supposent un entraînement long que tu n'as pas encore.").classes("dr-muted dr-small mt-3")
            with theme.panel():
                ui.label("Vitesse de montée").classes("dr-h2")
                ui.label("Mètres grimpés par heure sur la sortie entière, descentes comprises. Sorties vallonnées de l'année.").classes("dr-muted dr-small")
                up = tq.montees(conn, today)
                if not up:
                    ui.label("Aucune sortie vallonnée pour l'instant. La première apparaîtra ici.").classes("dr-small mt-3")
                else:
                    rows = "".join(f"<tr><td>{m.day:%d/%m/%y}</td><td>{_n(m.km, 1)} km</td><td>{m.dplus:.0f} m</td>"
                                   f'<td style="font-weight:600">{m.m_par_h:.0f} m/h</td></tr>' for m in up[:6])
                    ui.html('<div class="dr-scroll"><table class="dr-table"><thead><tr><th>Sortie</th><th>Distance</th><th>D+</th><th>Montée</th></tr></thead>'
                            f"<tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-2")
                    ui.label("Repère : finir le Grand Ballon en 12 h demande environ 290 m/h du début à la fin.").classes("dr-muted dr-small mt-3")


# ---------- onglet Récupération ----------

def recovery_tab(conn, today: date) -> None:
    nights = {n.day: n for n in forme.nights(conn, today - timedelta(days=27), today)}
    days = [today - timedelta(days=i) for i in range(27, -1, -1)]
    if not nights:
        with theme.panel():
            ui.label("Pas encore de nuits enregistrées").classes("dr-h2")
            ui.label("Elles arrivent avec la prochaine synchro Garmin, si tu dors avec ta montre.").classes("dr-muted dr-small mt-1")
        return
    week = [nights[d] for d in days[-7:] if d in nights]

    def avg(field):
        v = [getattr(n, field) for n in week if getattr(n, field)]
        return sum(v) / len(v) if v else None

    sl, bb, rh = avg("sleep_min"), avg("bb_wake"), avg("rhr")
    with ui.element("div").classes("dr-grid two"):
        forme_panel(conn, today)
        with ui.column().classes("dr-panel gap-0"):
            ui.label("Moyenne des 7 dernières nuits").classes("dr-label mb-3")
            ui.html('<div class="dr-kv">' + "".join(f"<span>{a}</span><b>{b}</b>" for a, b in (
                ("Sommeil", forme.hm(sl) if sl else "–"), ("Body Battery au réveil", _n(bb) if bb else "–"),
                ("Cardio de repos", _n(rh) if rh else "–"))) + "</div>", sanitize=False).classes("w-full")
    scores = [forme.score(conn, d) for d in days]
    x = [f"{d:%d/%m}" for d in days]

    def chart(title, sub, data, kind, lo, hi=None, color=theme.JONQUILLE):
        with theme.panel():
            ui.label(title).classes("dr-h2")
            ui.label(sub).classes("dr-muted dr-small")
            o = theme.echart_base()
            o["grid"]["top"] = 22
            o["xAxis"]["data"] = x
            o["yAxis"].update({"min": lo, **({"max": hi} if hi else {})})
            o["series"] = [{"name": title, "type": kind, "data": data, "color": color, "symbol": "none", "connectNulls": False,
                            "itemStyle": {"borderRadius": 4}, "lineStyle": {"width": 2.5}}]
            ui.echart(o).classes("w-full mt-2").style("height:200px")

    rhr = [nights[d].rhr if d in nights else None for d in days]
    known = [v for v in rhr if v] or [50]
    with ui.element("div").classes("dr-grid halves mt-4"):
        chart("Score de forme", "Sur 100, les 4 dernières semaines.", [f.score if f else None for f in scores], "bar", 0, 100, theme.SAPIN)
        chart("Sommeil", "Heures par nuit. Un trou : la montre n'était pas au poignet.",
              [round(nights[d].sleep_min / 60, 1) if d in nights and nights[d].sleep_min else None for d in days], "bar", 0, None, theme.OR)
        chart("Cardio de repos", "Il monte quand tu es fatigué ou que tu couves quelque chose.", rhr, "line", min(known) - 3, max(known) + 3, theme.BALISE)
        chart("Body Battery au réveil", "Ta réserve d'énergie le matin, sur 100.",
              [nights[d].bb_wake if d in nights else None for d in days], "bar", 0, 100)
    with ui.expansion("Comment le score est calculé").classes("w-full dr-label mt-4"):
        ui.label("40 % durée de sommeil (8 h = plein score), 35 % Body Battery au réveil, 25 % cardio de repos comparé à ta médiane des 4 "
                 "dernières semaines. Sous 40, ou après une nuit de moins de 5 h 30, la séance dure du jour devient un footing. Tu peux la "
                 "reprendre. Les phases de sommeil ne comptent pas : ta montre les mesure mal. Ce n'est pas un avis médical.").classes("dr-small")
