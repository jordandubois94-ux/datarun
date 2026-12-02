"""Parcours du Trail du Grand Ballon (TGB 80) : tracé, profil, lieux.

L'organisateur ne publie la trace GPX que quelques jours avant la course (appli Livio). En attendant, l'appli utilise
un tracé PROVISOIRE : de vrais sentiers (OpenStreetMap, via BRouter) reliés dans l'ordre décrit sur grandballon.com
(Markstein, Schnepfenried, Vue des Alpes, Saint-Amarin, Oderen, Markstein). Le GPX officiel, importé depuis la page
Parcours, est enregistré dans data/parcours.json et remplace ce tracé partout.
"""
from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from array import array
from functools import lru_cache
from pathlib import Path

from datarun.config import DATA_DIR, RACE_KM

STATIC = Path(__file__).parent / "ui" / "static" / "parcours"
USER_ROUTE = DATA_DIR / "parcours.json"
MAX_GPX = 15_000_000

# (nom, longitude, latitude, sur le parcours ?)
PLACES = [
    ("Markstein", 7.02884, 47.92713, True), ("Schnepfenried", 7.0484, 47.9867, True),
    ("Lac du Ballon", 7.0954, 47.9128, True), ("Grand Ballon, 1 424 m", 7.0978, 47.9014, False),
    ("Vue des Alpes", 7.1230, 47.8905, True), ("Saint-Amarin", 7.0317, 47.8730, True),
    ("Geishouse", 7.0603, 47.8834, True), ("Oderen", 6.9756, 47.9097, True), ("Petit Ballon", 7.1260, 47.9806, False),
    ("Lac de Kruth", 6.9566, 47.9550, False), ("Moosch", 7.0486, 47.8598, True),
]


def _dist_km(a, b) -> float:
    la = math.radians((a[1] + b[1]) / 2)
    return math.hypot((b[0] - a[0]) * 111.320 * math.cos(la), (b[1] - a[1]) * 110.574)


