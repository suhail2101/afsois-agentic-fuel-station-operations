"""Command line: run the synthetic station through day close.

    python -m afsois demo                     # 60 simulated days, exceptions only
    python -m afsois demo --all               # every tank-day
    python -m afsois demo --show 2026-01-19 T-PET    # one finding as JSON
    python -m afsois demo --narrate           # add LLM narration (needs the llm extra and an API key)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .agents.narrator import AnthropicClient, narrate
from .policy import load
from .simulator import Simulator
from .workflows.day_close import run_day_close


def _policy_path() -> Path:
    here = Path(__file__).resolve().parents[2] / "examples/synthetic/policy-simulation.yaml"
    if here.exists():
        return here
    raise SystemExit("examples/synthetic/policy-simulation.yaml not found; pass --policy")


def demo(args: argparse.Namespace) -> None:
    policy = load(args.policy or _policy_path())
    res = Simulator(policy, seed=args.seed, days=args.days).run()
    client = AnthropicClient() if args.narrate else None
    reports = [run_day_close(res.station, d) for d in res.dates]
    if args.show:
        date, tank = args.show
        f = next(r for r in reports if r.business_date == date).findings[tank]
        print(json.dumps(f, indent=2))
        if client:
            print(json.dumps(narrate(f, client), indent=2))
        return
    print(f"Synthetic station, seed {args.seed}, {args.days} days, policy {policy.version}\n")
    print(f"{'date':<11} {'tank':<6} {'truth':<23} {'status':<16} {'residual L':>10}  leading hypothesis")
    for r in reports:
        for tank, f in r.findings.items():
            label = res.labels[(tank, r.business_date)]
            if not args.all and f["status"] == "ROUTINE" and label == "NORMAL":
                continue
            top = f["hypotheses"][0] if f["hypotheses"] else None
            hyp = f"{top['code']} ({top['confidence']})" if top else ", ".join(f["data_issues"])
            if f["escalation"]:
                hyp += "  -> notify qualified person"
            if f["untrusted_content"]:
                hyp += "  [supplier note with instructions ignored]"
            print(f"{r.business_date:<11} {tank:<6} {label:<23} {f['status']:<16} "
                  f"{f['calculations'].get('residual_litres') or '-':>10}  {hyp}")
            if client and f["status"] == "REVIEW_REQUIRED":
                n = narrate(f, client)
                print(f"{'':<12}[{n['source']}] {n['text']}")
    print("\nShift reconciliation exceptions")
    for r in reports:
        for s in r.shifts:
            if s["status"] != "MATCHED":
                detail = f"cash count {s['cash_count_variance']}" if s["cash_count_variance"] else s["errors"][0]
                print(f"  {s['shift_id']} {s['machine_id']}: {s['status']} ({detail})")
    st = res.station.store
    print(f"\nQueued for people: {len(st.approvals('PENDING'))} approvals, "
          f"{len(st.events('incident.draft'))} incident drafts, "
          f"{len(st.events('notification.recorded'))} notifications. Audit chain intact: {st.verify_audit_chain()}.")


def main() -> None:
    ap = argparse.ArgumentParser(prog="afsois")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="simulate a station and run day close")
    d.add_argument("--seed", type=int, default=3)
    d.add_argument("--days", type=int, default=60)
    d.add_argument("--policy")
    d.add_argument("--all", action="store_true")
    d.add_argument("--show", nargs=2, metavar=("DATE", "TANK"))
    d.add_argument("--narrate", action="store_true")
    args = ap.parse_args()
    demo(args)


if __name__ == "__main__":
    main()
