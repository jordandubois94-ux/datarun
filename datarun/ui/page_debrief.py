"""Page « Débrief » : analyse complète de la dernière sortie (ou d'une autre), courbes, répétitions, zones et commentaire."""
from __future__ import annotations

import html
from math import cos, radians

from nicegui import run, ui

from datarun import debrief as db, garmin_sync, journal, storage
from datarun.config import DB_PATH
from datarun.ui import theme
from datarun.ui.page_course import date_fr

PACE_COLORS = ["#4a4b52", *theme.ZONES]
JOUR = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
TOOLTIP = """p => {
  const m = p[0].value[0], s = Math.round(m * 60), v = {};
  p.forEach(x => { v[x.seriesName] = x.value[1]; });
  let out = `<b>${Math.floor(s / 60)}'${String(s % 60).padStart(2, '0')}</b>`;
  const k = v['Vitesse'];
  if (k != null) {
    const q = k > 3 ? Math.round(3600 / k) : 0;
    out += `<br>${k.toFixed(1).replace('.', ',')} km/h` + (q ? `, soit ${Math.floor(q / 60)}'${String(q % 60).padStart(2, '0')}/km` : '');
  }
  if (v['Cardio'] != null) out += `<br>${v['Cardio']} bpm`;
  if (v['Cadence'] != null) out += `<br>${v['Cadence']} pas/min`;
  if (v['Altitude'] != null) out += `<br>${Math.round(v['Altitude'])} m d'altitude`;
  return out;
}"""


def up(t: str) -> str:
    return t[:1].upper() + t[1:]


def _min(v: float) -> str:
    s = int(round(v * 60))
    return f"{s // 60}'{s % 60:02d}"


def _fetch(ids: list[int]) -> str:
    """Télécharge les courbes manquantes. Renvoie un message d'erreur, ou une chaîne vide."""
    conn = storage.connect(DB_PATH)
    try:
        client = garmin_sync.login_client()
        for i in db.missing(conn, ids):
            db.fetch(conn, client, i)
        return ""
    except Exception as e:
        return f"Je n'ai pas pu récupérer les courbes de la montre : {e}"
    finally:
        conn.close()


def kpis(d: db.Debrief) -> str:
    return '<div class="drd-kpi">' + "".join(
        f'<div><div class="dr-label">{html.escape(a)}</div><div class="v">{html.escape(v)}<small>{html.escape(u)}</small></div>'
        f'<div class="n">{html.escape(n)}</div></div>' for a, v, u, n in d.chiffres) + "</div>"


def points(items: list[str], color: str) -> None:
    ui.html(f'<ul class="drd-list" style="--c:{color}">' + "".join(f"<li>{html.escape(x)}</li>" for x in items) + "</ul>", sanitize=False).classes("w-full")


def mini(d: db.Debrief) -> str:
    """Vitesse et cardio de toute la séance, sans axe : la forme se lit d'un coup d'œil, le détail est dans « Courbes »."""
    c = d.courbe
    W, H = 1000, 120
    if not c or len(c.t) < 10 or not c.t[-1]:
        return ""

    def line(vals, lo, hi, smooth):
        pts = []
        for i, t in enumerate(c.t):
            w = [v for v in vals[max(0, i - smooth):i + smooth + 1] if v is not None]
            if w:
                pts.append((t / c.t[-1] * W, H - 4 - min(max((sum(w) / len(w) - lo) / (hi - lo), 0), 1) * (H - 12)))
        step = max(len(pts) // 500, 1)
        return pts[::step] + pts[-1:]

    speed, hr = sorted(v for v in c.v if v is not None), [v for v in c.hr if v]
    if len(speed) < 10:
        return ""
    path = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in line(c.v, 0, max(speed[int(len(speed) * 0.99)] * 1.06, 1), 2))
    bands = "".join(f'<rect x="{b.debut / c.t[-1] * W:.1f}" y="0" width="{b.sec / c.t[-1] * W:.1f}" height="{H}" fill="{theme.JONQUILLE}" opacity=".13"/>' for b in d.reps)
    heart = f'<path class="h" d="M{"L".join(f"{x:.1f} {y:.1f}" for x, y in line(c.hr, min(hr) - 15, max(hr) + 4, 2))}"/>' if len(hr) > 10 else ""
    return (f'<svg class="drd-mini" viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="Vitesse et cardio pendant la séance">'
            f'<defs><linearGradient id="dr-mini" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{theme.JONQUILLE}" stop-opacity=".3"/>'
            f'<stop offset="1" stop-color="{theme.JONQUILLE}" stop-opacity="0"/></linearGradient></defs>'
            f'{bands}<path d="{path}L{W} {H}L0 {H}Z" fill="url(#dr-mini)"/>{heart}<path class="l" d="{path}"/></svg>'
            f'<div class="dr-legend mt-2"><b><i style="background:{theme.JONQUILLE}"></i>vitesse</b>' + (f'<b><i style="background:{theme.BALISE}"></i>cardio</b>' if heart else "") + "</div>")


