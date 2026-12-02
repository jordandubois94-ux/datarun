"""Fabrique le corps 3D de la page Santé à partir de Z-Anatomy et BodyParts3D.

    python tools/build_body.py DOSSIER_GLB DOSSIER_OBJ_BODYPARTS3D
Dépendances : numpy, scipy, DracoPy, fast-simplification, trimesh (pas nécessaires pour faire tourner l'appli).

Sortie : datarun/ui/static/anatomie/corps.bin + corps.json
 - chaque pièce : sommets uint16 quantifiés (x, y, z) dans la boîte globale, puis indices uint32
 - pièces fusionnées par structure du catalogue (datarun/anatomie.py) et par côté
Licence du résultat : CC BY-SA 4.0 (BodyParts3D © DBCLS ; Z-Anatomy).
"""
import json
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path

import DracoPy
import fast_simplification
import numpy as np
import trimesh
from scipy.interpolate import RBFInterpolator

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from datarun.anatomie import STRUCTURES  # noqa: E402

OUT = ROOT / "datarun" / "ui" / "static" / "anatomie"


def quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_glb(path):
    b = path.read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + n])
    bin_ = b[20 + n + 8:]
    cache = {}

    def mesh(i):
        if i not in cache:
            vs, fs, off = [], [], 0
            for p in j["meshes"][i]["primitives"]:
                ext = p.get("extensions", {}).get("KHR_draco_mesh_compression")
                if not ext:
                    continue
                bv = j["bufferViews"][ext["bufferView"]]
                o = bv.get("byteOffset", 0)
                m = DracoPy.decode(bin_[o:o + bv["byteLength"]])
                v = np.asarray(m.points, dtype=np.float64).reshape(-1, 3)
                f = np.asarray(m.faces, dtype=np.int64).reshape(-1, 3)
                vs.append(v)
                fs.append(f + off)
                off += len(v)
            cache[i] = (np.vstack(vs), np.vstack(fs)) if vs else (np.zeros((0, 3)), np.zeros((0, 3), int))
        return cache[i]

    parent = {c: i for i, nd in enumerate(j["nodes"]) for c in nd.get("children", [])}

    def world(i):
        nd = j["nodes"][i]
        m = np.eye(4)
        if "matrix" in nd:
            m = np.array(nd["matrix"]).reshape(4, 4).T
        else:
            m[:3, :3] = quat(nd.get("rotation", [0, 0, 0, 1])) @ np.diag(nd.get("scale", [1, 1, 1]))
            m[:3, 3] = nd.get("translation", [0, 0, 0])
        return world(parent[i]) @ m if i in parent else m

    for i, nd in enumerate(j["nodes"]):
        if "mesh" not in nd:
            continue
        v, f = mesh(nd["mesh"])
        if not len(f):
            continue
        w = world(i)
        v2 = v @ w[:3, :3].T + w[:3, 3]
        if np.linalg.det(w[:3, :3]) < 0:
            f = f[:, ::-1]
        yield nd.get("extras", {}).get("za_name") or nd.get("name", ""), v2, f


def simplify(v, f, target):
    m = trimesh.Trimesh(v, f, process=False)
    m.merge_vertices(merge_tex=True, merge_norm=True, digits_vertex=5)
    v, f = np.asarray(m.vertices), np.asarray(m.faces)
    if len(f) > target:
        v, f = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32),
                                            target_reduction=1 - target / len(f), agg=4)
    return np.asarray(v, dtype=np.float64), np.asarray(f, dtype=np.int64)


def load_obj(path):
    vs, fs = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                vs.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("f "):
                ids = [int(x.split("/")[0]) - 1 for x in line.split()[1:]]
                fs += [[ids[0], ids[k], ids[k + 1]] for k in range(1, len(ids) - 1)]
    return np.array(vs), np.array(fs)


def pairs(folder):
    """nom BodyParts3D (« right femur ») → fichier, pour les concepts faits d'un seul élément."""
    el = defaultdict(list)
    for line in open(folder / "isa_element_parts.txt", encoding="utf-8"):
        c = line.strip().split(chr(9))
        if len(c) == 3 and re.match(r"(right|left) ", c[1]):
            el[c[1]].append(c[2])
    return {k: v[0] for k, v in el.items() if len(v) == 1}


def over_rectus(c, rect):
    """Centres de triangles situés devant le grand droit."""
    bins = np.linspace(rect[:, 1].min(), rect[:, 1].max(), 30)
    half = np.array([np.abs(rect[(rect[:, 1] >= a) & (rect[:, 1] <= b), 0]).max(initial=0) for a, b in zip(bins, bins[1:])])
    i = np.clip(np.searchsorted(bins, c[:, 1]) - 1, 0, len(half) - 1)
    inside = (c[:, 1] > bins[0]) & (c[:, 1] < bins[-1])
    return inside & (np.abs(c[:, 0]) < half[i] - 0.003) & (c[:, 2] > 0)


