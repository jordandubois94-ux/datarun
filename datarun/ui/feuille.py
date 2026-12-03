"""Feuille de route imprimable : version complète, version de poche, version pour les proches. Page HTML simple, sans script serveur."""
from __future__ import annotations

from datetime import date, timedelta
from html import escape

from datarun import course_profile as cp, forecast, race_plan as rp
from datarun.config import RACE_DATE, RACE_LIMIT_H, RACE_NAME, RACE_PLACE

CSS = """
*{box-sizing:border-box}body{margin:0;background:#0b0c0e;color:#1d1d1f;font:14px/1.4 -apple-system,BlinkMacSystemFont,Inter,"Segoe UI",sans-serif;-webkit-text-size-adjust:100%}
.bar{position:sticky;top:0;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:12px 16px;background:rgba(11,12,14,.94);z-index:2}
.bar a,.bar button{font:500 15px inherit;font-family:inherit;border:0;border-radius:9px;padding:9px 14px;background:#1b1c20;color:#ececee;text-decoration:none;cursor:pointer}
.bar .on{background:#3a3c43;color:#fff}.bar .go{background:#ececee;color:#0b0c0e}
.sheet{background:#f1f1ef;max-width:820px;margin:8px auto 40px;padding:28px 30px;border-radius:16px}
h1{font-size:26px;letter-spacing:-.025em;margin:0 0 2px}h2{font-size:16px;margin:20px 0 6px}p{margin:4px 0}.g{color:#6e6e73}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th{text-align:left;font-weight:500;color:#6e6e73;font-size:12px;padding:4px 8px 4px 0}
td{border-top:1px solid #d2d2d7;padding:8px 8px 8px 0;vertical-align:top}td b{font-size:16px;white-space:nowrap}.s{font-size:12.5px;color:#424245}.warn{color:#b0000f;font-weight:600}
.tag{display:inline-block;border:1px solid #1d1d1f;border-radius:4px;font-size:11px;padding:0 5px;margin-left:4px;white-space:nowrap}
.line{display:inline-block;min-width:150px;border-bottom:1px solid #86868b}
ul{margin:4px 0;padding-left:18px}.poche .sheet{max-width:400px;padding:16px 18px}.poche td{padding:5px 6px 5px 0}.poche h1{font-size:18px}
@media screen and (max-width:640px){.sheet{padding:18px 16px;margin:0 8px 30px}.hide{display:none}.moi thead{display:none}.moi tr{display:grid;grid-template-columns:48px 62px 1fr;border-top:1px solid #d2d2d7;padding:10px 0}.moi td{border:0;padding:0 6px 0 0}.moi td.food{grid-column:3;width:auto!important;padding-top:5px}}
@page{size:A4;margin:11mm}@media print{body{background:#fff;font-size:12px}.bar{display:none}.sheet{background:#fff;margin:0;padding:0;max-width:none;border-radius:0}.poche .sheet{width:88mm;max-width:88mm;border:1px dashed #86868b;padding:4mm}
tr,li{break-inside:avoid}.moi{font-size:11px;line-height:1.3}.moi td{padding:4px 7px 4px 0}.moi td b{font-size:13px}.moi .s{font-size:10.2px}.moi h1{font-size:20px}.moi h2{margin:9px 0 3px;font-size:13px}.moi ul,.moi p{margin:2px 0}.hide{display:table-cell}}
"""


def _hm(m: float) -> str:
    m = int(round(m))
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


