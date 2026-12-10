from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import OUTPUT_SCHEMA_VERSION
from .case_rules import (
    Decision,
    classify_intake,
    decide_delivery,
    decide_payment,
    decide_refund,
    money,
    unsupported,
)
from .fallback import insufficient_evidence_output
from .resilience import ResilientGateway
from .trace import TraceWriter

ENTITY_GROUPS = ("order_ids", "item_ids", "seller_ids", "payment_references", "shipment_ids")


class Investigation:
    def __init__(self, case_id: str, gateway: ResilientGateway, trace: TraceWriter):
        self.case_id = case_id
        self.gateway = gateway
        self.trace = trace
        self.evidence: dict[str, str] = {}
        self.covered: dict[str, set[str]] = {}

    def emit(self, event_type: str, actor: str, **fields: Any) -> None:
        self.trace.emit(case_id=self.case_id, actor=actor, event_type=event_type, **fields)

    async def ask(
        self, actor: str, requests: list[tuple[str, dict[str, str]]]
    ) -> list[dict[str, Any]]:
        self.emit("task_assigned", "coordinator", target=actor, decision_code="GATHER_EVIDENCE")
        rows = []
        refs = []
        for tool, arguments in requests:
            result = await self.gateway.call(tool, case_id=self.case_id, **arguments)
            ref = result["evidence_ref"]
            self.evidence[ref] = self.case_id
            self.emit("tool_result_consumed", actor, tool_name=tool, evidence_refs=[ref])
            refs.append(ref)
            rows.append(result["data"])
        self.emit("handoff", actor, target="coordinator", decision_code="EVIDENCE_READY",
                  evidence_refs=list(dict.fromkeys(refs))[:20])
        return rows

    def entities(self, **groups: list[str]) -> None:
        for name, values in groups.items():
            self.covered.setdefault(name, set()).update(values)

    def finish(
        self, decision: Decision | None, *, reason: str = "INSUFFICIENT_EVIDENCE"
    ) -> dict[str, Any]:
        if decision is None:
            output = insufficient_evidence_output(self.case_id, reason=reason,
                                                  evidence_refs=self.evidence)
        else:
            output = {
                "schema_version": OUTPUT_SCHEMA_VERSION,
                "case_id": self.case_id,
                "assessment": {
                    "primary_issue": decision.issue,
                    "case_status": decision.status,
                    "confidence": decision.confidence,
                },
                "root_cause_analysis": {
                    "ranked_causes": [{"cause_code": decision.cause, "rank": 1}],
                    "responsible_parties": [
                        {"party_type": party_type, "party_id": party_id}
                        for party_type, party_id in decision.parties
                    ],
                },
                "evidence_refs": list(self.evidence)[:30],
                "data_conflicts": decision.conflicts,
                "financial_resolution": {
                    "currency": "BRL",
                    "recommended_refund_brl": float(decision.amount),
                    "refund_lines": [
                        {"reason_code": code, "amount_brl": float(amount), "entity_id": entity}
                        for code, amount, entity in decision.lines
                    ],
                },
                "resolution_actions": decision.actions,
            }
        output["affected_entities"] = {
            name: sorted(self.covered.get(name, ()))[:20]
            for name in ENTITY_GROUPS
        }
        if not self.verify(output):
            reason = "VERIFICATION_FAILED"
            output = insufficient_evidence_output(self.case_id, reason=reason,
                                                  evidence_refs=self.evidence)
            decision = None
        self.emit(
            "verification_completed", "verifier",
            decision_code="PASS" if decision is not None else reason,
            evidence_refs=output["evidence_refs"][:20],
        )
        return output

    def verify(self, output: dict[str, Any]) -> bool:
        assessment = output["assessment"]
        finance = output["financial_resolution"]
        status = assessment["case_status"]
        total = money(finance["recommended_refund_brl"])
        sum_lines = sum((money(line["amount_brl"]) for line in finance["refund_lines"]), Decimal(0))
        refs = output["evidence_refs"]
        return (
            total == sum_lines
            and (status != "no_action" or total == 0)
            and (status != "action_required" or bool(output["resolution_actions"]))
            and (assessment["primary_issue"] != "insufficient_evidence"
                 or (assessment["confidence"] <= 0.3 and total == 0))
            and 0 <= assessment["confidence"] <= 1
            and all(self.evidence.get(ref) == self.case_id for ref in refs)
            and all(set(ids) <= self.covered.get(group, set())
                    for group, ids in output["affected_entities"].items())
        )

    async def policy(self, topic: str) -> dict[str, Any]:
        return (await self.ask("policy-agent", [("get_policy", {"topic": topic})]))[0]

    async def items(self, order_id: str, *, lookup_sellers: bool = False) -> list[dict[str, Any]]:
        data, = await self.ask("order-agent", [("get_order_items", {"order_id": order_id})])
        items = data["items"]
        sellers = _ids(items, "seller_id")
        self.entities(item_ids=_ids(items, "item_id"), seller_ids=sellers)
        if lookup_sellers and sellers:
            await self.ask("order-agent", [("get_seller", {"seller_id": seller})
                                           for seller in sellers[:5]])
        return items