def make_shorts(skin):
    """Short de course : anneaux lissés autour du bassin puis de chaque cuisse."""
    n = 72
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)

    def ring(pts, c, pad):
        d = pts - c
        a, r = np.arctan2(d[:, 1], d[:, 0]) % (2 * np.pi), np.hypot(d[:, 0], d[:, 1])
        out = np.zeros(n)
        for k, t in enumerate(ang):
            near = np.abs((a - t + np.pi) % (2 * np.pi) - np.pi) < 0.12
            out[k] = np.percentile(r[near], 92) if near.sum() > 2 else np.nan
        ok = ~np.isnan(out)
        out = np.interp(ang, ang[ok], out[ok], period=2 * np.pi)
        w = np.array([1, 2, 3, 2, 1]) / 9
        for _ in range(3):
            out = sum(np.roll(out, s) * w[s + 2] for s in range(-2, 3))
        return out + pad

    lim = np.interp(skin[:, 1], [0.66, 0.86, 0.95, 1.02], [0.2, 0.195, 0.178, 0.15])   # sans les avant-bras
    body = skin[np.abs(skin[:, 0]) < lim]
    genital = (np.abs(body[:, 0]) < 0.05) & (body[:, 1] < 0.875) & (body[:, 2] > 0.02)
    body = body[~genital]
    vs, fs = [], []

    def tube(ys, sel, centre, pad):
        rings = []
        for y in ys:
            b = body[(np.abs(body[:, 1] - y) < 0.012) & sel(body)]
            c = centre(b)
            rings.append((c, ring(b[:, [0, 2]], c, pad(y))))
        r = np.array([x[1] for x in rings])
        for _ in range(2):
            r[1:-1] = (r[:-2] + 2 * r[1:-1] + r[2:]) / 4
        off = len(vs)
        for (c, _), rr, y in zip(rings, r, ys):
            for t, q in zip(ang, rr):
                vs.append([c[0] + np.cos(t) * q, y, c[1] + np.sin(t) * q])
        for i in range(len(ys) - 1):
            for k in range(n):
                a, b = off + i * n + k, off + i * n + (k + 1) % n
                fs.extend([[a, a + n, b], [b, a + n, b + n]])

    tube(np.linspace(0.985, 0.792, 20), lambda b: b[:, 0] > -9, lambda b: np.array([0, (b[:, 2].min() + b[:, 2].max()) / 2]),
         lambda y: 0.007)
    for s in (-1, 1):
        tube(np.linspace(0.845, 0.665, 16), lambda b, s=s: b[:, 0] * s > 0.004,
             lambda b: np.array([(b[:, 0].min() + b[:, 0].max()) / 2, (b[:, 2].min() + b[:, 2].max()) / 2]),
             lambda y: 0.006 + (0.845 - y) * 0.06)
    return {"key": "short", "side": "", "v": np.array(vs), "f": np.array(fs)}


