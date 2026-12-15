"""Compare matched rounds under integer-millisecond deadlines."""

from __future__ import annotations

from collections import defaultdict
from itertools import groupby

from . import __version__
from .trace import digest, integer, validate


def quantize(scores: dict[int, int]) -> dict[int, int]:
    """Preview the SDK 11 normalize step, before any network-specific checks."""
    peak = max(scores.values(), default=0)
    if not peak:
        return {}
    return {uid: units for uid, score in scores.items() if (units := round(score / peak * 65535))}


def _leaders(scores: dict[int, int]) -> list[int]:
    peak = max(scores.values())
    return [uid for uid, score in scores.items() if score == peak] if peak else []


def _drift(reference, scores):
    """Return an exact numerator / denominator pair for total variation."""
    a, b = sum(reference.values()), sum(scores.values())
    if not a or not b:
        return None
    return sum(abs(reference[u] * b - scores[u] * a) for u in scores), 2 * a * b


def _passes(drift, same_lead, limit_bp):
    return bool(drift and same_lead and drift[0] * 10_000 <= limit_bp * drift[1])


def _points(attempts, cutoff):
    return [row["ppm"] if row["state"] == "ok" and row["us"] <= cutoff * 1000 else 0
            for row in attempts]


def _frame(by_uid, cutoff, reference, limit_bp):
    points = {u: _points(rows, cutoff) for u, rows in by_uid.items()}
    totals = {u: sum(series) for u, series in points.items()}
    leaders = _leaders(totals)
    n = len(next(iter(points.values())))
    stable = None
    if n > 1 and leaders:
        stable = sum(_leaders({u: totals[u] - values[i] for u, values in points.items()}) == leaders
                     for i in range(n))
    units = quantize(totals)
    drift = _drift(reference, totals)
    passed = _passes(drift, leaders == _leaders(reference), limit_bp)
    ranked = sorted(totals, key=lambda u: (-totals[u], u))
    ranks = {}
    rows = []
    for i, uid in enumerate(ranked, 1):
        value = totals[uid]
        on_time = sum(1 for a in by_uid[uid] if a["state"] == "ok" and a["us"] <= cutoff * 1000)
        rows.append(dict(uid=uid, rank=ranks.setdefault(value, i) if value else None,
                         score=value / (n * 1_000_000), on_time=on_time,
                         weight_u16=units.get(uid, 0),
                         share=value / sum(totals.values()) if units else None))
    return dict(ms=cutoff, leaders=leaders, stable_rounds=stable, passed=passed,
                drift=drift[0] / drift[1] if drift else None,
                on_time=sum(row["on_time"] for row in rows), miners=rows)


def _first_pass(by_uid, reference, budget_ms, limit_bp):
    # Every score is a step function. Inspect the left edge of every interval.
    events = []
    for uid, rows in by_uid.items():
        for row in rows:
            if row["state"] == "ok" and row["ppm"]:
                ms = max(1, (row["us"] + 999) // 1000)
                if ms <= budget_ms:
                    events.append((ms, uid, row["ppm"]))
    totals = dict.fromkeys(by_uid, 0)
    leaders = _leaders(reference)
    for ms, group in groupby(sorted(events), key=lambda event: event[0]):
        for _, uid, points in group:
            totals[uid] += points
        if _leaders(totals) == leaders and _passes(_drift(reference, totals), True, limit_bp):
            return ms
    return None


def analyze(trace: dict, *, baseline_ms: int, candidate_ms: int, limit_bp: int = 500) -> dict:
    """Evaluate an exact decision and a bounded set of inspection frames."""
    validate(trace)
    budget = trace["budget_ms"]
    integer(baseline_ms, "baseline_ms (within capture budget)", 1, budget)
    integer(candidate_ms, "candidate_ms (within capture budget)", 1, budget)
    integer(limit_bp, "limit_bp", 0, 10_000)
    columns = defaultdict(list)
    for batch in trace["rounds"]:
        for row in batch["attempts"]:
            columns[row["uid"]].append(row)
    columns = dict(sorted(columns.items()))
    reference = {u: sum(_points(rows, baseline_ms)) for u, rows in columns.items()}
    if not any(reference.values()):
        raise ValueError("no positive baseline reward; cannot define weight shares")
    first = _first_pass(columns, reference, budget, limit_bp)
    # Always include the exact CLI deadlines and earliest passing point.
    samples = {max(1, round(i * budget / 30)) for i in range(31)}
    samples.update([baseline_ms, candidate_ms, first])
    frames = [_frame(columns, ms, reference, limit_bp) for ms in sorted(samples)]
    baseline = next(f for f in frames if f["ms"] == baseline_ms)
    candidate = next(f for f in frames if f["ms"] == candidate_ms)
    cleared = candidate["passed"]
    return dict(schema="axon-replay/report-v1", version=__version__, input_sha256=digest(trace),
                source=trace["source"], netuid=trace["netuid"], mechid=trace["mechid"],
                capture_ms=budget, rounds=len(trace["rounds"]), attempts=sum(map(len, columns.values())),
                timeouts=sum(a["state"] == "timeout" for rows in columns.values() for a in rows),
                errors=sum(a["state"] == "error" for rows in columns.values() for a in rows),
                limit_bp=limit_bp, baseline_ms=baseline_ms, candidate_ms=candidate_ms,
                first_pass_ms=first, passed=cleared, frames=frames,
                baseline_leaders=baseline["leaders"], candidate_leaders=candidate["leaders"],
                drift=candidate["drift"])
