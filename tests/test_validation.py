from dataclasses import replace
from datetime import date, datetime

from datarun import plan_engine as pe
from datarun import storage
from datarun.models import CheckIn, PlannedSession


def ps(day, kind="cotes", minutes=60, intensity="dur", week=13):
    return PlannedSession(None, day, week, pe.phase_of_week(week), kind, kind, minutes, 0, intensity)


def test_detects_consecutive_hard():
    msgs = pe.validate_week([ps(date(2027, 1, 13)), ps(date(2027, 1, 14))], [], set())
    assert len(msgs) == 1 and msgs[0].startswith("Deux séances dures")


def test_detects_volume_jump():
    week = [ps(date(2027, 3, 8), "footing", 240, "facile"), ps(date(2027, 3, 14), "sortie_longue", 240, "facile")]
    msgs = pe.validate_week(week, [6.0, 6.5, 7.0], set())
    assert any(m.startswith("Volume 8.0 h") for m in msgs)


def _week6(conn):
    pe.ensure_plan(conn)
    return storage.get_planned(conn, date(2027, 1, 11), date(2027, 1, 17))


def test_apply_refused_then_forced(conn):
    cotes = next(s for s in _week6(conn) if s.kind == "cotes")
    moved = replace(cotes, day=date(2027, 1, 14))
    msgs = pe.apply_change(conn, "coach", "test", cotes, moved, today=date(2027, 1, 11))
    assert msgs and msgs[0].startswith("Deux séances dures")
    assert storage.get_planned_by_id(conn, cotes.id).day == date(2027, 1, 13)
    pe.apply_change(conn, "coach", "test", cotes, moved, force=True, today=date(2027, 1, 11))
    assert storage.get_planned_by_id(conn, cotes.id).day == date(2027, 1, 14)
    last = storage.get_changes(conn, datetime(2000, 1, 1))[-1]
    assert last.author == "coach" and last.forced is True


def test_past_session_locked(conn):
    cotes = next(s for s in _week6(conn) if s.kind == "cotes")
    for force in (False, True):
        msgs = pe.apply_change(conn, "coach", "test", cotes, replace(cotes, duration_min=30), force=force,
                               today=date(2027, 1, 14))
        assert msgs == ["Séance passée : modification interdite"]
    assert storage.get_planned_by_id(conn, cotes.id).duration_min == cotes.duration_min


def test_pain_blocks_hard(conn):
    storage.save_checkin(conn, CheckIn(date(2027, 1, 12), douleur="genou"))
    pain = pe.pain_days(conn, date(2027, 1, 11), date(2027, 1, 17))
    assert date(2027, 1, 13) in pain and date(2027, 1, 11) not in pain
    msgs = pe.validate_week([ps(date(2027, 1, 13))], [], pain)
    assert msgs == ["Séance dure le 13/01 alors qu'une douleur est signalée"]


def test_preexisting_violation_does_not_block(conn):  # I2
    pe.ensure_plan(conn)
    week = storage.get_planned(conn, date(2027, 1, 11), date(2027, 1, 17))
    cotes = next(s for s in week if s.kind == "cotes")
    pe.apply_change(conn, "coach", "test", cotes, replace(cotes, day=date(2027, 1, 14)), force=True,
                    today=date(2027, 1, 11))
    footing = next(s for s in week if s.day == date(2027, 1, 11))
    msgs = pe.apply_change(conn, "coach", "test", footing, replace(footing, duration_min=30),
                           today=date(2027, 1, 11))
    assert msgs == []
    assert storage.get_planned_by_id(conn, footing.id).duration_min == 30


def test_generated_plan_passes_validation():  # I2
    plan = pe.generate_plan(4.5, 400)
    hours = {w: pe.week_hours([s for s in plan if s.week == w]) for w in range(1, 21)}
    for w in range(2, 20):
        prev = [hours[p] for p in range(max(w - 3, 1), w)]
        week = [s for s in plan if s.week == w]
        assert pe.validate_week(week, prev, set()) == [], w


def test_missed_hard_session_does_not_count_as_hard():  # M2 (remonté : bloquait tout replacement)
    missed = ps(date(2027, 1, 13))
    missed.status = "ratee"
    assert pe.validate_week([missed, ps(date(2027, 1, 14))], [], set()) == []
