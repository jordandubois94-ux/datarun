"""Identité sobre : fond gris très clair, cartes blanches, encre presque noire, un seul bleu pour agir et pour les données.

Le rouge et le vert ne servent qu'à dire « attention » et « fait ». Police du système sur iPhone et Mac, Inter ailleurs (embarquée
dans static/fonts). La feuille de style est dans static/style.css.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

from nicegui import ui

# Noms historiques (utilisés par les pages).
NUIT, ARDOISE, ARDOISE_2, COURBE = "#ffffff", "#ffffff", "#f5f5f7", "#d2d2d7"
LICHEN, BRUME, ECORCE = "#1d1d1f", "#6e6e73", "#6e6e73"
OCRE, BALISE, SAPIN, MIEL = "#0071e3", "#d70015", "#1f7a34", "#a35200"
JONQUILLE, MYRTILLE = "#0071e3", "#0071e3"
ZONES = ["#d5e3f0", "#9cc5ee", "#3d94e6", "#f0913a", "#d70015"]      # cardio, de très facile à maximal

INTENSITY_FR = {"facile": "facile", "modere": "modéré", "dur": "dur", "course": "course"}
LEVEL_COLOR = {"vert": SAPIN, "jaune": MIEL, "orange": "#b84300", "rouge": BALISE}

FONT = "-apple-system, BlinkMacSystemFont, Inter, sans-serif"
STYLE = Path(__file__).parent / "static" / "style.css"


def smooth_path(pts: list[tuple[float, float]]) -> str:
    """Courbe douce passant par les points (Catmull-Rom converti en Bézier)."""
    d = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        d.append(f"C{p1[0] + (p2[0] - p0[0]) / 6:.1f} {p1[1] + (p2[1] - p0[1]) / 6:.1f} "
                 f"{p2[0] - (p3[0] - p1[0]) / 6:.1f} {p2[1] - (p3[1] - p1[1]) / 6:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    return "".join(d)


# icônes au trait, 24 × 24
_ICONS = {
    "loupe": '<circle cx="10.500" cy="10.500" r="6"/><path d="m15.200 15.200 4.800 4.800"/>',
    "jour": '<path d="M3 19c3-1 4-7 7-7s3 4 5 4 3-3 6-3"/><circle cx="15.5" cy="6.5" r="2.8"/>',
    "plan": '<path d="M8 3v3M16 3v3M6 5h12a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V8a3 3 0 0 1 3-3z'
            'M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01"/>',
    "journal": '<path d="M4 16c2-5 5-1 7-6s4-6 5-2 2 3 4 2M4 21h16"/>',
    "sante": '<circle cx="12" cy="4.6" r="2.1"/><path d="M5.5 9.2c4.3 1.3 8.7 1.300 13 0M9.700 10.200c.4 3.400-.4 6.600-1.400 '
             '10.300M14.300 10.200c-.4 3.400.4 6.600 1.400 10.300M9.500 14.600c1.700.6 3.300.6 5 0"/>',
    "parcours": '<path d="M2.500 19c3-2 4.500-11 7-11s2.600 5 4.200 5 2-3 3.400-3c1.900 0 2.900 5.500 4.400 9"/>',
    "analyse": '<path d="M4 20v-6M10 20V8M16 20v-8M21 20V4"/>',
    "course": '<path d="M6 21V4c4-2 7 2 12 0v9c-5 2-8-2-12 0"/>',
    "debrief": '<path d="M2.500 13h3.500l2.500-7 4 13 3-9 1.500 3h4.500"/>',
    "courses": '<path d="M8 4h8v5a4 4 0 0 1-8 0zM8 5.500H4.500c0 3 1.300 4.500 3.700 4.700M16 5.500h3.500c0 3-1.300 4.500-3.700 4.700M12 13v4M8.500 20h7"/>',
    "materiel": '<path d="M3 15.500V9c2 1.500 4 1 5-1 2 3 5 5 9 5.500 2.500.3 4 1.500 4 3.500 0 1-.7 1.500-1.500 1.500h-14'
                'C4 18.500 3 17.500 3 15.500z"/>',
    "renfo": '<path d="M6 8v8M3 10v4M18 8v8M21 10v4M6 12h12"/>',
    "coach": '<path d="M20 11.500c0 4-3.600 7-8 7-1 0-2-.2-3-.5L4.500 20l1-3.500C4.500 15.200 4 13.500 4 11.500c0-4 3.600-7 8-7'
             's8 3 8 7z"/>',
    "reglages": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
}


def icon(name: str) -> str:
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{_ICONS.get(name, "")}</svg>'


# Rubriques du menu : (nom, icône, [(onglet, adresse, nom de la page)]). Tout le site est là, rien n'est caché ailleurs.
HUBS = [
    ("Aujourd'hui", "jour", [("Ma journée", "/", "Aujourd'hui"), ("Coach", "/coach", "Coach")]),
    ("Entraînement", "plan", [("Plan", "/plan", "Plan"), ("Débrief", "/debrief", "Débrief"), ("Séances", "/journal", "Séances"), ("Montre", "/montre", "Montre"), ("Muscu", "/muscu", "Muscu")]),
    ("Progrès", "analyse", [("Mon niveau", "/niveau", "Mon niveau"), ("Technique", "/analyse?vue=technique", "Technique"), ("Charge", "/analyse", "Charge"),
                            ("Récupération", "/analyse?vue=recup", "Récupération")]),
    ("Courses", "courses", [("Mes courses", "/courses", "Courses"), ("Parcours 3D", "/parcours", "Parcours"), ("Jour de course", "/course", "Jour de course"),
                            ("Matériel", "/materiel", "Matériel")]),
    ("Corps", "sante", [("Corps", "/sante", "Corps")]),
]


def apply() -> None:
    ui.dark_mode(False)
    ui.colors(primary=MYRTILLE, secondary=SAPIN, accent=JONQUILLE, dark=LICHEN, positive=SAPIN, negative=BALISE,
              warning=MIEL)
    v = int(STYLE.stat().st_mtime)
    ui.add_head_html(
        '<meta name="theme-color" content="#f5f5f7"><link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="/dr/icones/icone-180.png"><meta name="mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="DATARUN">'
        '<meta name="apple-mobile-web-app-status-bar-style" content="default">'
        '<link rel="preload" href="/dr/fonts/inter-latin-var.woff2" as="font" type="font/woff2" crossorigin>'
        f'<link rel="stylesheet" href="/dr/style.css?v={v}">')


def nav(active: str) -> None:
    items = ""
    for name, ic, tabs in HUBS:
        on = any(p == active for *_, p in tabs)
        items += f'<a href="{tabs[0][1]}" class="{"on" if on else ""}"{" aria-current=page" if on else ""}>{icon(ic)}<span>{name}</span></a>'
    ui.html(f'<nav class="dr-nav" aria-label="Navigation"><a class="dr-brand" href="/">datarun</a>{items}'
            f'<button type="button" class="dr-find desk" data-search>{icon("loupe")}<span>Rechercher</span><kbd>Ctrl K</kbd></button>'
            f'<a class="desk gear{" on" if active == "Réglages" else ""}" href="/reglages" aria-label="Réglages" title="Réglages">{icon("reglages")}</a></nav>', sanitize=False)


def _top(active: str) -> None:
    """Barre du haut de page : retour, onglets de la rubrique, et sur téléphone recherche et réglages."""
    hub = next((h for h in HUBS if any(p == active for *_, p in h[2])), None)
    tabs = hub[2] if hub and len(hub[2]) > 1 else []
    links = "".join(f'<a href="{u}"{" class=on aria-current=page" if p == active else ""}>{n}</a>' for n, u, p in tabs)
    ui.html('<div class="dr-top"><button type="button" id="dr-back" class="dr-back" hidden><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<path d="M14.500 5.500 8 12l6.500 6.500"/></svg><span></span></button>'
            + (f'<div class="dr-tabs" role="navigation" aria-label="{hub[0]}">{links}</div>' if tabs else "")
            + f'<div class="tools"><button type="button" data-search aria-label="Rechercher">{icon("loupe")}</button>'
            f'<a href="/reglages" aria-label="Réglages">{icon("reglages")}</a></div></div>', sanitize=False).classes("w-full dr-top-box")
    name = next((n for h in HUBS for n, _, p in h[2] if p == active), active)
    parent = hub[2][0] if hub and hub[2][0][2] != active else HUBS[0][2][0]
    v = int((STYLE.parent / "nav.js").stat().st_mtime)
    ui.add_body_html(f"<script>window.DR_PAGE = {json.dumps({'nom': name, 'parent': [parent[1], parent[0]]}, ensure_ascii=False)}</script>"
                     f'<script src="/dr/nav.js?v={v}" defer></script>')


@contextmanager
def page(active: str, title: str | None = None, subtitle: str | None = None):
    apply()
    with ui.column().classes("dr-app gap-0") as col:
        _top(active)
        if title:
            ui.label(title).classes("dr-title")
            if subtitle:
                ui.label(subtitle).classes("dr-muted mt-2 mb-6").style("max-width:62ch")
            else:
                ui.element("div").classes("mb-6")
        yield col
    nav(active)


def sections(names: list[str], state: dict | None = None, gap: str = "") -> dict:
    """Découpe une page chargée en onglets : {nom: contenu à remplir}. « ?onglet=Nom » ouvre directement le bon.
    state : garde l'onglet ouvert quand la page se redessine."""
    asked = (state or {}).get("onglet") or ui.context.client.request.query_params.get("onglet")
    start = asked if asked in names else names[0]
    with ui.tabs(value=start, on_change=(lambda e: state.__setitem__("onglet", e.value)) if state is not None else None) \
            .props("no-caps align=left dense outside-arrows mobile-arrows").classes(f"dr-sub w-full {gap}") as tabs:
        for n in names:
            ui.tab(n)
    with ui.tab_panels(tabs, value=start, animated=False).classes("dr-panels w-full"):
        return {n: ui.tab_panel(n) for n in names}


