"""Fabrique le relief 3D du parcours (à relancer seulement si la zone change).

    python tools/build_terrain.py route.json
Dépendances : numpy, pillow (pas nécessaires pour faire tourner l'appli).
Sources : altitudes Terrain Tiles (Mapzen/AWS, données ouvertes), photo aérienne IGN BD ORTHO (Licence Ouverte).
Produit dans datarun/ui/static/parcours/ : height.bin (uint16, décimètres), ortho.jpg, terrain.json, route.json
"""
import concurrent.futures as cf
import io
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

LON0, LON1, LAT0, LAT1 = 6.925, 7.175, 47.835, 48.012
OUT = Path(__file__).parent.parent / "datarun" / "ui" / "static" / "parcours"
GRID_W = 720
TEX = 4096


def get(url):
    for k in range(6):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "offline-map-builder/1.0"}),
                                          timeout=60).read()
        except Exception as e:
            err = e
            time.sleep(1 + k)
    raise RuntimeError(f"{url} : {err}")


def mx(lon, z):
    return (lon + 180) / 360 * 2 ** z * 256


def my(lat, z):
    return (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 2 ** z * 256


def mosaic(z, url):
    x0, x1, y0, y1 = mx(LON0, z), mx(LON1, z), my(LAT1, z), my(LAT0, z)
    tx = range(int(x0 // 256), int(x1 // 256) + 1)
    ty = range(int(y0 // 256), int(y1 // 256) + 1)
    img = Image.new("RGB", (len(tx) * 256, len(ty) * 256))

    def one(t):
        return t, Image.open(io.BytesIO(get(url(z, *t)))).convert("RGB")

    with cf.ThreadPoolExecutor(8) as ex:
        for (x, y), im in ex.map(one, [(x, y) for x in tx for y in ty]):
            img.paste(im, ((x - tx[0]) * 256, (y - ty[0]) * 256))
    print("tuiles", z, len(tx) * len(ty))
    return img, (x0 - tx[0] * 256, y0 - ty[0] * 256, x1 - tx[0] * 256, y1 - ty[0] * 256)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    km_w = (LON1 - LON0) * 111.320 * math.cos(math.radians((LAT0 + LAT1) / 2))
    km_h = (LAT1 - LAT0) * 110.574 * 1.0055
    gh = round(GRID_W * km_h / km_w)

    img, box = mosaic(13, lambda z, x, y: f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png")
    a = np.asarray(img).astype(np.float32)
    h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    him = Image.fromarray(h, mode="F").resize((GRID_W, gh), Image.BICUBIC, box=box)
    h = np.asarray(him)
    (OUT / "height.bin").write_bytes(np.clip(h * 10, 0, 65535).astype("<u2").tobytes())
    print("relief", h.shape, h.min(), h.max())

    img, box = mosaic(15, lambda z, x, y: (
        "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS"
        f"&STYLE=normal&FORMAT=image/jpeg&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"))
    img.resize((TEX, TEX), Image.LANCZOS, box=box).save(OUT / "ortho.jpg", quality=80, optimize=True)

    (OUT / "terrain.json").write_text(json.dumps({
        "lon0": LON0, "lon1": LON1, "lat0": LAT0, "lat1": LAT1, "w": GRID_W, "h": gh,
        "km_w": round(km_w, 3), "km_h": round(km_h, 3), "min": float(h.min()), "max": float(h.max())}))

    if len(sys.argv) > 1:
        src = json.load(open(sys.argv[1]))
        pts = src["C2"]["pts"]
        (OUT / "route.json").write_text(json.dumps(
            {"provisoire": True, "pts": [[round(p[0], 6), round(p[1], 6), round(p[2], 1)] for p in pts]},
            separators=(",", ":")))
        print("tracé", len(pts), "points")


if __name__ == "__main__":
    main()