def _km(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def _ravito(t) -> str:
    return {"confirme": '<span class="tag">ravito</span>', "suppose": '<span class="tag">ravito à confirmer</span>'}.get(t.ravito, "")


def _moi(p, c) -> str:
    rows = ""
    for x in c.legs:
        food = escape(x.t.manger) if x.t.manger else ""
        need = f"{x.besoin_glucides:.0f} g de glucides, {x.besoin_eau / 1000:.1f} l".replace(".", ",")
        lim = f'<div class="warn">barrière {escape(x.t.barriere)}</div>' if x.t.barriere else ""
        rows += (f"<tr><td><b>{_km(x.t.fin)}</b></td><td><b>{x.heure}</b>{lim}</td><td><b style='white-space:normal'>{escape(x.t.nom)}</b>{_ravito(x.t)}"
                 f'<div class="s">{_km(round(x.km, 1))} km, +{x.dplus:.0f} / −{x.dmoins:.0f} m, {_hm(x.minutes)}. {rp.EFFORTS[x.t.effort]}{", de nuit" if x.nuit else ""}'
                 f'{f". Arrêt {x.t.arret} min" if x.t.arret else ""}</div><div class="s">{escape(x.t.consigne)}</div></td>'
                 f'<td class="s food" style="width:27%">{f"<b style=font-size:13px;white-space:normal>{food}</b><br>" if food else ""}{need}</td></tr>')
    rules = "".join(f"<li>{escape(r)}</li>" for r in p.regles.splitlines() if r.strip())
    return (f"<table><thead><tr><th>Km</th><th>Heure</th><th>Où et comment</th><th>Manger et boire sur le tronçon</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<h2>Mes règles</h2><ul>{rules}</ul>")


def _poche(p, c) -> str:
    return "<table><tbody>" + "".join(
        f"<tr><td><b>{_km(x.t.fin)}</b></td><td><b>{x.heure}</b></td><td>{escape(x.t.nom)}{_ravito(x.t)}"
        f'{f"<div class=warn>barrière {escape(x.t.barriere)}</div>" if x.t.barriere else ""}<div class="s">+{x.dplus:.0f} −{x.dmoins:.0f}, {rp.EFFORTS[x.t.effort].lower()}'
        f'{", " + escape(x.t.manger) if x.t.manger else ""}</div></td></tr>' for x in c.legs) + "</tbody></table>"


def _proches(conn, c, today: date) -> str:
    f = forecast.forecast(conn, today)
    early, late = (min(c.total, f.low) / c.total, max(c.total, f.high) / c.total) if f else (0.93, 1.15)
    t0 = c.legs[0].depart
    rows = ""
    for x in c.legs:
        m = (x.arrivee - t0).total_seconds() / 60
        a, b = t0 + timedelta(minutes=int(m * early // 5 * 5)), t0 + timedelta(minutes=int(-(-m * late // 5) * 5))
        rows += (f"<tr><td><b>{_km(x.t.fin)}</b></td><td><b style='white-space:normal'>{escape(x.t.nom)}</b>{_ravito(x.t)}</td>"
                 f"<td><b>{a:%H:%M} à {b:%H:%M}</b></td><td class='hide'><span class='line'>&nbsp;</span></td></tr>")
    return ("<p>Voici où et quand tu peux me voir. Les heures sont une fourchette : je peux passer au début comme à la fin.</p>"
            "<table><thead><tr><th>Km</th><th>Où</th><th>Entre</th><th class='hide'>Se garer, notes</th></tr></thead><tbody>" + rows + "</tbody></table>"
            "<h2>Pour m'aider</h2><ul><li>Vérifie dans le règlement si l'aide extérieure est autorisée, et à quels ravitos.</li>"
            "<li>Prends une tenue chaude : il peut faire froid et venteux sur les crêtes en avril.</li><li>Le réseau passe mal en montagne. Pas de nouvelles ne veut pas dire problème.</li>"
            f"<li>La course se termine au plus tard {RACE_LIMIT_H} h après le départ.</li></ul>"
            "<h2>En cas de souci</h2><p>Secours : <b>112</b>. Organisation : <span class='line'>&nbsp;</span> Mon dossard : <span class='line' style='min-width:70px'>&nbsp;</span></p>")


def page(conn, today: date, pour: str) -> str:
    p, c, cfg = rp.plan_time(conn, today)
    pour = pour if pour in ("moi", "poche", "proches") else "moi"
    tabs = "".join(f'<a href="/feuille?pour={k}" class="{"on" if k == pour else ""}">{n}</a>' for k, n in (("moi", "Complète"), ("poche", "De poche"), ("proches", "Pour mes proches")))
    prov = ('<p class="warn">Tracé provisoire : les lieux, les heures et les ravitos seront à revérifier avec le parcours officiel.</p>' if cp.is_provisional() else "")
    body = _moi(p, c) if pour == "moi" else _poche(p, c) if pour == "poche" else _proches(conn, c, today)
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    head = f"Départ {int(cfg['start'][:2])} h {cfg['start'][3:]}, {RACE_PLACE}. " + ("" if pour == "proches" else f"Arrivée visée {c.legs[-1].heure} ({_hm(c.total)}).")
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Feuille de route, {RACE_NAME}</title>'
            f'<link rel="manifest" href="/manifest.webmanifest"><style>{CSS}</style></head><body class="{pour}"><div class="bar"><a href="/course?onglet=Feuille%20de%20route">‹ Retour</a>{tabs}'
            '<button class="go" onclick="print()">Imprimer ou garder en PDF</button></div>'
            f'<div class="sheet"><h1>{RACE_NAME}</h1><p class="g">{jours[RACE_DATE.weekday()].capitalize()} {RACE_DATE:%d/%m/%Y}. {head}</p>{prov}{body}</div></body></html>')
