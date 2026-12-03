"""Page « Mon niveau » : où tu en es, ce qui progresse, ce qui te limite pour 80 km."""
from __future__ import annotations

import html

from nicegui import ui

from datarun import niveau as nv, technique as tq
from datarun.ui import theme

PRINCIPALES = ("vo2", "vma", "seuil", "longue")
COURT = {"vo2": "VO2max", "vdot": "Niveau", "vma": "Vitesse", "seuil": "Seuil", "longue": "Endurance", "heures": "Volume", "dplus": "Montée", "descente": "Descente",
         "rendement": "Rendement", "repos": "Cardio de repos"}


def _delta(now: float | None, old: float | None, d: int, up: bool) -> str:
    if now is None or old is None:
        return ""
    x = round(now, d) - round(old, d)
    if abs(x) < 10 ** -d / 2:
        return '<span class="drn-d">stable depuis 3 mois</span>'
    good = (x > 0) == up
    return f'<span class="drn-d {"up" if good else "down"}">{"+" if x > 0 else "−"}{nv._fr(abs(x), d)} en 3 mois</span>'


def spark(vals: list[float | None]) -> str:
    ok = [(i, v) for i, v in enumerate(vals) if v is not None]
    if len(ok) < 3:
        return ""
    lo, hi = min(v for _, v in ok), max(v for _, v in ok)
    pts = [(i / (len(vals) - 1) * 196 + 2, 40 - (v - lo) / ((hi - lo) or 1) * 34) for i, v in ok]
    return (f'<svg class="drn-s" viewBox="0 0 200 46" preserveAspectRatio="none" aria-hidden="true"><path d="{"M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)}" '
            f'fill="none" stroke="{theme.JONQUILLE}" stroke-width="2.4" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>')


