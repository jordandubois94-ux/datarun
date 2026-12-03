"""Code d'accès pour les appareils du réseau local (le PC lui-même n'en a pas besoin)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from datarun.config import DATA_DIR

LOCAL = {"127.0.0.1", "::1", "localhost"}
COOKIE = "datarun_acces"
PUBLIC = ("/acces", "/manifest.webmanifest", "/dr/icones/", "/hors-ligne")       # rien de personnel
MAX_ESSAIS, FENETRE = 6, 600        # par appareil, sur 10 minutes ; 5 fois plus pour l'ensemble du réseau
_essais: dict[str, list[float]] = {}


def trop_d_essais(ip: str, now: float) -> bool:
    for k in list(_essais):
        _essais[k] = [t for t in _essais[k] if now - t < FENETRE]
        if not _essais[k]:
            del _essais[k]
    return len(_essais.get(ip, [])) >= MAX_ESSAIS or sum(map(len, _essais.values())) >= MAX_ESSAIS * 5


def _read_or_create(path: Path, make) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(make(), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def access_code() -> str:
    return _read_or_create(DATA_DIR / "acces.txt", lambda: f"{secrets.randbelow(10**6):06d}")


def secret() -> str:
    return _read_or_create(DATA_DIR / "secret.txt", lambda: secrets.token_hex(32))


def _token(code: str, key: str) -> str:
    return hmac.new(key.encode(), code.encode(), hashlib.sha256).hexdigest()


FORM = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>DATARUN · accès</title>
<style>body{color-scheme:dark;background:#0b0c0e;color:#ececee;font-family:-apple-system,system-ui,sans-serif;display:grid;
place-items:center;min-height:100vh;margin:0}form{background:#131417;box-shadow:inset 0 0 0 1px rgba(255,255,255,.09);border-radius:16px;padding:30px;width:260px}
h1{font-size:28px;letter-spacing:-.04em;margin:0 0 14px}label{font-size:15px}
input{box-sizing:border-box;font-size:28px;width:100%;background:#1b1c20;color:#fff;border:1px solid #3a3b41;border-radius:9px;padding:8px 14px;margin-top:8px;letter-spacing:.25em}
button{margin-top:12px;width:100%;border:0;border-radius:9px;background:#ececee;color:#0b0c0e;padding:14px;font-size:16px;font-weight:600}
p{color:#ffb3b0}</style></head><body>
<form method="get" action="/acces"><h1>datarun</h1><label>Code d'accès (affiché sur le PC)</label>
<input name="code" inputmode="numeric" autocomplete="off" autofocus>{err}<button>Entrer</button></form></body></html>"""


def install(app) -> None:
    code, key = access_code(), secret()
    good = _token(code, key)

    @app.get("/acces")
    def acces(request: Request, code: str | None = None):
        if code is None:
            return HTMLResponse(FORM.replace("{err}", ""))
        ip, now = request.client.host if request.client else "", time.monotonic()
        if trop_d_essais(ip, now):
            return HTMLResponse(FORM.replace("{err}", "<p>Trop d'essais. Attends 10 minutes.</p>"), status_code=429)
        if hmac.compare_digest(_token(code.strip(), key), good):
            _essais.pop(ip, None)
            resp = RedirectResponse("/", status_code=303)
            resp.set_cookie(COOKIE, good, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
            return resp
        _essais.setdefault(ip, []).append(now)
        return HTMLResponse(FORM.replace("{err}", "<p>Code incorrect.</p>"), status_code=401)

    async def dispatch(request: Request, call_next):
        host = request.client.host if request.client else ""
        if host in LOCAL or request.url.path.startswith(PUBLIC):
            return await call_next(request)
        if hmac.compare_digest(request.cookies.get(COOKIE, ""), good):
            return await call_next(request)
        if request.url.path.startswith("/_nicegui_ws") or request.headers.get("upgrade"):
            return HTMLResponse("", status_code=403)
        return RedirectResponse("/acces", status_code=303)

    app.add_middleware(BaseHTTPMiddleware, dispatch=dispatch)
