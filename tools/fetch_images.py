"""Télécharge l'image de chaque structure (datarun/anatomie.py) depuis Wikipédia / Wikimedia Commons.

    python tools/fetch_images.py
Enregistre static/anatomie/img/<clé>.webp et images.json (auteur, licence, page source). Dépendance : pillow.
OVERRIDE force un fichier Commons précis quand l'image principale de l'article ne convient pas.
"""
import html
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from datarun.anatomie import STRUCTURES  # noqa: E402

OUT = ROOT / "datarun" / "ui" / "static" / "anatomie"
UA = {"User-Agent": "anatomy-image-fetcher/1.0 (offline personal app)"}
OVERRIDE: dict[str, str] = {
    'grand_fessier': 'Gluteus maximus.png',
    'droit_femoral': 'Rectus femoris.png',
    'vaste_lateral': 'Vastus lateralis muscle.png',
    'vaste_medial': 'Vastus medialis muscle.png',
    'vaste_intermediaire': "Gerrish's Text-book of Anatomy (1902) - Fig. 381.png",
    'biceps_femoral': 'Biceps femoris muscle long head.PNG',
    'semi_tendineux': 'Semitendinosus muscle.PNG',
    'semi_membraneux': 'Semimembranosus muscle.PNG',
    'long_adducteur': 'Muscle long adducteur.png',
    'gracile': 'Muscle gracile.png',
    'bandelette': 'Anterior Hip Muscles 2.PNG',
    'pectine': 'Muscle pectiné.png',
    'calcaneus': 'Ossa pedis (sin) - calcaneus (medial view).jpg',
    'talus': 'Ossa pedis - talus (medialis, lateralis).jpg',
    'rotule': 'Patella - facies anterior et posterior patellae.jpg',
    'orteils': 'Phalanges of the foot04 superior view.png',
    'crane': 'Human Skull Lateral View Unlabeled.jpg',
    'gastrocnemien': 'Gastrocnemius.png',
    'omoplate': 'Scapula - anterior view.png',
    'extenseurs_ab': 'Extensor digitorum muscle.png',
    'flechisseurs_ab': 'Musculusflexordigitorumsuperficialis.png',
    'main_os': 'Hand-bones.jpg',
    'ancone': 'Musculusanconeus2.png',
    'oblique_externe': 'Grays Anatomy Muscle oblique externe.png',
    'oblique_interne': 'Transversus abdominis.png',
    'soleaire': 'Soleus muscle - posterior view.png',
    'tibial_posterieur': 'Tibialis posterior.png',
    'brachial': 'Brachialis.png',
    'ligament_inguinal': 'Gray321.png',
    'diaphragme': 'Diaphragm - 2.png',
    'tfl': 'Tensor fasciae latae.png',
    'extenseurs_orteils': 'Extensor digitorum longus.png',
    'coiffe': 'Gray412.png',
    'fibulaires': 'Gray438.png',
}


def get(url, raw=False):
    for k in range(6):
        try:
            d = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
            return d if raw else json.loads(d)
        except Exception as e:
            err = e
            time.sleep(10 + 25 * k)
    raise RuntimeError(f"{url[:120]} : {err}")


def api(host, **q):
    q.update(format="json", formatversion=2)
    return get(f"https://{host}/w/api.php?" + urllib.parse.urlencode(q))


def clean(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t or ""))).strip()


def main():
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    jf = OUT / "images.json"
    done = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else {}
    only = set(sys.argv[1:])
    titles = {k: v[4] for k, v in STRUCTURES.items()}
    lead = {}
    ts = sorted(set(titles.values()))
    for i in range(0, len(ts), 40):
        r = api("en.wikipedia.org", action="query", titles="|".join(ts[i:i + 40]), redirects=1, prop="pageimages",
                piprop="name", pilimit=50)["query"]
        back = {}
        for m in r.get("normalized", []) + r.get("redirects", []):
            back.setdefault(m["to"], []).append(m["from"])

        def origins(t):
            out = {t}
            for f in back.get(t, []):
                out |= origins(f)
            return out

        for p in r["pages"]:
            for o in origins(p["title"]):
                if p.get("pageimage"):
                    lead[o] = p["pageimage"]
    for k, t in titles.items():
        fn = OVERRIDE.get(k) or lead.get(t)
        if only and k not in only:
            continue
        if not fn:
            print("PAS D'IMAGE", k, t)
            continue
        if done.get(k, {}).get("fichier") == fn and (OUT / "img" / f"{k}.webp").exists():
            continue
        p = api("commons.wikimedia.org", action="query", titles="File:" + fn, prop="imageinfo", iiprop="url|size|extmetadata|mime",
                iiurlwidth=960)["query"]["pages"][0]
        if "imageinfo" not in p:
            p = api("en.wikipedia.org", action="query", titles="File:" + fn, prop="imageinfo",
                    iiprop="url|size|extmetadata|mime", iiurlwidth=960)["query"]["pages"][0]
        ii = p["imageinfo"][0]
        # Wikimedia ne sert vite que ses tailles standard, plus petites que l'original
        if ii["mime"] != "image/svg+xml" and ii["width"] <= 960:
            size = max((w for w in (500, 330, 250, 120) if w < ii["width"]), default=None)
            if size:
                q = api("commons.wikimedia.org", action="query", titles=p["title"], prop="imageinfo", iiprop="url",
                        iiurlwidth=size)["query"]["pages"][0]
                ii["thumburl"] = q["imageinfo"][0].get("thumburl") or ii["url"]
        md = ii["extmetadata"]
        im = Image.open(io.BytesIO(get(ii.get("thumburl") or ii["url"], raw=True)))
        im.seek(0)
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, "white")
        im = Image.alpha_composite(bg, im).convert("RGB")
        im.thumbnail((820, 820))
        im.save(OUT / "img" / f"{k}.webp", quality=82)
        done[k] = {"src": f"/dr/anatomie/img/{k}.webp", "w": im.width, "h": im.height, "fichier": fn,
                   "auteur": clean(md.get("Artist", {}).get("value"))[:120] or "Auteur inconnu",
                   "licence": clean(md.get("LicenseShortName", {}).get("value")) or "voir la source",
                   "page": ii["descriptionurl"]}
        print(k, "|", fn, "|", done[k]["licence"])
        jf.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(5)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
