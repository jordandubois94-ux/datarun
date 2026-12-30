"""DATARUN — lance l'appli : python app.py (ou double-clic sur lancer.bat)."""
import os
import socket
from datetime import date, datetime
from pathlib import Path

from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from nicegui import app, run, ui

from datarun import anatomie, backup, course_profile, demarrage, hebdo, recherche, serveur, storage
from datarun.config import DB_PATH
from datarun.ui import (access, feuille, page_analyse, page_coach, page_course, page_courses, page_debrief, page_jourj, page_journal, page_materiel, page_montre, page_niveau,
                        page_parcours, page_plan, page_reglages, page_muscu, page_sante)

FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="16" fill="#ff5f57"/>'
           '<path d="M2 24c5-3 7-13 11-13s4 6 7 6 3-4 5-4c3 0 4 6 5 9a16 16 0 0 1-28 2z" fill="#160606"/></svg>')

STATIC = Path(__file__).parent / "datarun" / "ui" / "static"


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def conn_factory():
    return storage.connect(DB_PATH)


app.add_static_files("/dr", STATIC)


@app.get("/dr-api/anatomie.json")
def anatomie_json():
    return JSONResponse(anatomie.catalogue())


@app.get("/dr-api/parcours.json")
def parcours_json():
    return JSONResponse(course_profile.as_js(), headers={"Cache-Control": "no-store"})


# DATARUN_TODAY=AAAA-MM-JJ : simule une date (tests et démo)
today_fn = (lambda: date.fromisoformat(os.environ["DATARUN_TODAY"])) if os.environ.get("DATARUN_TODAY") else date.today


@app.get("/dr-api/recherche")
def api_recherche(q: str = ""):
    conn = conn_factory()
    try:
        return JSONResponse(recherche.as_json(recherche.chercher(conn, q, today_fn())), headers={"Cache-Control": "no-store"})
    finally:
        conn.close()


@app.get("/feuille")
def feuille_route(pour: str = "moi"):
    conn = conn_factory()
    try:
        return HTMLResponse(feuille.page(conn, today_fn(), pour), headers={"Cache-Control": "no-cache"})
    finally:
        conn.close()


@app.get("/manifest.webmanifest")
def manifest():
    icons = [{"src": f"/dr/icones/icone-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": p} for n in (192, 512) for p in ("any", "maskable")]
    return JSONResponse({"name": "DATARUN", "short_name": "DATARUN", "lang": "fr", "start_url": "/", "scope": "/", "display": "standalone", "background_color": "#0b0c0e",
                         "theme_color": "#0b0c0e", "icons": icons, "shortcuts": [{"name": n, "url": u} for n, u in (("Débrief", "/debrief"), ("Plan", "/plan"), ("Montre", "/montre"))]},
                        media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/hors-ligne")
def hors_ligne():
    return HTMLResponse('<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DATARUN</title>'
                        '<body style="font:17px/1.5 -apple-system,system-ui,sans-serif;background:#0b0c0e;color:#ececee;padding:14vh 24px;max-width:520px;margin:auto">'
                        "<h1 style='letter-spacing:-.03em'>Pas de connexion au PC</h1><p>L'appli tourne sur ton PC. Vérifie qu'il est allumé, puis réessaie.</p>"
                        "<p><a style='color:#7cc6ff' href='/'>Réessayer</a></p><p>Disponible sans réseau : <a style='color:#7cc6ff' href='/feuille?pour=moi'>ta feuille de route</a>.</p></body></html>")


for page in (page_course, page_plan, page_debrief, page_niveau, page_montre, page_journal, page_sante, page_analyse, page_parcours, page_courses, page_jourj,
             page_materiel, page_muscu, page_coach, page_reglages):
    page.build(conn_factory, today_fn)
access.install(app)


async def daily_backup():
    await run.io_bound(backup.run, date.today())


def _bilan_job() -> None:
    conn = conn_factory()
    try:
        now = datetime.combine(today_fn(), datetime.now().time())
        if hebdo.a_ecrire(conn, now):
            page_course._sync_job()              # les sorties du jour d'abord
            hebdo.auto(conn, now)
    finally:
        conn.close()


async def hourly():
    await daily_backup()                          # une seule copie par jour, même si l'appli reste ouverte
    await run.io_bound(_bilan_job)                # bilan de la semaine, le dimanche à partir de 17 h


app.on_startup(serveur.noter_demarrage)        # permet à DATARUN.pyw de voir si le code a changé depuis
app.on_startup(daily_backup)
app.timer(3600, hourly)
app.timer(40, hourly, once=True)

if __name__ in {"__main__", "__mp_main__"}:
    port = int(os.environ.get("DATARUN_PORT", 8080))
    wifi = demarrage.wifi_ouvert()                # fermé par défaut : le téléphone passe par « Mes agents » (Tailscale)
    if __name__ == "__main__":
        print(f"\n  DATARUN\n  PC        : http://127.0.0.1:{port}\n" + (f"  Wifi      : http://{local_ip()}:{port}  (code d'accès dans Réglages)\n" if wifi else ""))
    ui.run(host="0.0.0.0" if wifi else "127.0.0.1", port=port, title="DATARUN", favicon=FAVICON,
           storage_secret=access.secret(), reload=False, show=not os.environ.get("DATARUN_NO_BROWSER"),
           show_welcome_message=False, language="fr", reconnect_timeout=120)
