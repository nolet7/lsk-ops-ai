"""Deterministic weighbridge rules taken from SOP-WB-001.

Why rules and not ML or an agent here: the limits are written policy, must be explainable to a
grower in a dispute, and must give the same answer every time. (Module 9: when NOT to use agents.)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from lsk_ops.validator.schemas import RuleHit, ScaleTicket, ValidationResult

NET_TOLERANCE_KG = 5.0
TARE_MIN_KG, TARE_MAX_KG = 8_000.0, 20_000.0
GROSS_MAX_KG = 45_000.0
SUCROSE_MIN, SUCROSE_MAX = 8.0, 18.0
WINDOW_START_H, WINDOW_END_H = 5, 22


@dataclass
class RuleContext:
    """State carried across tickets in a batch (duplicates, quota running totals)."""

    seen_ticket_ids: set[str] = field(default_factory=set)
    grower_quota_kg: dict[str, float] = field(default_factory=dict)
    grower_delivered_kg: dict[str, float] = field(default_factory=dict)


Rule = Callable[[ScaleTicket, RuleContext], RuleHit | None]


def r001_gross_above_tare(t: ScaleTicket, _: RuleContext) -> RuleHit | None:
    if t.gross_kg <= t.tare_kg:
        return RuleHit(rule_id="R001", severity="block", message="Gross weight is not above tare")
    return None


def r002_net_matches(t: ScaleTicket, _: RuleContext) -> RuleHit | None:
    diff = abs((t.gross_kg - t.tare_kg) - t.net_kg)
    if diff > NET_TOLERANCE_KG:
        return RuleHit(
            rule_id="R002",
            severity="block",
            message=f"Net weight differs from gross - tare by {diff:.0f} kg (limit 5 kg)",
        )
    return None


def r003_weight_limits(t: ScaleTicket, _: RuleContext) -> RuleHit | None:
    if not TARE_MIN_KG <= t.tare_kg <= TARE_MAX_KG:
        return RuleHit(rule_id="R003", severity="review", message="Tare outside 8,000-20,000 kg")
    if t.gross_kg > GROSS_MAX_KG:
        return RuleHit(rule_id="R003", severity="block", message="Gross exceeds 45,000 kg limit")
    return None


def r004_receiving_window(t: ScaleTicket, _: RuleContext) -> RuleHit | None:
    if not WINDOW_START_H <= t.delivered_at.hour < WINDOW_END_H:
        return RuleHit(
            rule_id="R004",
            severity="review",
            message="Delivered outside the 05:00-22:00 window; supervisor approval needed",
        )
    return None


def r005_duplicate_ticket(t: ScaleTicket, ctx: RuleContext) -> RuleHit | None:
    if t.ticket_id in ctx.seen_ticket_ids:
        return RuleHit(rule_id="R005", severity="block", message="Duplicate ticket number")
    ctx.seen_ticket_ids.add(t.ticket_id)
    return None


def r006_sucrose_range(t: ScaleTicket, _: RuleContext) -> RuleHit | None:
    if not SUCROSE_MIN <= t.sucrose_pct <= SUCROSE_MAX:
        return RuleHit(rule_id="R006", severity="review", message="Sucrose outside 8-18%; re-test")
    return None


def r007_grower_quota(t: ScaleTicket, ctx: RuleContext) -> RuleHit | None:
    quota = ctx.grower_quota_kg.get(t.grower_id)
    delivered = ctx.grower_delivered_kg.get(t.grower_id, 0.0) + max(t.net_kg, 0.0)
    ctx.grower_delivered_kg[t.grower_id] = delivered
    if quota is not None and delivered > quota:
        return RuleHit(
            rule_id="R007",
            severity="review",
            message=f"Grower over quota ({delivered / 1000:.0f} t of {quota / 1000:.0f} t)",
        )
    return None


RULES: list[Rule] = [
    r001_gross_above_tare,
    r002_net_matches,
    r003_weight_limits,
    r004_receiving_window,
    r005_duplicate_ticket,
    r006_sucrose_range,
    r007_grower_quota,
]


def validate(ticket: ScaleTicket, ctx: RuleContext | None = None) -> ValidationResult:
    ctx = ctx or RuleContext()
    hits = [hit for rule in RULES if (hit := rule(ticket, ctx)) is not None]
    if any(h.severity == "block" for h in hits):
        status = "blocked"
    elif hits:
        status = "review"
    else:
        status = "ok"
    return ValidationResult(
        ticket_id=ticket.ticket_id, status=status, hits=hits, postable=status == "ok"
    )


def validate_many(
    tickets: Iterable[ScaleTicket], quotas_kg: dict[str, float] | None = None
) -> list[ValidationResult]:
    ctx = RuleContext(grower_quota_kg=dict(quotas_kg or {}))
    return [validate(t, ctx) for t in tickets]
