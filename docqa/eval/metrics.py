"""Metric definitions from EXPERIMENTS.md. A proportion is never reported without n."""

from __future__ import annotations

import math
import statistics


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (centre - margin) / denom), min(1.0, (centre + margin) / denom))


def hit_at_k(gold: list[tuple[str, int]], retrieved: list[tuple[str, int]], k: int) -> bool:
    return any(pair in set(gold) for pair in retrieved[:k])


def mrr_at_k(gold: list[tuple[str, int]], retrieved: list[tuple[str, int]], k: int) -> float:
    wanted = set(gold)
    for rank, pair in enumerate(retrieved[:k], start=1):
        if pair in wanted:
            return 1.0 / rank
    return 0.0


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[index]


def summarise(records: list[dict], k: int) -> dict:
    """records each hold `gold` (doc, page) pairs plus `retrieved` and `latency_ms`."""
    n = len(records)

    def rate(cut: int) -> tuple[int, float, list[float]]:
        count = sum(1 for r in records if hit_at_k(r["gold"], r["retrieved"], cut))
        low, high = wilson(count, n)
        return count, (count / n if n else 0.0), [round(low, 4), round(high, 4)]

    latencies = [r["latency_ms"] for r in records]
    mrr = statistics.mean([mrr_at_k(r["gold"], r["retrieved"], 10) for r in records]) if n else 0.0
    c5, h5, ci5 = rate(5)
    ck, hk, cik = rate(k)
    return {
        "n": n,
        "hit@5": round(h5, 4),
        "hit@5_ci": ci5,
        "hit@5_count": c5,
        f"hit@{k}": round(hk, 4),
        f"hit@{k}_ci": cik,
        f"hit@{k}_count": ck,
        "mrr@10": round(mrr, 4),
        "p50_latency_ms": round(percentile(latencies, 0.50), 1),
        "p95_latency_ms": round(percentile(latencies, 0.95), 1),
    }
