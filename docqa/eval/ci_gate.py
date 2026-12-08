"""CI regression gate.

Compares the latest answer run against runs/baseline/ and fails if key metrics
drop by more than the Wilson interval margin from the baseline sample.

Exit codes:
  0 = all gates pass
  1 = a gate failed (metrics regressed)
  2 = no new run to compare (run the answer eval first)
  3 = baseline missing (run `python -m docqa.eval.ci_gate --bootstrap`)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs"
BASELINE = ROOT / "runs" / "baseline"


def _latest_answer_run() -> tuple[str, dict] | None:
    candidates = []
    for path in RUNS.glob("*/metrics.json"):
        # "baseline" sorts after every dated run and would otherwise be picked as
        # the latest run, making the gate compare the baseline with itself.
        if path.parent.name == BASELINE.name:
            continue
        metrics = json.loads(path.read_text(encoding="utf-8"))
        if metrics.get("kind") == "answers":
            candidates.append((path.parent.name, metrics))
    if not candidates:
        return None
    run_id, metrics = max(candidates)
    return run_id, metrics


def _wilson(n_pos: int, n_total: int) -> tuple[float, float]:
    if n_total == 0:
        return (0.0, 1.0)
    import math
    z = 1.96
    p = n_pos / n_total
    denom = 1 + z**2 / n_total
    centre = (p + z**2 / (2 * n_total)) / denom
    half = z * math.sqrt(p * (1 - p) / n_total + z**2 / (4 * n_total**2)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _regressed(baseline_m: dict, current_m: dict, key: str, n_key: str) -> bool:
    """True if current's lower bound < baseline's lower bound - half_width."""
    b_val = baseline_m.get(key)
    c_val = current_m.get(key)
    if b_val is None or c_val is None:
        return False
    b_n = baseline_m.get(n_key, 0)
    c_n = current_m.get(n_key, 0)
    if b_n == 0 or c_n == 0:
        return False
    # Wilson interval half-width for baseline
    b_low, b_high = _wilson(int(b_val * b_n), b_n)
    b_half = (b_high - b_low) / 2
    c_low, _ = _wilson(int(c_val * c_n), c_n)
    return c_low < b_low - b_half


def main() -> int:
    parser = argparse.ArgumentParser(description="CI regression gate for answer metrics")
    parser.add_argument("--bootstrap", action="store_true", help="create baseline from latest run")
    args = parser.parse_args()

    if args.bootstrap:
        latest = _latest_answer_run()
        if not latest:
            print("ERROR: no answer runs found", file=sys.stderr)
            return 2
        run_id, _ = latest
        import shutil
        # Copy beside the baseline first: a failed copy must not destroy the only
        # baseline the gate has.
        staging = BASELINE.with_name("baseline.tmp")
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(RUNS / run_id, staging)
        shutil.rmtree(BASELINE, ignore_errors=True)
        staging.rename(BASELINE)
        print(f"Bootstrapped baseline from {run_id}")
        return 0

    if not BASELINE.exists():
        print("ERROR: baseline not found. Run `python -m docqa.eval.ci_gate --bootstrap` first", file=sys.stderr)
        return 3

    baseline_m = json.loads((BASELINE / "metrics.json").read_text(encoding="utf-8"))
    latest = _latest_answer_run()
    if not latest:
        print("ERROR: no answer runs found", file=sys.stderr)
        return 2
    run_id, current_m = latest

    gates = [
        ("gold_retrieved_rate", "gold_retrieved_rate", "answerable_n"),
        ("citation_precision", "citation_precision", "citation_n"),
        ("refusal_accuracy", "refusal_accuracy", "unanswerable_n"),
    ]
    failed = []
    for name, key, n_key in gates:
        if _regressed(baseline_m, current_m, key, n_key):
            b = baseline_m.get(key, 0)
            c = current_m.get(key, 0)
            print(f"FAIL {name}: baseline={b:.3f} current={c:.3f}")
            failed.append(name)
        else:
            b = baseline_m.get(key, 0)
            c = current_m.get(key, 0)
            print(f"PASS {name}: baseline={b:.3f} current={c:.3f}")

    if failed:
        print(f"\nRegression gate FAILED on: {', '.join(failed)}")
        return 1
    print("\nAll gates passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())