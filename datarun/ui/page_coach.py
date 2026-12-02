"""Page « Coach » : bilans publiés par le coach et journal des modifications du plan."""
from __future__ import annotations

from datetime import datetime, timedelta

from nicegui import ui

from datarun import hebdo, storage
from datarun.ui import theme

AUTHOR = {"moteur": "Règles automatiques", "coach": "Coach", "utilisateur": "Toi"}


def build(conn_factory, today_fn) -> None:
    @ui.page("/coach")
    def coach_page():
        conn = conn_factory()
        with theme.page("Coach", "Coach", "Les bilans de ton coach et tout ce qui a bougé dans ton plan, avec la raison."):
            with ui.element("div").classes("dr-grid two"):
                with ui.column().classes("gap-3 w-full"):
                    with theme.panel():
                        ui.label("Bilan de la semaine").classes("dr-h2")
                        ui.label("Il s'écrit tout seul le dimanche à partir de 17 h, et il est mis à jour jusqu'à la fin de la journée.").classes("dr-muted dr-small mt-1")
                        today = today_fn()
                        lundi = today - timedelta(days=today.weekday())
                        with ui.expansion("Voir où j'en suis cette semaine").classes("w-full dr-label mt-1"):
                            ui.markdown(hebdo.rediger(conn, lundi, today)).classes("dr-note")
                    notes = storage.get_notes(conn, 30)
                    if not notes:
                        with theme.panel():
                            ui.label("Pas encore de bilan").classes("dr-h2")
                            ui.label("Le premier arrive dimanche soir. Pour un bilan plus poussé, demande-le au "
                                     "coach dans Claude Code : il est publié ici.") \
                                .classes("dr-muted dr-small mt-1")
                    for i, (when, title, text) in enumerate(notes):
                        with theme.panel():
                            ui.label(f"{when:%d/%m/%Y}").classes("dr-label")
                            with ui.expansion(title, value=i == 0).classes("w-full dr-old"):
                                ui.markdown(text).classes("dr-note")
                with theme.panel():
                    ui.label("Modifications du plan, 30 derniers jours").classes("dr-h2")
                    since = datetime.combine(today_fn() - timedelta(days=30), datetime.min.time())
                    changes = list(reversed(storage.get_changes(conn, since)))
                    if not changes:
                        ui.label("Aucune modification.").classes("dr-muted dr-small mt-1")
                    groups: list[list] = []              # un même geste touche souvent plusieurs séances : une seule ligne
                    for c in changes:
                        g = groups[-1][0] if groups else None
                        if g and (g.reason, g.author, g.created_at.date()) == (c.reason, c.author, c.created_at.date()):
                            groups[-1][1] += 1
                        else:
                            groups.append([c, 1])
                    for c, n in groups[:40]:
                        with ui.element("div").classes("dr-row dr-small").style("align-items:flex-start"):
                            ui.label(f"{c.created_at:%d/%m}").classes("dr-tab dr-muted").style("min-width:40px")
                            with ui.column().classes("gap-0 grow"):
                                ui.label(c.reason + (f" ({n} séances)" if n > 1 else ""))
                                who = AUTHOR.get(c.author, c.author) + (", forcé" if c.forced else "")
                                ui.label(who).classes("dr-faint")
