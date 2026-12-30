"""Page « Réglages » : synchro Garmin, accès téléphone, export."""
from __future__ import annotations

from datetime import datetime

import segno
from nicegui import run, ui

from datarun import backup, demarrage, storage
from datarun.config import PEAK_DPLUS, PEAK_HOURS, PLAN_START, RACE_DATE
from datarun.ui import access, theme
from datarun.ui.page_course import _sync_job


def build(conn_factory, today_fn) -> None:
    @ui.page("/reglages")
    def reglages_page():
        conn = conn_factory()

        async def sync():
            ui.notify("Synchro en cours…")
            ok, msg, msgs = await run.io_bound(_sync_job)
            ui.notify(msg, type="positive" if ok else "negative", multi_line=True)
            for m in msgs:
                ui.notify(m)

        async def save_now():
            err = await run.io_bound(backup.run, today_fn(), True)
            ui.notify(err or "Données sauvegardées", type="negative" if err else "positive", multi_line=True)
            backups.refresh()

        def ask_restore(name: str, label: str):
            with ui.dialog() as dlg, ui.card().classes("p-6 gap-2").style("max-width:460px;width:100%"):
                ui.label("Revenir à cette sauvegarde ?").classes("dr-h")
                ui.label(f"Tes données reviennent à l'état du {label}. Je garde d'abord une copie de l'état actuel, donc tu pourras "
                         "revenir en arrière.").classes("dr-muted")

                def go():
                    try:
                        backup.restore(name, datetime.now())
                    except (ValueError, OSError) as e:
                        ui.notify(str(e), type="negative")
                        return
                    dlg.close()
                    ui.notify("Données remises", type="positive")
                    backups.refresh()

                with ui.row().classes("gap-2 mt-2"):
                    theme.btn("Revenir à cette date", go, "danger")
                    theme.btn("Annuler", dlg.close, "ghost")
            dlg.open()

        @ui.refreshable
        def backups():
            items = backup.saved()
            if backup.last_error:
                ui.label(backup.last_error).classes("dr-alert bad mt-2")
            ui.label(f"Dernière : {items[0].day:%d/%m/%Y}. {len(items)} gardée{'s' if len(items) > 1 else ''}." if items
                     else "Pas encore de sauvegarde.").classes("dr-small mt-2").style("font-weight:600")
            theme.btn("Sauvegarder maintenant", save_now).classes("mt-3")
            folder = ui.input("Copier aussi dans un autre dossier (facultatif)", value=storage.get_setting(conn, backup.COPY_DIR) or "",
                              placeholder="D:\\Sauvegardes").props("outlined dense").classes("w-full mt-4")

            async def set_folder():
                err = backup.set_copy_dir(conn, folder.value or "")
                if err:
                    ui.notify(err, type="negative", multi_line=True)
                    return
                await save_now()

            theme.btn("Utiliser ce dossier", set_folder, "ghost").classes("mt-2")
            ui.label("Si le PC tombe en panne, seule une copie ailleurs te sauve : une clé USB, par exemple. Si tu choisis un dossier OneDrive, "
                     "tes données partent aussi en ligne.").classes("dr-muted dr-small mt-2")
            if items:
                with ui.expansion("Revenir à une sauvegarde").classes("w-full dr-label mt-2"):
                    for s in items:
                        with ui.element("div").classes("dr-row dr-small"):
                            lab = f"{s.day:%d/%m/%Y}"
                            ui.label(lab + (" (avant un retour en arrière)" if s.safety else "")).classes("grow")
                            ui.label(f"{s.size / 1024:.0f} Ko").classes("dr-muted")
                            ui.button("Revenir", on_click=lambda _=None, s=s, lab=lab: ask_restore(s.name, lab)).props("flat dense no-caps")

        def phone():
            port = ui.context.client.request.url.port or 8080
            ouvert = storage.get_setting(conn, demarrage.WIFI) == "1"
            wifi, prive = demarrage.wifi_ip(), demarrage.prive_ip()

            def regler_wifi(e):
                storage.set_setting(conn, demarrage.WIFI, "1" if e.value else "0")
                ui.notify("C'est noté. Ferme et rouvre DATARUN pour l'appliquer.", type="positive")

            def qr(ip: str):
                url = f"http://{ip}:{port}"
                svg = segno.make(f"{url}/acces?code={access.access_code()}", error="m").svg_inline(scale=4, border=2, dark="#0a0a09", light="#f3f1ea")
                with ui.row().classes("items-center gap-5 mt-3"):
                    ui.html(svg, sanitize=False).style("line-height:0;border-radius:12px;overflow:hidden")
                    with ui.column().classes("gap-1").style("min-width:180px;flex:1"):
                        ui.label("Scanne avec l'appareil photo du téléphone.").classes("dr-small")
                        ui.label(url.removeprefix("http://")).style("font-weight:600;overflow-wrap:anywhere")
                        ui.label(f"Code : {access.access_code()}").classes("dr-muted dr-small")

            ui.label("À la maison, sur le même wifi").classes("dr-label mt-3")
            ui.switch("Ouvrir aussi aux appareils du wifi", value=ouvert, on_change=regler_wifi).classes("mt-1")
            if ouvert:
                qr(wifi) if wifi else ui.label("Le PC n'est connecté à aucun réseau.").classes("dr-small")
                ui.label("Si la page ne s'ouvre pas, ton wifi empêche sans doute les appareils de se parler (fréquent en résidence). Utilise alors la solution ci-dessous.") \
                    .classes("dr-muted dr-small mt-2")
            else:
                ui.label("Fermé : personne d'autre sur ton wifi ne voit cette appli. Ton téléphone passe par la solution ci-dessous.").classes("dr-muted dr-small mt-1")
            ui.label("Partout, en 4G aussi").classes("dr-label mt-5")
            if prive:
                ui.label("Réseau privé Tailscale actif sur le PC. Il faut que « Mes agents » soit ouvert, ou en veille.").classes("dr-small mt-1")
                qr(prive)
            else:
                ui.label("Tailscale relie ton PC et ton téléphone par un réseau privé et chiffré. Personne d'autre n'y a accès, rien n'est publié sur Internet. "
                         "L'offre personnelle est gratuite.").classes("dr-small mt-1")
                for i, (t, u) in enumerate((("Installe Tailscale sur le PC et connecte-toi.", "https://tailscale.com/download/windows"),
                                            ("Installe l'appli Tailscale sur ton téléphone, avec le même compte.", "https://tailscale.com/download"),
                                            ("Recharge cette page : un deuxième code à scanner apparaît ici.", None)), 1):
                    with ui.row().classes("gap-2 items-baseline mt-1"):
                        ui.label(f"{i}. {t}").classes("dr-small")
                        if u:
                            ui.link("Télécharger", u, new_tab=True).classes("dr-ocre dr-small")
            with ui.expansion("L'ajouter comme une appli").classes("w-full dr-label mt-3"):
                ui.label("iPhone : dans Safari, touche Partager, puis « Sur l'écran d'accueil ».").classes("dr-small")
                ui.label("Android : dans Chrome, touche les trois points, puis « Ajouter à l'écran d'accueil ».").classes("dr-small mt-1")

        with theme.page("Réglages", "Réglages"):
            with ui.element("div").classes("dr-grid halves"):
                with theme.panel():
                    ui.label("Garmin").classes("dr-h2")
                    last = storage.get_setting(conn, "last_sync")
                    ui.label(f"Dernière synchro : {last.replace('T', ' à ')}" if last else "Jamais synchronisé") \
                        .classes("dr-muted dr-small mt-1")
                    ui.label("Si la synchro échoue (connexion expirée), lance une fois dans le dossier DATARUN : "
                             ".venv\\Scripts\\python.exe garmin_connexion.py").classes("dr-small mt-2")
                    theme.btn("Synchroniser maintenant", sync).classes("mt-3")
                with theme.panel():
                    ui.label("Sauvegarde automatique").classes("dr-h2")
                    ui.label("Chaque jour où l'appli tourne, une copie de toutes tes données est rangée dans data/sauvegardes. Je garde les "
                             "14 dernières et une par mois.").classes("dr-muted dr-small mt-1")
                    backups()
                with theme.panel():
                    ui.label("Sur ton téléphone").classes("dr-h2")
                    phone()
                with theme.panel():
                    ui.label("Démarrer avec le PC").classes("dr-h2")
                    ui.label("Le site s'allume tout seul quand tu ouvres ta session Windows, sans fenêtre noire à garder ouverte.").classes("dr-muted dr-small mt-1")

                    def auto(e):
                        try:
                            demarrage.regler(e.value)
                            ui.notify("C'est réglé, au prochain démarrage du PC" if e.value else "Désactivé", type="positive")
                        except OSError as err:
                            ui.notify(f"Windows refuse : {err}", type="negative")

                    ui.switch("Activé", value=demarrage.actif(), on_change=auto).classes("mt-2")
                    ui.label("Si le PC est en veille ou éteint, le téléphone ne peut pas ouvrir le site.").classes("dr-muted dr-small mt-1")
                with theme.panel():
                    ui.label("Ton plan").classes("dr-h2")
                    h = float(storage.get_setting(conn, "start_hours", "4.5"))
                    d = float(storage.get_setting(conn, "start_dplus", "400"))
                    for k, v in (("Début", f"{PLAN_START:%d/%m/%Y}"), ("Course", f"{RACE_DATE:%d/%m/%Y}"),
                                 ("Volume de départ", f"{h:.1f} h, {d:.0f} m D+ par semaine"),
                                 ("Pic visé", f"{PEAK_HOURS:.1f} h, {PEAK_DPLUS} m D+ par semaine")):
                        with ui.element("div").classes("dr-row dr-small"):
                            ui.label(k).classes("dr-muted grow")
                            ui.label(v).style("font-weight:600")
                    ui.label("Pour changer le plan (vacances, maladie, blessure), demande au coach : "
                             "il passe par le moteur, qui vérifie les règles de sécurité.") \
                        .classes("dr-faint dr-small mt-2")
                with theme.panel():
                    ui.label("Exporter").classes("dr-h2")
                    ui.label("Le plan au format agenda, à importer dans Google Agenda ou Calendrier.") \
                        .classes("dr-muted dr-small mt-1")
                    theme.btn("Télécharger le plan (.ics)", lambda: ui.navigate.to("/plan.ics", new_tab=True),
                              "ghost").classes("mt-3")
