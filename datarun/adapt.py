"""Règles d'adaptation automatique (spec §7) et check-in du jour."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

from datarun import load, plan_engine as pe, storage, volume
from datarun.config import PLAN_START
from datarun.models import HARD, RUNNING_KINDS, CheckIn, PlanChange, PlannedSession

KEY_KINDS = {"sortie_longue", "cotes", "seuil_montee", "sortie_dplus"}
SOFT_DAY_KINDS = {"footing", "tapis_incline"}


def _kind_family(kind: str) -> str:
    """Famille d'une séance prévue : muscu, natation ou course."""
    return kind if kind in ("muscu", "natation") else "course"


def _synced_through(conn) -> date | None:
    """Dernier jour complet couvert par une synchro réussie (la veille du jour de la synchro)."""
    last = storage.get_setting(conn, "last_sync")
    return datetime.fromisoformat(last).date() - timedelta(days=1) if last else None


def _horizon(today: date) -> date:
    """Fin de la semaine suivante : l'adaptation ne touche rien au-delà."""
    w = max(pe.week_of(today), 1)
    return pe.week_start(w) + timedelta(days=13)


def _rewrite(conn, s: PlannedSession, reason: str, **changes) -> PlannedSession:
    """Allègement : ne peut pas créer de violation, écrit sans validation mais journalisé."""
    new = replace(s, **changes)
    storage.update_planned(conn, new)
    storage.log_change(conn, PlanChange("moteur", reason, s.id, s.to_dict(), new.to_dict()))
    return new


def _to_easy(conn, s: PlannedSession, reason: str) -> PlannedSession:
    return _rewrite(conn, s, reason, kind="footing", intensity="facile", title="Footing facile (allégé)",
                    duration_min=int(round(s.duration_min * 0.6)), dplus_m=int(s.dplus_m * 0.5),
                    description=f"Remplace « {s.title} ». Facile, sans forcer.")


# ---------------- après synchro ----------------

def match_sessions(conn, today: date) -> list[str]:
    """Rattache les activités Garmin aux séances prévues.

    Une séance ratée redevient « faite » si l'activité arrive plus tard (montre synchronisée en retard).
    Une séance n'est marquée « ratée » que si une synchro réussie couvre déjà ce jour-là.
    """
    if today < PLAN_START:
        return []
    all_planned = storage.get_planned(conn, PLAN_START, today)
    done = storage.get_done_sessions(conn, PLAN_START, today)
    used = {s.done_group_id for s in all_planned if s.done_group_id}
    through = _synced_through(conn)
    n_done = n_missed = n_part = 0
    for s in [x for x in all_planned if x.status in ("prevue", "ratee")]:
        match = next((d for d in done if d.day == s.day and d.group_id not in used
                      and d.sport == _kind_family(s.kind)), None)
        if match:
            used.add(match.group_id)
            was_missed = s.status == "ratee"
            partie = volume.en_partie(s, match)
            pe.set_status(conn, s, "faite", f"Séance trouvée dans Garmin, faite en partie : {partie}" if partie else "Séance trouvée dans Garmin", match.group_id)
            if was_missed:
                _undo_reschedule(conn, s, today)
            n_done += 1
            n_part += bool(partie)
        elif (s.status == "prevue" and s.day < today and s.kind != "muscu"
              and through is not None and s.day <= through):
            pe.set_status(conn, s, "ratee", "Aucune activité Garmin ce jour-là")
            n_missed += 1
    msgs = []
    if n_done:
        msgs.append(f"{n_done} séance(s) validée(s) avec tes données Garmin." + (f" Dont {n_part} faite(s) en partie." if n_part else ""))
    if n_missed:
        msgs.append(f"{n_missed} séance(s) non faite(s).")
    return msgs


def _undo_reschedule(conn, s: PlannedSession, today: date) -> None:
    """La séance « ratée » avait en fait été faite : on retire son replacement s'il n'a pas encore eu lieu."""
    val = storage.get_setting(conn, f"resched_{s.id}") or ""
    if "|" not in val:
        return
    new_id, replaced = val.split("|", 1)
    copy = storage.get_planned_by_id(conn, int(new_id)) if new_id else None
    if copy and copy.status == "prevue" and copy.day >= today:
        storage.delete_planned(conn, copy.id)
        storage.log_change(conn, PlanChange("moteur", f"« {s.title} » finalement faite : replacement annulé",
                                            copy.id, copy.to_dict(), None))
        for rid in [int(x) for x in replaced.split(",") if x]:
            rs = storage.get_planned_by_id(conn, rid)
            if rs and rs.status == "remplacee" and rs.day >= today:
                pe.set_status(conn, rs, "prevue", "Replacement annulé : séance rétablie")