def curves(d: db.Debrief) -> None:
    """Vitesse, cardio, cadence et altitude sur le même axe de temps."""
    c = d.courbe
    x = [round(t / 60, 3) for t in c.t]

    def data(vals, smooth=0):
        out = []
        for i, v in enumerate(vals):
            if smooth and v is not None:
                w = [k for k in vals[max(0, i - smooth):i + smooth + 1] if k is not None]
                v = round(sum(w) / len(w), 2)
            out.append([x[i], v])
        return out

    rows = [("Vitesse", "km/h", data(c.v, 1), theme.JONQUILLE, 170), ("Cardio", "bpm", data(c.hr), theme.BALISE, 170),
            ("Cadence", "pas/min", data([v if v and v > 100 else None for v in c.cad]), theme.OR_CLAIR, 90), ("Altitude", "m", data(c.alt), "#8a8880", 80)]
    rows = [r for r in rows if sum(v is not None for _, v in r[2]) > 5]
    top, grids, xs, ys, series = 30, [], [], [], []
    for i, (name, unit, dat, col, h) in enumerate(rows):
        known = [v for _, v in dat if v is not None]
        grids.append({"left": 48, "right": 12, "top": top, "height": h})
        top += h + 34
        xs.append({"type": "value", "gridIndex": i, "min": 0, "max": x[-1], "axisLine": {"show": False}, "axisTick": {"show": False}, "splitLine": {"show": False},
                   "axisLabel": {"show": i == len(rows) - 1, "hideOverlap": True, "color": theme.BRUME, ":formatter": "v => Math.round(v) + ' min'"},
                   "axisPointer": {"label": {"show": False}}})
        lo = 0 if name == "Vitesse" else int(min(known) // 10 * 10)
        ys.append({"type": "value", "gridIndex": i, "min": lo, "max": int(-(-max(known) // (2 if name == "Vitesse" else 10)) * (2 if name == "Vitesse" else 10)),
                   "name": f"{name} ({unit})", "nameLocation": "end", "nameTextStyle": {"align": "left", "padding": [0, 0, 0, -40], "color": theme.LICHEN, "fontWeight": 600},
                   "splitNumber": 4 if h > 100 else 2, "splitLine": {"lineStyle": {"color": theme.GRILLE}}, "axisLabel": {"color": theme.BRUME, "fontSize": 12}})
        s = {"name": name, "type": "line", "xAxisIndex": i, "yAxisIndex": i, "data": dat, "color": col, "symbol": "none", "lineStyle": {"width": 1.8},
             "sampling": "lttb"}
        if name == "Altitude":
            s["areaStyle"] = {"opacity": 0.25}
        marks = []
        if name == "Vitesse" and d.reps:
            marks = [[{"xAxis": round(b.debut / 60, 3), "itemStyle": {"color": "rgba(200,164,77,.16)"}}, {"xAxis": round((b.debut + b.sec) / 60, 3)}] for b in d.reps]
        if name == "Cardio" and d.zones[0][1]:
            for k, (_, a, b, _m) in enumerate(d.zones):
                marks.append([{"yAxis": a, "itemStyle": {"color": theme.ZONES[k], "opacity": 0.16}}, {"yAxis": b + 1 if b else 260}])
        if marks:
            s["markArea"] = {"silent": True, "data": marks}
        if len(c.parts) > 1:
            s["markLine"] = {"silent": True, "symbol": "none", "label": {"show": False}, "lineStyle": {"color": "#8a8880", "type": "dashed"},
                             "data": [{"xAxis": round(p / 60, 3)} for p in c.parts[1:]]}
        series.append(s)
    idx = list(range(len(rows)))
    ui.echart({
        "backgroundColor": "transparent", "animation": False, "textStyle": {"fontFamily": theme.FONT, "color": theme.BRUME},
        "grid": grids, "xAxis": xs, "yAxis": ys, "series": series, "axisPointer": {"link": [{"xAxisIndex": "all"}], "lineStyle": {"color": "#8a8880"}},
        "tooltip": {"trigger": "axis", "backgroundColor": "#121211", "borderWidth": 1, "borderColor": "#3a3935", "padding": [10, 14], "extraCssText": "box-shadow:0 14px 40px rgba(0,0,0,.6);border-radius:10px",
                    "textStyle": {"color": theme.LICHEN, "fontFamily": theme.FONT}, ":formatter": TOOLTIP},
        "dataZoom": [{"type": "slider", "xAxisIndex": idx, "top": top + 2, "height": 22, "showDetail": False, "borderColor": "transparent", "backgroundColor": "#121211",
                      "fillerColor": "rgba(200,164,77,.16)", "handleStyle": {"color": theme.JONQUILLE}, "showDataShadow": False}],
    }).classes("w-full mt-2").style(f"height:{top + 30}px")


def rep_panel(d: db.Debrief) -> None:
    with theme.panel():
        ui.label("Répétition par répétition").classes("dr-h2")
        ui.label(f"{db.structure(d.reps)}" + (f", {d.sous_titre}" if d.sous_titre else "") + ".").classes("dr-muted dr-small")
        o = theme.echart_base()
        o["grid"] = {"left": 44, "right": 44, "top": 44, "bottom": 28}
        o["xAxis"]["data"] = [str(i + 1) for i in range(len(d.reps))]
        kmh = [round(b.kmh, 2) for b in d.reps]
        hr = [round(b.hr) if b.hr else None for b in d.reps]
        o["yAxis"] = [{**o["yAxis"], "name": "km/h", "min": int(min(kmh) - 2), "max": int(max(kmh) + 1.5)}]
        o["series"] = [{"name": "Vitesse", "type": "bar", "data": kmh, "color": theme.ECORCE, "itemStyle": {"borderRadius": 1}, "barMaxWidth": 46,
                        "label": {"show": len(kmh) <= 12, "position": "insideBottom", "color": theme.LICHEN, "fontSize": 12, ":formatter": "p => String(p.value.toFixed(1)).replace('.', ',')"}}]
        if any(hr):
            known = [v for v in hr if v]
            o["yAxis"].append({"type": "value", "name": "bpm", "min": min(known) // 10 * 10 - 20, "max": max(known) // 10 * 10 + 10, "splitLine": {"show": False},
                               "axisLabel": {"color": theme.BRUME, "fontSize": 12}})
            o["series"].append({"name": "Cardio moyen", "type": "line", "yAxisIndex": 1, "data": hr, "color": theme.BALISE, "symbol": "circle", "symbolSize": 7})
        ui.echart(o).classes("w-full mt-2").style("height:250px")
        best = min(range(len(d.reps)), key=lambda i: d.reps[i].sec if db._cv([b.km for b in d.reps]) < 4 else d.reps[i].allure)
        n = lambda v: f"{v:.0f}" if v else "–"  # noqa: E731
        rows = ""
        for i, b in enumerate(d.reps):
            cls = ("best " if i == best else "") + ("sep" if i and d.reps[i - 1].serie != b.serie else "")
            rows += (f'<tr class="{cls}"><td>{i + 1}</td><td>{b.km * 1000:.0f} m</td><td>{db._mn(b.sec)}</td><td>{db.allure(b.allure)}</td>'
                     f"<td>{db._fr(b.kmh)}</td><td>{n(b.hr)}</td><td>{n(b.hr_max)}</td><td>{n(b.cad)}</td><td>{db._mn(b.recup_sec) if b.recup_sec else '–'}</td>"
                     f"<td>{f'{-b.chute:+.0f}' if b.chute is not None else '–'}</td></tr>")
        ui.html('<div class="dr-scroll"><table class="dr-table drd"><thead><tr><th>N°</th><th>Distance</th><th>Temps</th><th>Allure</th><th>km/h</th><th>Cardio</th>'
                f"<th>Max</th><th>Cadence</th><th>Récup</th><th>Cardio après 1 min</th></tr></thead><tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-3")


def km_panel(d: db.Debrief) -> None:
    hilly = any(k.dplus >= 15 for k in d.kms)
    full = [k for k in d.kms if k.km > 0.99] or d.kms
    fast, slow = min(k.allure for k in full), max(k.allure for k in full)
    with theme.panel():
        ui.label("Kilomètre par kilomètre").classes("dr-h2")
        ui.label("Plus la barre est longue, plus tu vas vite." + (" « Au plat » : l'allure que vaudrait ton effort sans la pente." if hilly else "")).classes("dr-muted dr-small")
        rows = ""
        for k in d.kms:
            w = 30 + 70 * max(0.0, min(1.0, (slow - k.allure) / (slow - fast))) if slow > fast else 70
            rows += (f'<tr class="{"best" if k is min(full, key=lambda z: z.allure) else ""}"><td>{k.nom}</td><td style="width:40%;min-width:90px"><div class="dr-meter" style="height:10px"><i style="width:{w:.0f}%"></i></div></td>'
                     f"<td>{db.allure(k.allure)}</td><td>{db._fr(60 / k.allure)}</td><td>{f'{k.hr:.0f}' if k.hr else '–'}</td><td>{f'{k.cad:.0f}' if k.cad else '–'}</td>"
                     + (f"<td>+{k.dplus:.0f} m</td><td>{db.allure(k.ajustee) if k.ajustee else '–'}</td>" if hilly else "") + "</tr>")
        ui.html('<div class="dr-scroll"><table class="dr-table drd"><thead><tr><th>Km</th><th></th><th>Allure</th><th>km/h</th><th>Cardio</th><th>Cadence</th>'
                + ("<th>Montée</th><th>Au plat</th>" if hilly else "") + f"</tr></thead><tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-2")


def bars(rows: list[tuple[str, str, float]], colors: list[str]) -> str:
    tot = sum(m for *_, m in rows) or 1
    return "".join(f'<div class="drd-bar"><span>{html.escape(a)}<small>{html.escape(b)}</small></span><div class="b"><i style="width:{m / tot * 100:.1f}%;background:{colors[i]}"></i></div>'
                   f"<b>{_min(m)}<small>{m / tot * 100:.0f} %</small></b></div>" for i, (a, b, m) in enumerate(rows))


def trace(c: db.Courbe) -> str:
    """Le tracé vu de dessus, coloré selon la vitesse. Rien n'est envoyé sur Internet : pas de fond de carte."""
    pts = [(la, lo, v or 0, t) for la, lo, v, t in zip(c.lat, c.lon, c.v, c.t) if la is not None and lo is not None]
    if len(pts) < 20:
        return ""
    k = cos(radians(pts[0][0]))
    xs, ys = [p[1] * k for p in pts], [-p[0] for p in pts]
    w, h = max(xs) - min(xs) or 1e-6, max(ys) - min(ys) or 1e-6
    s = min(560 / w, 300 / h)
    W, H = w * s + 24, h * s + 24
    xy = [((x - min(xs)) * s + 12, (y - min(ys)) * s + 12) for x, y in zip(xs, ys)]
    v = sorted(p[2] for p in pts)
    q = [v[int(len(v) * z)] for z in (0.25, 0.5, 0.75)]
    cols = ["#4a4944", "#8a8880", theme.OR, theme.OR_CLAIR]
    groups: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: []}
    for i in range(len(xy) - 1):
        if pts[i + 1][3] - pts[i][3] < 60:
            (a, b), (x, y) = xy[i], xy[i + 1]
            groups[sum(pts[i][2] > z for z in q)].append(f"M{a:.1f} {b:.1f}L{x:.1f} {y:.1f}")
    paths = "".join(f'<path d="{"".join(g)}" stroke="{cols[i]}"/>' for i, g in groups.items())
    return (f'<svg class="drd-trace" viewBox="0 0 {W:.0f} {H:.0f}" role="img" aria-label="Tracé de la séance, plus clair quand tu vas plus vite">'
            f'<g fill="none" stroke-width="3.2" stroke-linecap="round">{paths}</g>'
            f'<circle cx="{xy[0][0]:.1f}" cy="{xy[0][1]:.1f}" r="6" fill="{theme.OR}" stroke="#fff" stroke-width="2"/></svg>')


def compare_text(d: db.Debrief) -> str:
    me, last = d.comparables[0], d.comparables[1]
    dp, txt = (me[2] - last[2]) * 60, f"Par rapport au {last[0]:%d/%m} : "
    txt += f"{abs(dp):.0f} s/km plus {'vite' if dp < 0 else 'lentement'}" if abs(dp) >= 2 else "même allure"
    if me[3] and last[3]:
        dh = me[3] - last[3]
        txt += f", avec {abs(dh):.0f} battements de {'plus' if dh > 0 else 'moins'}" if abs(dh) >= 2 else ", avec le même cardio"
    return txt + (". Les formats ne sont pas identiques : compare la tendance." if me[1] != last[1] else ".")


def build(conn_factory, today_fn) -> None:
    @ui.page("/debrief")
    def debrief_page(seance: int | None = None):
        conn = conn_factory()
        st = {"id": seance, "err": "", "loading": False, "onglet": None}

        def current(items):
            return next((s for s in items if s.group_id == st["id"]), None) or (items[0] if items and st["id"] is None else None)

        def go(gid: int):
            ui.navigate.to(f"/debrief?seance={gid}")

        async def load():
            s = current(db.sorties(conn, today_fn(), 1500))
            if s and db.missing(conn, s.activity_ids):
                st["loading"] = True
                content.refresh()
                st["err"] = await run.io_bound(_fetch, s.activity_ids)
                st["loading"] = False
                content.refresh()

        @ui.refreshable
        def content():
            today = today_fn()
            items = db.sorties(conn, today)
            s = current(items) or current(db.sorties(conn, today, 1500))
            if not s:
                with theme.panel():
                    ui.label("Pas encore de sortie à analyser").classes("dr-h2")
                    ui.label("Synchronise ta montre depuis Aujourd'hui, puis reviens ici.").classes("dr-muted dr-small mt-1")
                return
            d = db.analyse(conn, s, today)

            # --- en-tête
            ids = [x.group_id for x in items]
            pos = ids.index(s.group_id) if s.group_id in ids else None
            with ui.row().classes("w-full items-end justify-between gap-4 mb-5"):
                with ui.column().classes("gap-1").style("min-width:0"):
                    day = "Ta séance du jour, " if s.day == today else ""
                    ui.label(up(f"{day}{date_fr(s.day)} à {s.start:%H:%M}") + (f". {up(d.meteo)}" if d.meteo else "")).classes("dr-label")
                    ui.label(d.titre).classes("dr-title")
                    if d.sous_titre:
                        ui.label(up(d.sous_titre)).classes("dr-muted")
                with ui.row().classes("items-center gap-2 no-wrap"):
                    if pos is not None and pos + 1 < len(ids):
                        ui.button(icon="chevron_left", on_click=lambda: go(ids[pos + 1]), color=None).props('flat round aria-label="Séance précédente"')
                    ui.select({x.group_id: f"{JOUR[x.day.weekday()]} {x.day:%d/%m}, {db._fr(x.distance_km)} km" for x in items[:80]},
                              value=s.group_id if s.group_id in ids[:80] else None, label="Séance", on_change=lambda e: go(e.value)) \
                        .props("outlined dense").style("min-width:190px")
                    if pos:
                        ui.button(icon="chevron_right", on_click=lambda: go(ids[pos - 1]), color=None).props('flat round aria-label="Séance suivante"')
            if st["loading"]:
                ui.label("Je récupère les courbes de ta montre…").classes("dr-alert mb-4")
            elif st["err"]:
                ui.label(st["err"]).classes("dr-alert bad mb-4")

            ui.html(kpis(d), sanitize=False).classes("w-full")

            detail_nom = "Détail" if d.reps or d.kms else None
            s_ = theme.sections([x for x in ("Résumé", "Courbes" if d.courbe else None, detail_nom, "Intensité", "Comparaison") if x], st, "mt-5")
            with s_["Résumé"]:
                # --- commentaire
                with ui.element("div").classes("dr-grid two"):
                    with theme.panel():
                        ui.label("L'analyse du coach").classes("dr-label")
                        ui.label(d.verdict).classes("drd-verdict mt-2")
                        if art := mini(d):
                            ui.html(art, sanitize=False).classes("w-full mt-4")
                        if d.bien:
                            ui.label("Ce qu'on voit").classes("dr-h2 mt-5")
                            points(d.bien, theme.SAPIN)
                        if d.mieux:
                            ui.label("À travailler").classes("dr-h2 mt-4")
                            points(d.mieux, theme.BALISE)
                    with ui.column().classes("gap-4 w-full"):
                        with theme.panel():
                            ui.label("Pour la suite").classes("dr-h2")
                            points(d.suite, theme.JONQUILLE)
                        if d.prevu:
                            with theme.panel():
                                ui.label("Ce qui était prévu").classes("dr-h2")
                                ui.label(d.prevu.title).classes("mt-2").style("font-weight:600")
                                ui.label(d.prevu.description).classes("dr-muted dr-small")
                                ui.html(f'<div class="dr-kv mt-3"><span>Durée</span><b>{s.duration_min:.0f} min<small>prévu {d.prevu.duration_min} min</small></b>'
                                        f'<span>Montée</span><b>{s.dplus_m:.0f} m<small>prévu {d.prevu.dplus_m} m</small></b></div>', sanitize=False).classes("w-full")
                        feeling(d)

            if d.courbe:
                with s_["Courbes"]:
                    with ui.column().classes("dr-panel gap-0"):
                        ui.label("Les courbes").classes("dr-h2")
                        ui.label("Passe le curseur pour lire chaque instant, et règle la barre du bas pour zoomer."
                                 + (" Bandes dorées : tes répétitions." if d.reps else "") + (" Trait pointillé : passage de l'échauffement à la suite." if len(d.courbe.parts) > 1 else "")
                                 + (" Couleurs derrière le cardio : tes zones." if d.zones[0][1] else "")).classes("dr-muted dr-small")
                        curves(d)

            if detail_nom:
                with s_[detail_nom]:
                    if d.reps:
                        with ui.element("div").classes("w-full"):
                            rep_panel(d)
                    elif d.kms:
                        with ui.element("div").classes("w-full"):
                            km_panel(d)

            with s_["Intensité"]:
                # --- intensité
                with ui.element("div").classes("dr-grid halves"):
                    if sum(m for *_, m in d.zones) > 0:
                        with theme.panel():
                            ui.label("Temps par zone cardio").classes("dr-h2")
                            ui.label("Zones de ta montre, en battements par minute.").classes("dr-muted dr-small mb-2")
                            rows = [(f"{n}", (f"{a} à {b}" if b else f"{a} et plus") if a else f"zone {i + 1}", m) for i, (n, a, b, m) in enumerate(d.zones)]
                            ui.html(bars(rows, theme.ZONES), sanitize=False).classes("w-full")
                    if d.allures:
                        with theme.panel():
                            ui.label("Temps par allure").classes("dr-h2")
                            ui.label("Repères calculés sur ton niveau actuel, sur le plat.").classes("dr-muted dr-small mb-2")
                            ui.html(bars(d.allures, PACE_COLORS), sanitize=False).classes("w-full")
                    if d.meilleurs:
                        with theme.panel():
                            ui.label("Meilleurs passages de la séance").classes("dr-h2")
                            dist = {"200 m": 0.2, "400 m": 0.4, "1 km": 1, "2 km": 2, "5 km": 5, "10 km": 10}
                            rows = "".join(f"<tr><td>{n}</td><td>{db.tq.mmss(sec)}</td><td>{db.allure(sec / 60 / dist[n])}/km</td><td>à {_min(t / 60)}</td></tr>" for n, sec, t in d.meilleurs)
                            ui.html('<div class="dr-scroll"><table class="dr-table drd"><thead><tr><th>Distance</th><th>Temps</th><th>Allure</th><th>Moment</th></tr></thead>'
                                    f"<tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-2")
                            ui.label("Mesuré au GPS, récupérations comprises.").classes("dr-muted dr-small mt-2")
            with s_["Comparaison"]:
                with ui.element("div").classes("dr-grid halves"):
                    if len(d.comparables) > 1:
                        with theme.panel():
                            ui.label("Comparée à tes séances semblables").classes("dr-h2")
                            ui.label(compare_text(d)).classes("dr-small mt-1")
                            rows = "".join(f'<tr class="{"me" if me else ""}"><td>{x:%d/%m}</td><td>{html.escape(n)}</td><td>{db.allure(p)}</td><td>{f"{h:.0f}" if h else "–"}</td></tr>'
                                           for x, n, p, h, me in d.comparables)
                            ui.html('<div class="dr-scroll"><table class="dr-table drd"><thead><tr><th>Date</th><th>Séance</th><th>Allure</th><th>Cardio</th></tr></thead>'
                                    f"<tbody>{rows}</tbody></table></div>", sanitize=False).classes("w-full mt-2")
                    if d.courbe and (svg := trace(d.courbe)):
                        with theme.panel():
                            ui.label("Le tracé").classes("dr-h2")
                            ui.label("Plus c'est clair, plus tu vas vite. Point doré : départ.").classes("dr-muted dr-small mb-3")
                            ui.html(svg, sanitize=False).classes("w-full")
                if len(d.comparables) <= 1 and not d.courbe:
                    ui.label("Pas encore de séance semblable à comparer.").classes("dr-muted")
            ui.label("Cette analyse vient de règles appliquées à tes données. Les allures et les zones sont des estimations, pas un test de labo ni un avis "
                     "médical.").classes("dr-faint dr-small mt-5")

        def feeling(d: db.Debrief):
            with theme.panel():
                ui.label("Ton ressenti").classes("dr-h2")
                meta = journal.get_meta(conn, d.s.group_id)
                mine = bool(meta and meta.rpe)
                ui.label("Effort perçu, de 1 à 10" + ("." if mine or not d.rpe else ". Repris de ta montre.")).classes("dr-muted dr-small")
                rpe = ui.slider(min=1, max=10, step=1, value=d.rpe or 5).props("markers snap label-always").classes("mt-8")
                feel = ui.select(journal.FEELINGS, value=d.feeling, label="Ressenti", clearable=True).props("outlined dense").classes("w-full mt-2")
                com = ui.textarea("Commentaire (jambes, météo, douleur…)", value=meta.comment if meta else "").props("outlined dense autogrow").classes("w-full mt-2")

                def save():
                    journal.save_meta(conn, d.s.group_id, rpe=int(rpe.value), feeling=feel.value, comment=com.value or "")
                    ui.notify("Ressenti enregistré", type="positive")
                    content.refresh()

                theme.btn("Enregistrer", save).classes("mt-3")

        with theme.page("Débrief"):
            content()
        ui.timer(0.3, load, once=True)
