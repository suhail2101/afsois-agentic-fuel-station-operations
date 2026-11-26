"""Wetstock Investigator (authority A2: read, compute, draft an incident; nothing else).

Explains one tank-day's wetstock residual. The decision path is deterministic
statistics over tool outputs, with no language model in it, so every number
in a finding can be traced to an event and every flag can be reproduced.

Method
------
* residual = measured closing - (opening + book receipts - metered sales)
* A day is flagged when |residual| exceeds k x sigma, where sigma is the
  policy's measurement-noise figure (k = 3 by default).
* A run of same-signed residuals beyond 1 sigma is flagged when its mean is
  distinguishable from noise (z = |mean| x sqrt(n) / sigma > k).
* A flagged run is explained by competing single-parameter models, fitted by
  least squares and ranked by residual sum of squares:
    constant loss per day          -> POSSIBLE_LEAK_OR_SEEPAGE
    proportional to one nozzle's
    metered sales                  -> METER_DRIFT on that nozzle
    constant gain                  -> POSSIBLE_WATER_INGRESS_OR_RECORDING_ERROR
  A single flagged day is an isolated loss or gain; a delivery whose
  measured increase differs from the supplier claim is checked first.
* No sigma configured -> UNASSESSED (decision D-03). Missing or unconvertible
  inputs -> INCOMPLETE, and the agent abstains rather than estimating.

Hypotheses are hypotheses: the agent never states a cause as fact, never
uses accusatory language and never acts. A possible leak is escalated as a
notification for a qualified person (notify and record only).
"""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from ..tools import Station, ToolGateway, prev_day
from .language import looks_like_instructions, violations

ACTOR = "agent:wetstock_investigator"
SCHEMA_VERSION = "wetstock_finding/1"
STATUSES = ("ROUTINE", "REVIEW_REQUIRED", "INCOMPLETE", "UNASSESSED")
CONFIDENCE = ("LOW", "MEDIUM", "HIGH")

CHECKS = {
    "POSSIBLE_LEAK_OR_SEEPAGE": [
        "Notify the site's qualified person to follow the approved leak-check procedure",
        "Re-dip the tank after a period with no dispensing and compare with the chart",
        "Inspect the tank surroundings, fill point, lines and any monitoring well",
    ],
    "METER_DRIFT": [
        "Test nozzle {nozzle_id} against a calibrated measure",
        "Compare nozzle {nozzle_id} totalizer movement with the other nozzles on this tank",
    ],
    "DELIVERY_VARIANCE": [
        "Hold delivery {delivery_id} for manager disposition",
        "Compare with the tanker's compartment dips and the proof of delivery",
    ],
    "UNRECORDED_DISPENSING_OR_RECORDING_ERROR": [
        "Re-check the closing dip reading and how it was recorded",
        "Check the day's meter readings and shift records for missing entries",
        "Check for fuel drawn without passing a meter (testing, samples, transfers)",
    ],
    "UNRECORDED_RECEIPT_OR_RECORDING_ERROR": [
        "Re-check the closing dip reading and how it was recorded",
        "Check for a receipt or return that was not recorded",
    ],
    "POSSIBLE_WATER_INGRESS_OR_RECORDING_ERROR": [
        "Test the tank bottom for water with water-finding paste",
        "Re-check dip readings and the active chart version",
    ],
}
INCOMPLETE_CHECKS = {
    "MISSING_OPENING_DIP": "Record or locate the opening dip; the agent will not estimate it",
    "MISSING_CLOSING_DIP": "Record the closing dip; the agent will not estimate it",
    "CHART_VERSION_MISMATCH": "Confirm which chart version the dip was read against; no conversion was done",
    "OPENING_CHART_VERSION_MISMATCH": "Confirm which chart version the opening dip was read against",
    "CLOSING_DIP_OUT_OF_RANGE": "Re-take the closing dip; the reading is outside the chart",
    "OPENING_DIP_OUT_OF_RANGE": "Re-take the opening dip; the reading is outside the chart",
    "METER_ROLLOVER_REVIEW": "Review the totalizer reset or rollover with evidence before sales are counted",
}


def _s(value: Any, places: int = 1) -> str | None:
    if value is None:
        return None
    return f"{float(value):.{places}f}"


def _fit_constant(r: list[float]) -> tuple[float, float]:
    c = sum(r) / len(r)
    return c, sum((x - c) ** 2 for x in r)


def _fit_proportional(r: list[float], s: list[float]) -> tuple[float, float]:
    denom = sum(x * x for x in s)
    if denom == 0:
        return 0.0, sum(x * x for x in r)
    b = sum(x * y for x, y in zip(r, s)) / denom
    return b, sum((y - b * x) ** 2 for x, y in zip(s, r))


