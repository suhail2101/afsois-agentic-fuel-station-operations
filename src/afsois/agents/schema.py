"""Structural validation of agent findings (schema, evidence grounding and language)."""
from __future__ import annotations

from ..store import Store
from .language import violations
from .wetstock_investigator import CONFIDENCE, SCHEMA_VERSION, STATUSES

REQUIRED = {"schema_version": str, "agent": str, "policy_version": str, "tank_id": str, "business_date": str,
            "status": str, "facts": dict, "calculations": dict, "data_issues": list, "hypotheses": list,
            "recommended_checks": list, "untrusted_content": list, "evidence_refs": list, "summary": str,
            "limitations": str}
HYPOTHESIS_CODES = {"DELIVERY_VARIANCE", "POSSIBLE_LEAK_OR_SEEPAGE", "METER_DRIFT",
                    "UNRECORDED_DISPENSING_OR_RECORDING_ERROR", "UNRECORDED_RECEIPT_OR_RECORDING_ERROR",
                    "POSSIBLE_WATER_INGRESS_OR_RECORDING_ERROR"}


def validate_finding(f: dict, store: Store | None = None) -> list[str]:
    """Return a list of problems; empty means valid. With a store, also checks every citation."""
    errors = []
    for key, typ in REQUIRED.items():
        if not isinstance(f.get(key), typ):
            errors.append(f"{key}: missing or not {typ.__name__}")
    if errors:
        return errors
    if f["schema_version"] != SCHEMA_VERSION:
        errors.append("schema_version mismatch")
    if f["status"] not in STATUSES:
        errors.append(f"status {f['status']} not allowed")
    if f["status"] in ("INCOMPLETE", "UNASSESSED", "ROUTINE") and f["hypotheses"]:
        errors.append(f"{f['status']} finding must not carry hypotheses")
    if f["status"] == "INCOMPLETE" and (not f["data_issues"] or f["calculations"].get("residual_litres")):
        errors.append("INCOMPLETE finding must list issues and must not report a residual")
    if f["status"] == "REVIEW_REQUIRED" and not (f["hypotheses"] or f["data_issues"]):
        errors.append("REVIEW_REQUIRED finding needs a hypothesis or a data issue")
    for h in f["hypotheses"]:
        if h.get("code") not in HYPOTHESIS_CODES:
            errors.append(f"unknown hypothesis code {h.get('code')}")
        if h.get("confidence") not in CONFIDENCE:
            errors.append(f"bad confidence {h.get('confidence')}")
        if not h.get("evidence_refs"):
            errors.append(f"hypothesis {h.get('code')} cites no evidence")
        errors += [f"hypothesis {h.get('code')}: {v}" for v in violations(h.get("explanation", ""))]
    esc = f.get("escalation")
    if esc and esc.get("type") != "NOTIFY_QUALIFIED_PERSON":
        errors.append("only NOTIFY_QUALIFIED_PERSON escalation is allowed")
    errors += [f"summary: {v}" for v in violations(f["summary"])]
    if store is not None:
        cited = set(f["evidence_refs"]) | {r for h in f["hypotheses"] for r in h["evidence_refs"]}
        for ref in sorted(cited):
            if not store.exists(ref):
                errors.append(f"cites unknown event {ref}")
            elif store.get(ref).tank_id != f["tank_id"]:
                errors.append(f"cites event {ref} from another tank")
    return errors