@lru_cache(maxsize=1)
def terrain_meta() -> dict:
    return json.loads((STATIC / "terrain.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _heights() -> array:
    a = array("H")
    a.frombytes((STATIC / "height.bin").read_bytes())
    return a


def ground(lon: float, lat: float) -> float:
    """Altitude du relief (m) à un point, par interpolation."""
    m, h = terrain_meta(), _heights()
    x = min(max((lon - m["lon0"]) / (m["lon1"] - m["lon0"]), 0), 1) * (m["w"] - 1)
    y = min(max((m["lat1"] - lat) / (m["lat1"] - m["lat0"]), 0), 1) * (m["h"] - 1)
    x0, y0 = min(int(x), m["w"] - 2), min(int(y), m["h"] - 2)
    fx, fy = x - x0, y - y0
    at = lambda i, j: h[j * m["w"] + i] / 10  # noqa: E731
    return ((at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy)
            + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy)


@lru_cache(maxsize=1)
def route() -> dict:
    """{provisoire, pts: [(lon, lat, alt, km)], km_mesures} — km ramenés à la distance officielle."""
    src = USER_ROUTE if USER_ROUTE.exists() else STATIC / "route.json"
    d = json.loads(src.read_text(encoding="utf-8"))
    pts, km = [], 0.0
    for i, p in enumerate(d["pts"]):
        if i:
            km += _dist_km(d["pts"][i - 1], p)
        pts.append((p[0], p[1], p[2], km))
    k = RACE_KM / km
    return {"provisoire": bool(d.get("provisoire")), "km_mesures": km,
            "pts": [(a, b, c, x * k) for a, b, c, x in pts]}


def is_provisional() -> bool:
    return route()["provisoire"]


@lru_cache(maxsize=1)
def profile() -> tuple[tuple[float, float], ...]:
    """Profil lissé, un point tous les 250 m : ((km, altitude), …)."""
    pts = route()["pts"]
    step, out, j = 0.25, [], 0
    n = int(round(RACE_KM / step))
    raw = []
    for i in range(n + 1):
        k = i * step
        while j < len(pts) - 2 and pts[j + 1][3] < k:
            j += 1
        a, b = pts[j], pts[j + 1]
        f = min(max((k - a[3]) / (b[3] - a[3]), 0), 1) if b[3] > a[3] else 0
        raw.append(a[2] + (b[2] - a[2]) * f)
    for i in range(n + 1):
        w = raw[max(i - 1, 0):i + 2]
        out.append((i * step, sum(w) / len(w)))
    return tuple(out)


def total_dplus(seuil: float = 5) -> float:
    ref, up = None, 0.0
    for *_, alt, _km in route()["pts"]:
        if ref is None:
            ref = alt
        elif alt - ref > seuil:
            up += alt - ref
            ref = alt
        elif ref - alt > seuil:
            ref = alt
    return up


def altitude_at(km: float) -> float:
    p = profile()
    x = min(max(km, 0), RACE_KM) / 0.25
    i = min(int(x), len(p) - 2)
    return p[i][1] + (p[i + 1][1] - p[i][1]) * (x - i)


def places() -> list[dict]:
    """Lieux affichés sur la carte, avec leur km s'ils sont à moins de 700 m du tracé."""
    out, pts = [], route()["pts"]
    for name, lon, lat, _ in PLACES:
        d, km = min((_dist_km((lon, lat), p), p[3]) for p in pts)
        out.append({"nom": name, "lon": lon, "lat": lat, "km": round(km, 1) if d < 0.7 else None})
    return out


def _reset() -> None:
    route.cache_clear()
    profile.cache_clear()


def import_gpx(data: bytes) -> dict:
    """Remplace le tracé provisoire par un GPX. Lève ValueError avec un message clair si le fichier ne va pas."""
    if len(data) > MAX_GPX:
        raise ValueError("Fichier trop gros (15 Mo maximum).")
    # pas de DTD, donc pas d'entités : ni XXE ni « billion laughs ». Un octet nul = UTF-16/32, qui masquerait la DTD.
    if b"\x00" in data or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Fichier refusé : ce n'est pas un GPX classique.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ValueError("Fichier illisible : choisis un fichier .gpx.") from None
    tag = lambda e: e.tag.rsplit("}", 1)[-1]  # noqa: E731
    nodes = [e for e in root.iter() if tag(e) == "trkpt"] or [e for e in root.iter() if tag(e) == "rtept"]
    pts = []
    for e in nodes:
        try:
            lon, lat = float(e.get("lon")), float(e.get("lat"))
        except (TypeError, ValueError):
            continue
        ele = next((c.text for c in e if tag(c) == "ele"), None)
        pts.append([lon, lat, ele])
    if len(pts) < 50:
        raise ValueError("Ce GPX ne contient pas de tracé (moins de 50 points).")
    m = terrain_meta()
    inside = sum(m["lon0"] <= p[0] <= m["lon1"] and m["lat0"] <= p[1] <= m["lat1"] for p in pts)
    if inside < 0.98 * len(pts):
        raise ValueError("Ce tracé sort de la zone du Grand Ballon : vérifie que c'est le bon fichier.")
    km = sum(_dist_km(a, b) for a, b in zip(pts, pts[1:]))
    if not 60 <= km <= 100:
        raise ValueError(f"Ce tracé fait {km:.0f} km : ce n'est pas le 80 km.")
    for p in pts:
        try:
            p[2] = round(float(p[2]), 1)
        except (TypeError, ValueError):
            p[2] = round(ground(p[0], p[1]), 1)
    if len(pts) > 6000:
        k = len(pts) / 6000
        pts = [pts[int(i * k)] for i in range(6000)] + [pts[-1]]
    USER_ROUTE.parent.mkdir(parents=True, exist_ok=True)
    USER_ROUTE.write_text(json.dumps({"provisoire": False, "pts": pts}, separators=(",", ":")), encoding="utf-8")
    _reset()
    return {"km": km, "dplus": total_dplus()}


def remove_import() -> None:
    USER_ROUTE.unlink(missing_ok=True)
    _reset()


def as_js() -> dict:
    r = route()
    return {"provisoire": r["provisoire"], "km": RACE_KM, "dplus": round(total_dplus()),
            "pts": [[round(a, 6), round(b, 6), round(c, 1), round(k, 3)] for a, b, c, k in r["pts"]],
            "lieux": places(), "terrain": terrain_meta()}