def panel(extra: str = ""):
    return ui.column().classes(f"dr-panel gap-0 {extra}")


def meter(value: float, target: float) -> str:
    if target <= 0:
        return ""
    if value <= 0:
        return '<div class="dr-meter"></div>'
    ratio = value / target
    return (f'<div class="dr-meter"><i class="{"over" if ratio > 1.15 else ""}" '
            f'style="width:{min(ratio, 1) * 100:.0f}%"></i></div>')


def chip(text: str, color: str | None = None) -> str:
    dot = f'<i style="background:{color}"></i>' if color else ""
    return f'<span class="dr-chip">{dot}{text}</span>'


def btn(text: str, on_click=None, kind: str = "") -> ui.button:
    return ui.button(text, on_click=on_click, color=None).props("unelevated no-caps").classes(f"dr-btn {kind}")


def echart_base() -> dict:
    """Options communes pour les graphiques (couleurs de l'identité)."""
    return {
        "backgroundColor": "transparent",
        "textStyle": {"fontFamily": FONT, "color": BRUME},
        "grid": {"left": 46, "right": 14, "top": 42, "bottom": 30},
        "tooltip": {"trigger": "axis", "backgroundColor": "#ffffff", "borderWidth": 0, "borderRadius": 12,
                    "padding": [10, 14], "extraCssText": "box-shadow:0 4px 20px rgba(0,0,0,.14)", "textStyle": {"color": LICHEN, "fontFamily": FONT}},
        "legend": {"textStyle": {"color": BRUME, "fontSize": 13}, "top": 0, "right": 0, "itemWidth": 10, "itemHeight": 10,
                   "icon": "circle"},
        "xAxis": {"type": "category", "axisLine": {"show": False}, "axisTick": {"show": False},
                  "axisLabel": {"color": BRUME, "fontSize": 12}},
        "yAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "#ececef"}},
                  "axisLabel": {"color": BRUME, "fontSize": 12}},
    }