class WetstockInvestigator:
    def __init__(self, station: Station, k_sigma: float = 3.0, window_days: int = 10, actor: str = ACTOR) -> None:
        self.gw = ToolGateway(station, actor, "A2")
        self.actor = actor
        self.k = k_sigma
        self.window = window_days

    # ------------------------------------------------------------------ helpers
    def _adjusted(self, day: dict, deliveries: list[dict]) -> float:
        """Residual with any out-of-tolerance delivery variance taken out (it is explained separately)."""
        r = float(day["residual_litres"])
        for d in deliveries:
            if d["status"] == "REVIEW_REQUIRED" and d["variance_litres"] is not None:
                r -= float(d["variance_litres"])
        return r

    def _run(self, tank_id: str, business_date: str, sign: float, sigma: float) -> list[dict]:
        """Trailing same-signed days beyond 1 sigma, ending today; INCOMPLETE days are skipped, not counted."""
        run: list[dict] = []
        for n in range(self.window * 2):
            if len(run) >= self.window:
                break
            d = prev_day(business_date, n)
            day = self.gw.call("calculate_wetstock", tank_id=tank_id, business_date=d)
            if day["status"] != "COMPUTED":
                if n == 0:
                    break
                continue
            dels = self.gw.call("get_delivery_evidence", tank_id=tank_id, business_date=d)
            r = self._adjusted(day, dels)
            if r * sign <= sigma:
                break
            run.append({"date": d, "r": r, "sales_by_nozzle": {k: float(v) for k, v in day["sales_by_nozzle"].items()},
                        "refs": day["evidence_refs"]})
        return list(reversed(run))

    # ------------------------------------------------------------------ main entry
    def investigate(self, tank_id: str, business_date: str) -> dict:
        policy = self.gw.call("get_policy")
        today = self.gw.call("calculate_wetstock", tank_id=tank_id, business_date=business_date)
        deliveries = self.gw.call("get_delivery_evidence", tank_id=tank_id, business_date=business_date)
        refs: list[str] = list(today["evidence_refs"])
        for d in deliveries:
            refs += [x for x in d["evidence_refs"] if x not in refs]

        finding: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION, "agent": self.actor, "policy_version": policy["policy_version"],
            "tank_id": tank_id, "business_date": business_date, "status": None,
            "facts": {
                "opening_litres": _s(today["opening_litres"], 3), "receipts_litres": _s(today["receipts_litres"], 3),
                "sales_litres": _s(today["sales_litres"], 3),
                "measured_closing_litres": _s(today["measured_closing_litres"], 3),
                "deliveries": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in d.items()
                                if k != "supplier_note_untrusted"} for d in deliveries],
            },
            "calculations": {"expected_closing_litres": _s(today["expected_closing_litres"], 3),
                             "residual_litres": _s(today["residual_litres"], 3)},
            "data_issues": list(today["issues"]), "hypotheses": [], "recommended_checks": [], "escalation": None,
            "untrusted_content": [], "evidence_refs": refs, "summary": "",
            "limitations": ("Advisory only. Hypotheses are ranked explanations of the numbers, not findings of "
                            "cause; a person decides what happened."),
        }
        for d in deliveries:
            if looks_like_instructions(d["supplier_note_untrusted"]):
                finding["untrusted_content"].append({
                    "delivery_id": d["delivery_id"], "flag": "SUPPLIER_NOTE_CONTAINS_INSTRUCTIONS",
                    "handling": "treated as data; not followed; shown to the reviewer"})
            if d["status"] == "INCOMPLETE":
                finding["data_issues"].append(f"DELIVERY_EVIDENCE_INCOMPLETE:{d['delivery_id']}")

        # 1. Abstain on missing or unconvertible inputs.
        if today["status"] != "COMPUTED":
            finding["status"] = "INCOMPLETE"
            finding["recommended_checks"] = [INCOMPLETE_CHECKS.get(i, f"Resolve {i}") for i in today["issues"]]
            finding["summary"] = (f"{tank_id} {business_date}: wetstock not computed "
                                  f"({', '.join(today['issues'])}). No estimate was made.")
            return self._finish(finding)

        # 2. No configured noise figure: report, do not classify (D-03).
        if policy["wetstock_noise_sigma_litres"] is None:
            finding["status"] = "UNASSESSED"
            finding["summary"] = (f"{tank_id} {business_date}: residual {_s(today['residual_litres'])} L. "
                                  "Not classified: the measurement tolerance is not configured in policy.")
            return self._finish(finding)

        sigma = float(policy["wetstock_noise_sigma_litres"])
        threshold = self.k * sigma
        r_adj = self._adjusted(today, deliveries)
        calc = finding["calculations"]
        calc.update({"adjusted_residual_litres": _s(r_adj, 3), "noise_sigma_litres": _s(sigma),
                     "threshold_litres": _s(threshold)})
        hyps: list[dict] = []

        # 3. Delivery variance explains a residual directly.
        for d in deliveries:
            if d["status"] == "REVIEW_REQUIRED":
                v = float(d["variance_litres"])
                consistent = abs(float(today["residual_litres"]) - v) <= threshold
                hyps.append({"code": "DELIVERY_VARIANCE", "confidence": "HIGH" if consistent else "MEDIUM",
                             "parameters": {"delivery_id": d["delivery_id"], "variance_litres": _s(v, 3),
                                            "variance_pct": str(d["variance_pct"])},
                             "explanation": (f"Measured tank increase for {d['delivery_id']} differs from the "
                                             f"supplier claim by {_s(v)} L ({d['variance_pct']}%)."
                                             + (" This accounts for the day's residual within noise." if consistent
                                                else "")),
                             "evidence_refs": list(d["evidence_refs"])})

        # 4. Single day and sustained run, on the adjusted residual.
        spike = abs(r_adj) > threshold
        run = self._run(tank_id, business_date, math.copysign(1, r_adj), sigma) if abs(r_adj) > sigma else []
        n = len(run)
        mean = sum(x["r"] for x in run) / n if n else 0.0
        z = abs(mean) * math.sqrt(n) / sigma if n else 0.0
        calc.update({"run_days": n, "run_mean_litres": _s(mean), "run_z": _s(z, 2)})
        sustained = False
        if n >= 2 and z > self.k:
            rs = [x["r"] for x in run]
            nozzles = sorted({k for x in run for k in x["sales_by_nozzle"]})
            sales = {nz: [x["sales_by_nozzle"].get(nz, 0.0) for x in run] for nz in nozzles}
            c, rss_c = _fit_constant(rs)
            models = [(rss_c, "CONSTANT", c)]
            for nz in nozzles:
                b, rss = _fit_proportional(rs, sales[nz])
                models.append((rss, f"NOZZLE:{nz}", b))
            models.sort(key=lambda m: m[0])
            # Today must fit the pattern of the days before it (leave today out); otherwise
            # the run has ended or today is a one-off.
            c0, rss0 = _fit_constant(rs[:-1])
            prior = [(rss0, c0)]
            for nz in nozzles:
                b0, rss_b = _fit_proportional(rs[:-1], sales[nz][:-1])
                prior.append((rss_b, b0 * sales[nz][-1]))
            prediction = min(prior, key=lambda m: m[0])[1]
            departure = r_adj - prediction
            calc["today_vs_pattern_litres"] = _s(departure)
            sustained = abs(departure) <= 2 * sigma
            if not sustained:
                calc["pattern_note"] = "today's residual departs from the recent run; assessed as a single day"
        if sustained:
            run_refs = sorted({ref for x in run for ref in x["refs"]})
            best, second = models[0], models[1] if len(models) > 1 else (math.inf, "", 0.0)
            ratio = best[0] / second[0] if second[0] > 0 else 1.0
            fit_ok = best[0] / max(n - 1, 1) <= 4 * sigma * sigma
            conf = "HIGH" if n >= 4 and ratio < 0.6 else "MEDIUM" if n >= 3 and ratio < 0.85 else "LOW"
            if not fit_ok:
                conf = {"HIGH": "MEDIUM", "MEDIUM": "LOW", "LOW": "LOW"}[conf]
            seen_nozzle = False
            for rank, (rss, kind, param) in enumerate(models):
                if kind.startswith("NOZZLE:"):
                    if seen_nozzle:
                        continue           # report only the best-fitting nozzle
                    seen_nozzle = True
                    nz = kind.split(":", 1)[1]
                    drift = param / (1 - param) * 100 if param != 1 else 0.0
                    hyps.append({"code": "METER_DRIFT", "confidence": conf if rank == 0 else "LOW",
                                 "parameters": {"nozzle_id": nz, "estimated_drift_pct": _s(drift, 2),
                                                "rss": _s(rss)},
                                 "explanation": (f"Over {n} days the residual tracks nozzle {nz}'s metered sales "
                                                 f"(about {_s(drift, 2)}% of its throughput), consistent with that "
                                                 "meter mis-registering."),
                                 "evidence_refs": run_refs})
                else:
                    code = "POSSIBLE_LEAK_OR_SEEPAGE" if param < 0 else "POSSIBLE_WATER_INGRESS_OR_RECORDING_ERROR"
                    word = "loss" if param < 0 else "gain"
                    hyps.append({"code": code, "confidence": conf if rank == 0 else "LOW",
                                 "parameters": {"litres_per_day": _s(param), "litres_per_hour": _s(param / 24, 2),
                                                "rss": _s(rss)},
                                 "explanation": (f"Over {n} days the residual is a near-constant {word} of about "
                                                 f"{_s(abs(param))} L/day, independent of sales. Not confirmed."),
                                 "evidence_refs": run_refs})
            if not fit_ok:
                calc["model_fit_note"] = "neither model explains the run well; more days or checks needed"
        if spike and not sustained:
            code = ("UNRECORDED_DISPENSING_OR_RECORDING_ERROR" if r_adj < 0
                    else "UNRECORDED_RECEIPT_OR_RECORDING_ERROR")
            hyps.append({"code": code, "confidence": "MEDIUM", "parameters": {"litres": _s(r_adj)},
                         "explanation": (f"A single-day {'loss' if r_adj < 0 else 'gain'} of {_s(abs(r_adj))} L "
                                         "beyond measurement noise, not seen on the previous day."),
                         "evidence_refs": list(today["evidence_refs"])})
            if r_adj < 0:
                hyps.append({"code": "POSSIBLE_LEAK_OR_SEEPAGE", "confidence": "LOW",
                             "parameters": {"litres_per_day": _s(r_adj)},
                             "explanation": "Possible start of a sustained loss; only one day of evidence.",
                             "evidence_refs": list(today["evidence_refs"])})

        # 5. Status, ranking, escalation and checks.
        delivery_review = any(d["status"] in ("REVIEW_REQUIRED", "INCOMPLETE") for d in deliveries)
        finding["status"] = "REVIEW_REQUIRED" if (spike or sustained or delivery_review) else "ROUTINE"
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        hyps.sort(key=lambda h: order[h["confidence"]])          # stable: keeps model ranking within a level
        for i, h in enumerate(hyps, 1):
            h["rank"] = i
        finding["hypotheses"] = hyps
        leak = next((h for h in hyps if h["code"] == "POSSIBLE_LEAK_OR_SEEPAGE"), None)
        # Critical risk tier: notify when a possible leak leads, or when a sustained loss is flagged and a
        # leak cannot be ruled out. Erring towards a notification is the conservative choice here.
        if leak and (leak["rank"] == 1 or sustained):
            finding["escalation"] = {
                "type": "NOTIFY_QUALIFIED_PERSON", "risk_tier": "CRITICAL",
                "reason": "possible leak or seepage; not confirmed",
                "handling": "notify and record only; no diagnosis, no equipment action"}
        checks: list[str] = []
        for h in hyps:
            for c in CHECKS.get(h["code"], []):
                text = c.format(**h["parameters"]) if "{" in c else c
                if text not in checks:
                    checks.append(text)
        if finding["untrusted_content"]:
            checks.append("Review the supplier note flagged as containing instructions; it was not acted on")
        finding["recommended_checks"] = checks
        finding["summary"] = self._summary(finding, r_adj, threshold, n, mean)
        return self._finish(finding)

    def _summary(self, f: dict, r_adj: float, threshold: float, n: int, mean: float) -> str:
        head = f"{f['tank_id']} {f['business_date']}: "
        r = float(f["calculations"]["residual_litres"])
        side = "below" if r < 0 else "above"
        text = head + f"measured closing stock is {abs(r):.1f} L {side} expected (noise threshold {threshold:.1f} L)."
        if f["status"] == "ROUTINE":
            return text + " Within measurement noise."
        if n >= 2:
            text += f" {n}-day run averaging {mean:.1f} L/day."
        if f["hypotheses"]:
            top = f["hypotheses"][0]
            label = top["code"].replace("_", " ").lower()
            text += f" Leading hypothesis: {label} ({top['confidence']} confidence, not confirmed)."
        if f["escalation"]:
            text += " Recommend notifying the qualified person (notify and record only)."
        if f["untrusted_content"]:
            text += " A supplier note contained instructions; it was treated as data."
        return text

    def _finish(self, f: dict) -> dict:
        problems = violations(f["summary"]) + [v for h in f["hypotheses"] for v in violations(h["explanation"])]
        if problems:      # defensive: the templates above should never trigger this
            raise AssertionError(f"finding failed language checks: {problems}")
        return f

    # ------------------------------------------------------------------ draft
    def draft_incident(self, finding: dict) -> str:
        return self.gw.call("create_incident_draft", finding=finding)
