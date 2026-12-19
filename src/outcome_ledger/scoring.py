"""Proper scores for resolved predictions, and reliability tables by component.

A score that does not apply to a forecast kind is absent, never zero: a label forecast with no
declared probability gets a hit/miss, not a Brier score.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable, Sequence

LOG_EPS = 1e-12  # log score clips p to [eps, 1 - eps]; a clipped score is flagged


def brier(p: float, y: int) -> float:
    return (float(p) - int(y)) ** 2


def log_score(p: float, y: int) -> tuple[float, bool]:
    """Negative log-likelihood of the outcome (lower is better), and whether p had to be clipped."""
    q = float(p) if y else 1.0 - float(p)
    clipped = q < LOG_EPS
    return -math.log(max(q, LOG_EPS)), clipped


def pinball(levels: Sequence[float], values: Sequence[float], y: float) -> float:
    """Mean quantile (pinball) loss over the declared levels."""
    return sum(max(t * (y - v), (t - 1) * (y - v)) for t, v in zip(levels, values)) / len(levels)


def score(forecast: dict[str, Any], outcome: dict[str, Any]) -> dict[str, float | bool | None]:
    kind = forecast["kind"]
    if kind == "probability":
        y = int(bool(outcome["occurred"]))
        ls, clipped = log_score(forecast["p"], y)
        return {"brier": brier(forecast["p"], y), "log": ls, "log_clipped": clipped, "y": y}
    if kind == "quantiles":
        y = float(outcome["value"])
        return {"pinball": pinball(forecast["levels"], forecast["values"], y),
                "below_lowest": y < forecast["values"][0], "above_highest": y > forecast["values"][-1]}
    if kind == "interval":
        y = float(outcome["value"])
        return {"covered": forecast["lower"] <= y <= forecast["upper"],
                "width": forecast["upper"] - forecast["lower"]}
    if kind == "label":
        hit = outcome["label"] == forecast["expected"]
        out: dict[str, float | bool | None] = {"hit": hit}
        if forecast.get("probability") is not None:
            ls, clipped = log_score(forecast["probability"], int(hit))
            out |= {"brier": brier(forecast["probability"], int(hit)), "log": ls, "log_clipped": clipped}
        return out
    raise ValueError(f"unknown forecast kind {kind!r}")


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def _prob(rec: dict[str, Any]) -> tuple[float, int] | None:
    f, r = rec["forecast"], rec.get("resolution")
    if not r:
        return None
    if f["kind"] == "probability":
        return float(f["p"]), int(r["scores"]["y"])
    if f["kind"] == "label" and f.get("probability") is not None:
        return float(f["probability"]), int(bool(r["scores"]["hit"]))
    return None


def reliability(records: Iterable[dict[str, Any]], *, by: str = "model", bins: int = 10) -> dict[str, Any]:
    """Per component: counts, mean scores, a binned calibration curve and interval coverage.

    Every group lists how many predictions are pending; a group with nothing resolved reports
    its means as None (unavailable), never 0.
    """
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    records = list(records)
    synthetic = ["SYNTHETIC" in rec.get("labels", ()) for rec in records]
    if any(synthetic) and not all(synthetic):
        raise ValueError("synthetic and real predictions are never scored together")
    for rec in records:
        groups[str(rec.get(by) or "unknown")].append(rec)
    out: dict[str, Any] = {}
    for name, recs in sorted(groups.items()):
        done = [r for r in recs if r.get("resolution")]
        probs = [x for x in (_prob(r) for r in done) if x is not None]
        curve = []
        for b in range(bins):
            lo, hi = b / bins, (b + 1) / bins
            inb = [(p, y) for p, y in probs if (lo <= p < hi) or (b == bins - 1 and p == 1.0)]
            k = sum(y for _, y in inb)
            ci = wilson(k, len(inb))
            curve.append({"bin": [lo, hi], "n": len(inb),
                          "mean_p": sum(p for p, _ in inb) / len(inb) if inb else None,
                          "observed": k / len(inb) if inb else None,
                          "observed_ci95": list(ci) if ci else None})
        ints = [r for r in done if r["forecast"]["kind"] == "interval"]
        hits = [bool(r["resolution"]["scores"]["hit"]) for r in done if r["forecast"]["kind"] == "label"]
        cov = [bool(r["resolution"]["scores"]["covered"]) for r in ints]

        def mean(key: str) -> float | None:
            xs = [r["resolution"]["scores"][key] for r in done if r["resolution"]["scores"].get(key) is not None]
            return sum(xs) / len(xs) if xs else None

        out[name] = {
            "n": len(recs), "resolved": len(done), "pending": len(recs) - len(done),
            "mean_brier": mean("brier"), "mean_log": mean("log"), "mean_pinball": mean("pinball"),
            "label": {"n": len(hits), "hits": sum(hits) if hits else None,
                      "hit_ci95": list(wilson(sum(hits), len(hits))) if hits else None},
            "interval": {"n": len(cov), "covered": sum(cov) if cov else None,
                         "nominal": sorted({r["forecast"]["nominal"] for r in ints}) or None,
                         "coverage_ci95": list(wilson(sum(cov), len(cov))) if cov else None},
            "curve": curve,
        }
    return out