def _ids(rows: list[dict[str, Any]], key: str) -> list[str]:
    return list(dict.fromkeys(row[key] for row in rows if row.get(key)))


async def solve_case(
    case: dict[str, Any], gateway: ResilientGateway, trace: TraceWriter
) -> dict[str, Any]:
    investigation = Investigation(case["case_id"], gateway, trace)
    order_ids = list(dict.fromkeys(case["referenced_order_ids"]))
    if len(order_ids) != 1:
        return investigation.finish(None, reason="ORDER_REFERENCE_AMBIGUOUS")

    order_id = order_ids[0]
    by_order = {"order_id": order_id}
    order, = await investigation.ask("order-agent", [("get_order", by_order)])
    if not order.get("found", True):
        return investigation.finish(None, reason="ORDER_NOT_FOUND")
    if case.get("customer_id") and order.get("customer_id") != case["customer_id"]:
        return investigation.finish(None, reason="ORDER_CUSTOMER_MISMATCH")
    investigation.entities(order_ids=[order["order_id"]])

    intake = classify_intake(case["customer_message"])
    if intake == "refund":
        refund_data, = await investigation.ask("refund-agent", [("get_refunds", by_order)])
        if refund_data["refunds"]:
            investigation.entities(
                payment_references=_ids(refund_data["refunds"], "payment_reference")
            )
            policy = await investigation.policy("refund_sla")
            return investigation.finish(decide_refund(case, refund_data["refunds"], policy))

    if intake == "delivery":
        shipment, = await investigation.ask("shipment-agent", [("get_shipment", by_order)])
        if not shipment.get("found", True):
            return investigation.finish(None, reason="SHIPMENT_NOT_FOUND")
        investigation.entities(shipment_ids=_ids([shipment], "shipment_id"))
        items = await investigation.items(order_id)
        source_policy = {}
        order_date = order.get("order_delivered_customer_date") or order.get("delivered_at")
        if order_date and shipment.get("delivered_at") and order_date != shipment["delivered_at"]:
            source_policy = await investigation.policy("data_sources")
        policy = await investigation.policy("late_delivery")
        return investigation.finish(decide_delivery(order, shipment, items, policy, source_policy))

    payment_data, = await investigation.ask("payment-agent", [("get_payments", by_order)])
    payments = payment_data["payments"]
    investigation.entities(payment_references=_ids(payments, "payment_reference"))
    order_status = order.get("order_status")
    if order_status in {"canceled", "cancelled", "unavailable"}:
        items = await investigation.items(order_id, lookup_sellers=True) if (
            order_status == "unavailable"
        ) else []
        policy = await investigation.policy("refund")
        return investigation.finish(decide_payment(order, payments, items, policy))
    if intake == "cancel":
        return investigation.finish(unsupported("ORDER_STATUS_CONTRADICTS_CLAIM"))
    items = await investigation.items(order_id)
    policy = await investigation.policy("payments")
    return investigation.finish(decide_payment(order, payments, items, policy))
