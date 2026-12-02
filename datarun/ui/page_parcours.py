"""Page « Parcours » : la course en 3D sur le relief réel, profil lié, import du GPX officiel."""
from __future__ import annotations

import json

from nicegui import events, ui

from datarun import course_profile as cp, race_plan
from datarun.config import RACE_DPLUS, RACE_KM, RACE_LIMIT_H
from datarun.ui import theme

_PAD = [("in", "Se rapprocher", "M12 5v14M5 12h14"), ("out", "S'éloigner", "M5 12h14"),
        ("left", "Tourner à gauche", "M8 8H4V4M4.5 8a8.5 8.5 0 1 1-.8 6"),
        ("right", "Tourner à droite", "M16 8h4V4M19.5 8a8.5 8.5 0 1 0 .8 6"),
        ("tilt", "Vue du dessus ou de côté", "M3 17l9-5 9 5-9 4zM12 3v6M9.5 6.5 12 9l2.5-2.5"),
        ("home", "Vue d'ensemble", "M4 11c3-3 5-5 8-7 3 2 5 4 8 7M6.5 10v7c0 2 1 3 3 3h5c2 0 3-1 3-3v-7")]


def _m(v: float) -> str:
    return f"{v:,.0f}".replace(",", " ")


def build(conn_factory, today_fn) -> None:
    @ui.page("/parcours")
    async def parcours_page():
        conn = conn_factory()
        plan, timing, cfg = race_plan.plan_time(conn, today_fn())
        hh, mm = (int(x) for x in cfg["start"].split(":"))
        known = {pl["nom"] for pl in cp.places()}
        points = [{"km": t.fin, "nom": t.nom} for t in plan.troncons[:-1] if t.nom not in known]
        prov = cp.is_provisional()

        with theme.page("Parcours", "Les 80 km, vus d'en haut",
                        f"Départ et arrivée au Markstein, devant l'Hôtel Wolf. {RACE_KM} km, {_m(RACE_DPLUS)} m de montée "
                        f"annoncés, {RACE_LIMIT_H} h maximum."):
            pad = "".join(f'<button type="button" data-a="{a}" title="{t}" aria-label="{t}"><svg viewBox="0 0 24 24">'
                          f'<path d="{d}"/></svg></button>' for a, t, d in _PAD)
            ui.html(f'''<div id="dr-parcours" class="drp3">
 <div class="drp3-view"><div class="drp3-load">Le relief des Vosges se charge…</div><div class="drp3-labels"></div>
  <div class="drp3-pad">{pad}</div>
  <div class="drp3-bar"><button type="button" class="main" data-a="play">Survoler la course</button>
   <button type="button" data-a="speed">Vitesse ×1</button></div>
  <div class="drp3-src">Photo aérienne © IGN, relief Mapzen, sentiers © OpenStreetMap</div></div>
 <div class="drp3-info"><div><b data-f="km">0</b>km</div><div><b data-f="alt">0</b>m d'altitude</div>
  <div><b data-f="pente">0</b>% de pente</div><div><b data-f="dplus">0</b>m de montée restants</div>
  <div><b data-f="heure">–</b>heure du plan de course</div></div>
 <div class="drp3-profile"><canvas tabindex="0" role="slider" aria-label="Profil : glisse pour te déplacer"></canvas></div>
</div>''', sanitize=False).classes("w-full")
            ui.label("Glisse pour te déplacer, clic droit pour tourner, molette pour zoomer. Sur téléphone : un doigt pour te "
                     "déplacer, deux pour tourner et zoomer. Glisse sur le profil pour suivre le tracé.") \
                .classes("dr-muted dr-small mt-3")

            with ui.element("div").classes("dr-grid halves mt-6"):
                with theme.panel("now" if prov else ""):
                    if prov:
                        ui.label("Ce tracé est provisoire").classes("dr-h")
                        ui.label("L'organisateur publie la trace GPX et les ravitos quelques jours avant la course, sur l'appli "
                                 "Livio. En attendant, l'appli relie par de vrais sentiers les lieux annoncés, dans l'ordre : "
                                 "Schnepfenried, Vue des Alpes, Saint-Amarin, Oderen. "
                                 f"Résultat : {cp.route()['km_mesures']:.0f} km et "
                                 f"{_m(round(cp.total_dplus() / 50) * 50)} m de montée, contre 79,9 km et 3 503 m annoncés. "
                                 "Le vrai chemin sera différent par endroits : ne t'en sers pas pour te guider.") \
                            .classes("dr-small mt-2")
                    else:
                        ui.label("Ton GPX est en place").classes("dr-h")
                        ui.label(f"{cp.route()['km_mesures']:.1f} km, {_m(cp.total_dplus())} m de montée. La carte, le profil "
                                 "et tes temps de passage l'utilisent.").classes("dr-small mt-2")

                        def back():
                            cp.remove_import()
                            ui.navigate.reload()

                        theme.btn("Revenir au tracé provisoire", back, "ghost").classes("mt-4")
                with theme.panel():
                    ui.label("Importer le GPX officiel").classes("dr-h")
                    ui.label("Dès que tu l'as, dépose-le ici : tout se recale automatiquement.") \
                        .classes("dr-small dr-muted mt-2 mb-3")

                    async def on_upload(e: events.UploadEventArguments):
                        try:
                            info = cp.import_gpx(await e.file.read())
                        except ValueError as err:
                            ui.notify(str(err), type="negative", timeout=8000)
                            up.reset()
                            return
                        ui.notify(f"Tracé importé : {info['km']:.1f} km, {_m(info['dplus'])} m de montée", type="positive")
                        ui.timer(1.2, ui.navigate.reload, once=True)

                    up = ui.upload(label="Choisir un fichier .gpx", on_upload=on_upload, auto_upload=True, max_files=1,
                                   max_file_size=cp.MAX_GPX,
                                   on_rejected=lambda: ui.notify("Choisis un fichier .gpx de moins de 15 Mo",
                                                                 type="negative")).props('accept=".gpx" flat')

        await ui.context.client.connected()
        opts = {"minutes": race_plan.minutes_by_km(timing), "start": hh * 60 + mm, "points": points}
        v = int((theme.STYLE.parent / "parcours.js").stat().st_mtime)
        ui.run_javascript(
            f"import('/dr/parcours.js?v={v}').then(m => m.mount('dr-parcours', {json.dumps(opts)}))"
            ".catch(e => { console.error(e); const l = document.querySelector('.drp3-load');"
            " if (l) l.textContent = 'La carte 3D ne peut pas démarrer sur cet appareil.'; })")