def build(conn_factory, today_fn) -> None:
    @ui.page("/niveau")
    def niveau_page():
        conn = conn_factory()
        n = nv.analyse(conn, today_fn())

        with theme.page("Mon niveau"):
            ui.label(f"Mon niveau : {nv._fr(n.now.vdot)}" if n.now.vdot else "Mon niveau").classes("dr-label")
            ui.label(n.titre).classes("dr-title mt-1")
            for i, p in enumerate(n.phrases[:2]):
                ui.label(p).classes("drd-verdict mt-3" if i == 0 else "dr-muted mt-2").style("max-width:74ch")
            if not n.now.vdot:
                ui.label("Synchronise ta montre depuis Ma journée : l'analyse se remplit toute seule.").classes("dr-muted mt-3")
                return

            cells = ""
            for k in PRINCIPALES:
                name, unit, d, up, _ = nv.MESURES[k]
                v = getattr(n.now, k)
                cells += (f'<div><div class="dr-label">{name}</div><div class="v">{nv._fr(v, d) if v is not None else "–"}<small>{unit}</small></div>'
                          f'<div class="n">{_delta(v, getattr(n.m3, k), d, up) or "pas de comparaison"}</div>{spark([getattr(e, k) for e in n.mois])}</div>')
            ui.html(f'<div class="drd-kpi">{cells}</div>', sanitize=False).classes("w-full mt-6")

            s = theme.sections(["Profil", "Progression", "Temps possibles"], gap="mt-6")
            with s["Profil"]:
                with theme.panel():
                    ui.label("Ton profil pour finir 80 km en montagne").classes("dr-h2")
                    ui.label("Barre dorée : aujourd’hui. Trait blanc : il y a 3 mois.").classes("dr-muted dr-small mb-2")
                    for a in n.axes:
                        mark = f'<u style="left:{a.avant}%"></u>' if a.avant is not None else ""
                        ui.html(f'<div class="drn-axe"><div><b>{a.nom}</b><small>{html.escape(a.valeur)}</small></div>'
                                f'<div class="b"><i style="width:{max(a.score, 2)}%"></i>{mark}</div><strong>{a.score}</strong></div>', sanitize=False).classes("w-full")
                    for p in n.phrases[2:]:
                        ui.label(p).classes("dr-small mt-2")
                    with ui.expansion("Que veut dire 100 ?").classes("w-full dr-label mt-2"):
                        for a in n.axes:
                            ui.label(f"{a.nom} : {a.repere}. {a.conseil}").classes("dr-small mt-1")
                        ui.label("Ces repères viennent de ton plan, pas d'une norme officielle.").classes("dr-muted dr-small mt-2")
            with s["Progression"]:
                with theme.panel():
                    st = {"k": "vdot"}

                    @ui.refreshable
                    def chart():
                        name, unit, d, up, why = nv.MESURES[st["k"]]
                        vals = [getattr(e, st["k"]) for e in n.mois]
                        vals = [round(v, d) if v is not None else None for v in vals]
                        known = [v for v in vals if v is not None]
                        ui.label(name).classes("dr-h2 mt-4")
                        ui.label(why + ("" if up else " Ici, plus bas est mieux.")).classes("dr-muted dr-small")
                        if len(known) < 2:
                            ui.label("Pas encore assez de données pour une courbe.").classes("mt-3")
                            return
                        pad = (max(known) - min(known)) * 0.25 or 1
                        o = theme.echart_base()
                        o["grid"]["top"] = 24
                        o["legend"]["show"] = False
                        o["xAxis"]["data"] = [f"{tq.MOIS[e.jour.month - 1]} {e.jour.year % 100}" for e in n.mois]
                        o["yAxis"].update({"min": max(0, round(min(known) - pad, d)), "max": round(max(known) + pad, d), "splitNumber": 4})
                        o["series"] = [{"name": f"{name} ({unit})", "type": "line", "data": vals, "color": theme.JONQUILLE, "symbol": "circle", "symbolSize": 8,
                                        "lineStyle": {"width": 3}, "areaStyle": {"opacity": 0.07}, "connectNulls": True}]
                        ui.echart(o).classes("w-full mt-2").style("height:300px")
                        rows = "".join(f"<span>{lab}</span><b>{nv._fr(v, d) + ' ' + unit if (v := getattr(e, st['k'])) is not None else '–'}</b>"
                                       for lab, e in (("Aujourd'hui", n.now), ("Il y a 3 mois", n.m3), ("Il y a 1 an", n.an)))
                        ui.html(f'<div class="dr-kv mt-3" style="max-width:420px">{rows}</div>', sanitize=False).classes("w-full")

                    ui.toggle(COURT, value="vdot", on_change=lambda e: (st.__setitem__("k", e.value), chart.refresh())) \
                        .props("unelevated no-caps toggle-color=primary toggle-text-color=white")
                    chart()
            with s["Temps possibles"]:
                with theme.panel():
                    ui.label("Ce que ton niveau vaut sur chaque distance").classes("dr-h2")
                    ui.label("À plat, bien reposé, et avec l'entraînement qui va avec la distance.").classes("dr-muted dr-small")
                    cols = [("Aujourd'hui", n.now), ("Il y a 3 mois", n.m3), ("Il y a 1 an", n.an)]
                    rows = "".join(f"<tr><td>{name}</td>" + "".join(f'<td{" style=font-weight:600" if i == 0 else ""}>{tq.mmss(tq.temps(e.vdot, dist)) if e.vdot else "–"}</td>'
                                                                  for i, (_, e) in enumerate(cols)) + "</tr>" for name, dist in (("1 km", 1000), *tq.EQUIV))
                    ui.html('<div class="dr-scroll"><table class="dr-table"><thead><tr><th></th>' + "".join(f"<th>{c}</th>" for c, _ in cols)
                            + f"</tr></thead><tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-2")
                    ui.label("Semi et marathon restent théoriques tant que ton volume est petit. Pour le Grand Ballon, regarde plutôt le pronostic : il tient compte "
                             "de la montagne et de la durée.").classes("dr-muted dr-small mt-3")
                    ui.link("Voir le pronostic", "/course").classes("dr-ocre dr-small mt-2")
            with ui.expansion("Comment c'est calculé").classes("w-full dr-label mt-4"):
                ui.label(f"Niveau actuel calculé d'après ton {n.now.source}. Les formules de Daniels transforment ce temps en un niveau, puis en allures. La VO2max "
                         "affichée est celle de ta montre. Endurance, volume et montée sont mesurés sur tes sorties réelles. Ce sont des estimations, pas un test "
                         "de labo.").classes("dr-small")
