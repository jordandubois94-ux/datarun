"""Page « Montre » : choisir les séances à emporter, les retirer, en créer une libre."""
from __future__ import annotations

from datetime import timedelta

from nicegui import ui

from datarun import montre, storage
from datarun.montre import Seance
from datarun.ui import montre_view as mv, theme
from datarun.ui.page_course import date_fr


def build(conn_factory, today_fn) -> None:
    @ui.page("/montre")
    def montre_page():
        conn = conn_factory()

        @ui.refreshable
        def content():
            today = today_fn()
            sent = montre.liste(conn)
            with ui.element("div").classes("dr-grid two"):
                with theme.panel():
                    ui.label("Tes prochaines séances de course").classes("dr-h2")
                    ui.label("Choisis celle que tu emportes. Tu peux la régler avant l'envoi.").classes("dr-muted dr-small mb-2")
                    days = [p for p in storage.get_planned(conn, today, today + timedelta(days=20)) if montre.possible(p, today)][:12]
                    if not days:
                        ui.label("Aucune séance de course prévue dans les 3 semaines.").classes("mt-2")
                    for p in days:
                        with ui.element("div").classes("dr-row").style("flex-wrap:wrap"):
                            with ui.column().classes("gap-0 grow").style("min-width:180px"):
                                ui.label(p.title).style("font-weight:600")
                                ui.label(f"{date_fr(p.day).capitalize()}, {p.duration_min} min").classes("dr-muted dr-small")
                            mv.controls(conn, p, today_fn, content.refresh, big=False)
                with ui.column().classes("gap-4 w-full"):
                    with theme.panel():
                        ui.label("Sur ta montre en ce moment").classes("dr-h2")
                        if not sent:
                            ui.label("Rien d'envoyé par le site.").classes("dr-muted dr-small mt-1")
                        for e in sent:
                            with ui.element("div").classes("dr-row"):
                                with ui.column().classes("gap-0 grow"):
                                    ui.label(e.nom).style("font-weight:600")
                                    ui.label(date_fr(e.jour).capitalize() + (", passée" if e.jour < today else "")
                                             + (", modifiée depuis dans ton plan" if montre.changee(conn, e) else "")).classes("dr-muted dr-small")
                                theme.btn("Retirer", lambda _=None, e=e: mv.remove(e, content.refresh), "ghost")
                        ui.label("Les séances créées dans Garmin Connect ne sont pas listées et ne sont jamais touchées.").classes("dr-muted dr-small mt-3")
                    with theme.panel():
                        ui.label("Une séance qui n'est pas dans ton plan").classes("dr-h2")
                        ui.label("Par exemple la séance du club, quand ton entraîneur te l'a donnée.").classes("dr-muted dr-small mt-1")
                        theme.btn("Créer une séance", lambda: mv.editor(conn, Seance("Ma séance", 20, 10, True), today, None, today_fn, content.refresh)).classes("mt-3")
                    with ui.expansion("Comment la retrouver sur la montre").classes("w-full dr-label"):
                        for t in ("Après l'envoi, ouvre Garmin Connect sur ton téléphone, montre à côté : elle se synchronise.",
                                  "Sur la montre : bouton START, choisis Course à pied, puis le menu Entraînement. La séance est dans le calendrier, au jour prévu.",
                                  "Appuie sur START pour la lancer. Chaque étape passe toute seule, sauf « jusqu'au bouton tour » : appuie sur le bouton BACK/LAP.",
                                  "Après « Retirer », synchronise encore une fois pour qu'elle disparaisse.",
                                  "Ta Forerunner 55 ne prend que les séances de course : pas la muscu, pas les tracés GPS."):
                            ui.label(t).classes("dr-small mt-1")

        with theme.page("Montre", "Sur ma montre", "Envoie une séance d'un bouton, retire-la d'un autre."):
            content()