def main():
    src, obj_dir = Path(sys.argv[1]), Path(sys.argv[2])
    OUT.mkdir(parents=True, exist_ok=True)
    pats = [(k, re.compile(s[5] + r"\Z")) for k, s in STRUCTURES.items()]
    groups, unused, ref = defaultdict(list), set(), {}
    for fn in ("muscular", "skeletal", "joints"):
        for name, v, f in load_glb(src / f"public_models_{fn}.glb"):
            side = {".l": "gauche", ".r": "droit"}.get(name[-2:], "")
            base = re.sub(r"\.[lr]\Z", "", name)
            ref[name] = v
            if re.search(r"bursa|sheath|fascia\b|septum", base, re.I) or (fn == "joints" and base in ("Femur",)):
                continue
            key = next((k for k, p in pats if p.match(base)), None)
            if key is None:
                unused.add(base)
                continue
            groups[key, side].append((v, f))
    missing = [k for k in STRUCTURES if not any(g[0] == k for g in groups)]
    print("structures sans maillage :", missing)
    print("ignorés :", [u for u in sorted(unused) if re.search("muscle|patell|tibialis|tensor|fibul|talo|menis|collateral", u, re.I)])

    # les aponévroses des obliques recouvrent le grand droit : on les ouvre pour pouvoir voir et viser les abdos
    rect = np.vstack([v for (k, _), lst in groups.items() if k == "grand_droit" for v, _ in lst])
    for key in ("oblique_externe", "oblique_interne"):
        for side in ("droit", "gauche"):
            groups[key, side] = [(v, f[~over_rectus(v[f].mean(1), rect)]) for v, f in groups[key, side]]

    parts = []
    for (key, side), lst in sorted(groups.items()):
        vv, ff = [], []
        off = 0
        for v, f in lst:
            ext = np.ptp(v, axis=0)
            area = trimesh.Trimesh(v, f, process=False).area
            tgt = int(np.clip(area * 34000, 120, 3600))       # triangles selon la surface (m²)
            if max(ext) < 0.06:
                tgt = min(tgt, 360)
            v2, f2 = simplify(v, f, tgt)
            vv.append(v2)
            ff.append(f2 + off)
            off += len(v2)
        parts.append({"key": key, "side": side, "v": np.vstack(vv), "f": np.vstack(ff)})

    # --- peau (BodyParts3D, en mm, z vers le haut), déformée pour épouser Z-Anatomy : repères pris sur les
    #     os et muscles présents dans les deux bases
    conv = lambda p: np.stack([p[:, 0], p[:, 2], -p[:, 1]], 1) / 1000  # noqa: E731
    sv, sf = load_obj(obj_dir / "FJ2810.obj")
    sv = conv(sv)

    def marks(v):
        o = np.argsort(v[:, 1])
        n = max(3, len(v) // 40)
        return np.stack([v.mean(0), v[o[:n]].mean(0), v[o[-n:]].mean(0)])

    src_pts, dst_pts = [], []
    for bp_name, el in pairs(obj_dir.parent).items():
        side = {"right": ".r", "left": ".l"}[bp_name.split(" ")[0]]
        base = bp_name.split(" ", 1)[1].lower()
        hit = next((n for n in ref if n.endswith(side) and re.sub(r" (muscle|bone)", "", n[:-2].lower())
                    == re.sub(r" (muscle|bone)", "", base)), None)
        fp = obj_dir / f"{el}.obj"
        if hit and fp.exists():
            src_pts.append(marks(conv(load_obj(fp)[0])))
            dst_pts.append(marks(ref[hit]))
    a, b = np.vstack(src_pts), np.vstack(dst_pts)
    print("repères", len(a), "écart moyen avant", np.linalg.norm(a - b, axis=1).mean())
    ok = np.linalg.norm((a - b) - np.median(a - b, axis=0), axis=1) < 0.09
    rbf = RBFInterpolator(a[ok], b[ok] - a[ok], kernel="thin_plate_spline", smoothing=0.002, neighbors=80)
    print("écart après", np.linalg.norm(a[ok] + rbf(a[ok]) - b[ok], axis=1).mean())
    m = trimesh.Trimesh(sv, sf, process=True)
    sk = max(m.split(only_watertight=False), key=lambda c: c.area)
    sk.vertices = sk.vertices + rbf(sk.vertices)
    print("peau", len(sk.faces), sk.bounds)
    v, f = simplify(np.asarray(sk.vertices), np.asarray(sk.faces), 60000)
    parts.append({"key": "peau", "side": "", "v": v, "f": f})

    parts.append(make_shorts(np.asarray(sk.vertices)))
    hair = next((line.strip().split(chr(9))[2] for line in open(obj_dir.parent / "isa_element_parts.txt", encoding="utf-8")
                 if line.split(chr(9))[1:2] == ["hair of head"]), None)
    if hair and (obj_dir / f"{hair}.obj").exists():
        hv, hf = load_obj(obj_dir / f"{hair}.obj")
        hv = conv(hv)
        hv = hv + rbf(hv)
        print("cheveux", len(hf), hv.min(0), hv.max(0))
        hv, hf = simplify(hv, hf, 9000)
        parts.append({"key": "cheveux", "side": "", "v": hv, "f": hf})
    allv = np.vstack([p["v"] for p in parts])
    lo, hi = allv.min(0), allv.max(0)
    blob, meta, off = bytearray(), [], 0
    for p in parts:
        q = np.round((p["v"] - lo) / (hi - lo) * 65535).astype("<u2").tobytes()
        ix = p["f"].astype("<u4").tobytes()
        q += b"\0" * (-len(q) % 4)
        meta.append({"k": p["key"], "s": p["side"], "o": off, "nv": len(p["v"]), "nf": len(p["f"])})
        blob += q + ix
        off += len(q) + len(ix)
    (OUT / "corps.bin").write_bytes(bytes(blob))
    (OUT / "corps.json").write_text(json.dumps({"lo": lo.tolist(), "hi": hi.tolist(), "parts": meta},
                                               separators=(",", ":")))
    print("pièces", len(parts), "triangles", sum(len(p["f"]) for p in parts), "octets", len(blob), "boîte", lo, hi)


if __name__ == "__main__":
    main()
