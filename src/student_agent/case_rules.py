from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

CENT = Decimal("0.01")


def money(value: str | float | int | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Decision:
    issue: str
    cause: str
    status: str = "action_required"
    confidence: float = 0.95
    parties: list[tuple[str, str | None]] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    lines: list[tuple[str, Decimal, str | None]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)

    @property
    def amount(self) -> Decimal:
        return sum((line[1] for line in self.lines), Decimal(0))


def classify_intake(message: str) -> str:
    text = message.lower()
    if "never received order" in text or any(
        cue in text for cue in (" late", "promised date", "way after")
    ):
        return "delivery"
    if any(cue in text for cue in ("received my refund", "where is the refund")):
        return "refund"
    if any(cue in text for cue in ("canceled", "cancelled", "unavailable", "out of stock")):
        return "cancel"
    return "payment"


def unsupported(cause: str) -> Decision:
    return Decision("unsupported_claim", cause, status="no_action",
                    actions=["EXPLAIN_FINDINGS"])


def decide_payment(
    order: dict[str, Any],
    payments: list[dict[str, Any]],
    items: list[dict[str, Any]],
    policy: dict[str, Any],
) -> Decision | None:
    captures = [p for p in payments if p.get("status") == "captured"]
    cards = [(p, money(p["payment_value"])) for p in captures]
    collected = sum((amount for _, amount in cards), Decimal(0))
    order_id = order["order_id"]
    order_status = order["order_status"]
    if order_status in {"canceled", "cancelled", "unavailable"} and collected > 0:
        unavailable = order_status == "unavailable"
        rule = policy.get("canceled_or_unavailable_after_payment")
        if rule != "Refund the full amount captured for the order.":
            return None
        sellers = list(dict.fromkeys(item["seller_id"] for item in items if item.get("seller_id")))
        parties = (
            [("seller", seller) for seller in sellers[:5]] or [("seller", None)]
            if unavailable
            else [("platform", None)]
        )
        return Decision(
            "unavailable_order_paid" if unavailable else "canceled_order_paid",
            "ORDER_UNAVAILABLE_AFTER_CAPTURE" if unavailable else "ORDER_CANCELED_AFTER_CAPTURE",
            parties=parties, actions=["ISSUE_FULL_REFUND"],
            lines=[("ORDER_NOT_FULFILLED", collected, order_id)],
        )

    seen: set[tuple[str, Decimal]] = set()
    duplicates = []
    for payment, amount in cards:
        auth = payment.get("authorization_id")
        if not auth or amount <= 0:
            continue
        key = (auth, amount)
        if key in seen:
            duplicates.append(("DUPLICATE_CAPTURE", amount, payment.get("payment_reference")))
        seen.add(key)
    if duplicates and policy.get("duplicate_capture"):
        return Decision("duplicate_charge", "DUPLICATE_CAPTURE",
                        parties=[("payment_provider", None)],
                        actions=["REFUND_DUPLICATE_CHARGE"], lines=duplicates[:10])

    if not items or not cards:
        return None
    expected = sum((money(i["price"]) + money(i["freight_value"]) for i in items), Decimal(0))
    tolerance = money(policy.get("tolerance_brl", "0.01"))
    if collected - expected > tolerance and policy.get("overcharge"):
        return Decision("payment_mismatch", "CAPTURE_EXCEEDS_ORDER_TOTAL",
                        parties=[("payment_provider", None)], actions=["REFUND_OVERCHARGE"],
                        lines=[("OVERCHARGE", collected - expected, order_id)])
    if len(cards) > 1 and abs(collected - expected) <= tolerance and policy.get("split_payment"):
        return Decision("valid_split_payment", "SPLIT_PAYMENTS_MATCH_ORDER_TOTAL",
                        status="no_action", actions=["EXPLAIN_SPLIT_PAYMENT"])
    return None if abs(collected - expected) > tolerance else unsupported("PAYMENT_MATCHES_TOTAL")


def _timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    result = datetime.fromisoformat(value)
    return result.replace(tzinfo=UTC) if result.tzinfo is None else result


def decide_delivery(
    order: dict[str, Any],
    shipment: dict[str, Any],
    items: list[dict[str, Any]],
    policy: dict[str, Any],
    sources: dict[str, Any],
) -> Decision | None:
    delivered = _timestamp(shipment.get("delivered_at"))
    order_delivered = _timestamp(
        order.get("order_delivered_customer_date") or order.get("delivered_at")
    )
    estimated = _timestamp(shipment.get("estimated_delivery_date")
                           or order.get("order_estimated_delivery_date"))
    conflicts = []
    if delivered and order_delivered and delivered != order_delivered:
        authority = sources.get("delivery_date", "")
        if authority == "Carrier tracking (shipment) is authoritative over the order record.":
            preference = "shipment"
        else:
            return None
        conflicts.append({
            "field": "delivered_at", "sources": ["order", "shipment"],
            "selected_source": preference, "resolution_code": "POLICY_SOURCE_PRECEDENCE",
        })
    if not delivered or not estimated:
        return None
    late_days = (delivered.date() - estimated.date()).days
    if late_days <= 0:
        result = unsupported("DELIVERED_WITHIN_PROMISE")
    else:
        handed = _timestamp(shipment.get("handed_to_carrier_at"))
        limits = [(item, _timestamp(item.get("shipping_limit_date"))) for item in items]
        latest_limit = max((limit for _, limit in limits if limit is not None), default=None)
        if handed is None or latest_limit is None:
            return None
        seller_late = handed > latest_limit
        sellers = list(dict.fromkeys(
            item["seller_id"] for item, limit in limits
            if limit is not None and handed > limit and item.get("seller_id")
        ))
        result = Decision(
            "late_delivery_seller" if seller_late else "late_delivery_logistics",
            "SELLER_HANDED_OVER_LATE" if seller_late else "CARRIER_DELIVERED_LATE",
            parties=([("seller", seller) for seller in sellers[:5]] if seller_late
                     else [("logistics_provider", shipment.get("carrier_id"))]),
            actions=["CONTACT_SELLER" if seller_late else "CONTACT_LOGISTICS_PROVIDER"],
        )
        freight = sum((money(item["freight_value"]) for item in items), Decimal(0))
        if freight > 0 and policy.get("compensation") == (
            "Refund the total freight_value of the order."
        ):
            result.lines.append(("SHIPPING_FEE", freight, order["order_id"]))
            result.actions.append("REFUND_SHIPPING")
    result.conflicts = conflicts
    if conflicts:
        result.confidence = 0.9
    return result


def decide_refund(
    case: dict[str, Any], refunds: list[dict[str, Any]], policy: dict[str, Any]
) -> Decision | None:
    refund = max(refunds, key=lambda row: row.get("requested_at") or "")
    status = refund.get("status")
    if status == "failed":
        if not policy.get("failed_refund") or "amount" not in refund:
            return None
        amount = money(refund["amount"])
        return Decision("refund_failed", "REFUND_PROCESSOR_FAILED",
                        parties=[("payment_provider", refund.get("payment_provider_id"))],
                        actions=["RETRY_REFUND"],
                        lines=[("FAILED_REFUND_REISSUE", amount, refund.get("refund_id"))])
    if status in {"pending", "processing"}:
        requested = _timestamp(refund.get("created_at") or refund.get("requested_at"))
        received = _timestamp(case.get("received_at"))
        deadline = _timestamp(refund.get("expected_by"))
        if deadline and received:
            overdue = received > deadline
        else:
            sla_days = policy.get("processing_days")
            overdue = bool(requested and received and isinstance(sla_days, int)
                           and (received - requested).days > sla_days)
        if overdue or not policy.get("pending_within_sla"):
            return None
        return Decision("refund_pending", "REFUND_IN_PROGRESS", status="no_action",
                        parties=[("payment_provider", refund.get("payment_provider_id"))],
                        actions=["COMMUNICATE_REFUND_SLA"])
    if status in {"completed", "succeeded", "refunded"}:
        return unsupported("REFUND_ALREADY_COMPLETED")
    return None