def reschedule_missed(conn, today: date) -> list[str]:
    w = pe.week_of(today)
    if w < 1 or w > 20:
        return []
    ws, we = pe.week_start(w), pe.week_start(w) + timedelta(days=6)
    msgs = []
    for s in storage.get_planned(conn, ws, today - timedelta(days=1)):
        if s.status != "ratee" or s.kind not in KEY_KINDS or s.source != "plan":
            continue
        if not storage.set_setting_once(conn, f"resched_{s.id}", "none"):
            continue
        placed = False
        d = today
        while d <= we and not placed:
            there = [x for x in storage.get_planned(conn, d, d) if x.status != "remplacee"]
            # seulement un jour où rien n'est encore fait et où il n'y a que du facile
            if all(x.kind in SOFT_DAY_KINDS and x.status == "prevue" for x in there):
                new = replace(s, id=None, day=d, status="prevue", done_group_id=None)
                if not pe.apply_change(conn, "moteur", f"Séance clé ratée le {s.day:%d/%m}, replacée", None, new,
                                       today=today):
                    copy = [x for x in storage.get_planned(conn, d, d)
                            if x.title == s.title and x.status == "prevue" and x.kind == s.kind][-1]
                    for x in there:
                        pe.set_status(conn, x, "remplacee", f"Remplacée par « {s.title} » (séance ratée replacée)")
                    storage.set_setting(conn, f"resched_{s.id}", f"{copy.id}|{','.join(str(x.id) for x in there)}")
                    msgs.append(f"{s.title} du {s.day:%d/%m} replacée le {d:%d/%m}.")
                    placed = True
            d += timedelta(days=1)
        if not placed:
            msgs.append(f"{s.title} du {s.day:%d/%m} non replacée (pas de jour libre sans risque cette semaine).")
    return msgs


def apply_load_rule(conn, today: date) -> list[str]:
    loads = load.daily_loads(storage.get_done_sessions(conn, today - timedelta(days=27), today))
    _, _, ratio = load.load_ratio(loads, today)
    if ratio is None or ratio <= 1.3:
        return []
    for s in storage.get_planned(conn, today, today + timedelta(days=2)):
        if s.status == "prevue" and s.intensity == "dur":
            if not storage.set_setting_once(conn, f"loadrule_{today.isoformat()}", str(s.id)):
                return []  # déjà appliquée aujourd'hui
            _to_easy(conn, s, f"Charge élevée (ratio {ratio:.2f})")
            return [f"Charge élevée (ratio {ratio:.2f}) : « {s.title} » du {s.day:%d/%m} allégée en footing facile."]
    return []


def run_all(conn, today: date) -> list[str]:
    from datarun import forme
    return (match_sessions(conn, today) + volume.suivre(conn, today) + reschedule_missed(conn, today) + apply_load_rule(conn, today)
            + forme.apply(conn, today))


# ---------------- check-in ----------------

def _today_runs(conn, today: date) -> list[PlannedSession]:
    return [s for s in storage.get_planned(conn, today, today) if s.status == "prevue" and s.kind in RUNNING_KINDS]


def _swap_mountain(conn, today: date) -> list[str]:
    runs = _today_runs(conn, today)
    if not runs or any(s.kind == "course" for s in runs):
        return []
    cur = max(runs, key=lambda s: s.dplus_m)
    w = pe.week_of(today)
    we = pe.week_start(max(w, 1)) + timedelta(days=6)
    later = [s for s in storage.get_planned(conn, today + timedelta(days=1), we)
             if s.status == "prevue" and s.kind in RUNNING_KINDS and s.kind != "course"]
    if not later:
        return []
    best = max(later, key=lambda s: s.dplus_m)
    if best.dplus_m <= cur.dplus_m:
        return []
    a, b = replace(cur, day=best.day), replace(best, day=cur.day)
    sim = [s for s in storage.get_planned(conn, today - timedelta(days=1), we + timedelta(days=1))
           if s.id not in (cur.id, best.id)] + [a, b]
    if pe.validate_week(sim, [], pe.pain_days(conn, today, we)):
        return ["Envie de montagne notée, mais l'échange créerait deux séances dures d'affilée : on garde le plan."]
    for old, new in ((cur, a), (best, b)):
        storage.update_planned(conn, new)
        storage.log_change(conn, PlanChange("moteur", "Envie de montagne : échange de séances", old.id,
                                            old.to_dict(), new.to_dict()))
    return [f"Envie de montagne : « {best.title} » passe aujourd'hui, « {cur.title} » le {best.day:%d/%m}."]


