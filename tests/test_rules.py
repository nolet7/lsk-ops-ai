from datetime import datetime

from lsk_ops.validator.rules import RuleContext, validate, validate_many
from lsk_ops.validator.schemas import ScaleTicket


def ticket(**kw) -> ScaleTicket:
    base = dict(
        ticket_id="T1",
        truck_id="TRK-1",
        grower_id="G001",
        delivered_at=datetime(2026, 1, 5, 9, 0),
        gross_kg=36000.0,
        tare_kg=14000.0,
        net_kg=22000.0,
        sucrose_pct=13.0,
    )
    base.update(kw)
    return ScaleTicket(**base)


def rule_ids(result) -> set[str]:
    return {h.rule_id for h in result.hits}


def test_clean_ticket_is_postable():
    r = validate(ticket())
    assert r.status == "ok" and r.postable and not r.hits


def test_swapped_weights_blocked():
    r = validate(ticket(gross_kg=14000.0, tare_kg=36000.0, net_kg=-22000.0))
    assert r.status == "blocked" and "R001" in rule_ids(r)


def test_net_mismatch_blocked():
    assert "R002" in rule_ids(validate(ticket(net_kg=23800.0)))


def test_overweight_blocked():
    r = validate(ticket(gross_kg=52000.0, net_kg=38000.0))
    assert r.status == "blocked" and "R003" in rule_ids(r)


def test_out_of_window_needs_review():
    r = validate(ticket(delivered_at=datetime(2026, 1, 5, 2, 0)))
    assert r.status == "review" and "R004" in rule_ids(r)


def test_duplicate_detected_within_batch():
    results = validate_many([ticket(), ticket()])
    assert results[0].status == "ok"
    assert "R005" in rule_ids(results[1])


def test_sucrose_out_of_range():
    assert "R006" in rule_ids(validate(ticket(sucrose_pct=24.5)))


def test_quota_exceeded_flags_review():
    ctx = RuleContext(grower_quota_kg={"G001": 30000.0})
    validate(ticket(ticket_id="A"), ctx)
    r = validate(ticket(ticket_id="B"), ctx)
    assert "R007" in rule_ids(r)