def apply_checkin(conn, c: CheckIn, today: date) -> list[str]:
    earlier = storage.get_checkins(conn, c.day, c.day)
    if c.envie is not None and not c.douleur and earlier and earlier[0].douleur:
        c = replace(c, douleur=earlier[0].douleur)  # un bouton rapide n'efface pas une douleur signalée
    storage.save_checkin(conn, c)
    msgs: list[str] = []
    horizon = _horizon(today)

    if c.douleur:
        for s in storage.get_planned(conn, today, today):
            if s.status == "prevue":
                pe.set_status(conn, s, "remplacee", f"Douleur signalée ({c.douleur})")
        msgs.append("Repos aujourd'hui. Si la douleur persiste plus de quelques jours, fais-toi examiner.")
        for s in storage.get_planned(conn, today + timedelta(days=1), horizon):
            if s.status == "prevue" and s.intensity in HARD:
                _to_easy(conn, s, f"Douleur signalée ({c.douleur}) : pas de séance dure")
        lieu = c.douleur.strip().lower()
        recent = [x for x in storage.get_checkins(conn, today - timedelta(days=13), today)
                  if x.douleur and x.douleur.strip().lower() == lieu]
        if len(recent) >= 2:
            for s in storage.get_planned(conn, today + timedelta(days=1), today + timedelta(days=7)):
                if s.status == "prevue" and storage.set_setting_once(conn, f"recurrent_{s.id}", lieu):
                    _rewrite(conn, s, f"Douleur récurrente ({lieu})", duration_min=int(round(s.duration_min * 0.7)),
                             dplus_m=int(s.dplus_m * 0.7))
            msgs.append(f"Douleur récurrente ({lieu}) : parle-en à ton coach.")
        return msgs

    if c.fatigue >= 4 or c.sommeil <= 2 or c.envie == "cuit":
        from datarun import forme
        already = {s.id for s, _ in forme.eased(conn, today)}          # déjà allégée ce matin : on n'allège pas deux fois
        runs = _today_runs(conn, today)
        if any(s.kind == "course" for s in runs):                      # une course ne devient pas un footing toute seule
            return ["Fatigue notée. C'est jour de course : pars plus lentement que prévu, et n'hésite pas à renoncer si ça ne va pas."]
        if already:
            return ["Fatigue notée. Ta séance est déjà allégée depuis ce matin. Repos complet si tu ne le sens pas."]
        first = storage.set_setting_once(conn, f"fatigue_{today.isoformat()}", "1")
        for s in (runs if first else []):
            if s.intensity in HARD:
                _to_easy(conn, s, "Fatigue signalée au check-in")
            else:
                _rewrite(conn, s, "Fatigue signalée au check-in", duration_min=int(round(s.duration_min * 0.7)),
                         dplus_m=int(s.dplus_m * 0.7))
        msgs.append("Fatigue notée : séance du jour allégée.")
    elif c.envie == "montagne":
        msgs += _swap_mountain(conn, today)

    if c.envie == "presse" and c.temps_dispo_min:
        runs = _today_runs(conn, today)
        if runs:
            s = max(runs, key=lambda s: s.duration_min)
            if s.duration_min > c.temps_dispo_min:
                k = c.temps_dispo_min / s.duration_min
                _rewrite(conn, s, f"Pressé : {c.temps_dispo_min}' disponibles", duration_min=c.temps_dispo_min,
                         dplus_m=int(s.dplus_m * k))
                msgs.append(f"Séance raccourcie à {c.temps_dispo_min}'.")
    if not msgs:
        msgs.append("Check-in enregistré.")
    return msgs
