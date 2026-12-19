"""Check a sentence about D0.5 against the frozen record.

Each rule is a wording pattern and the record value that contradicts or qualifies it. The linter
reads words, not meaning: no finding means no known misstatement was recognised, never that the
sentence is true.
"""

from __future__ import annotations

import re
from typing import Any

# A negation shortly before the phrase ("does not prove") turns the rule off.
_NEGATED = re.compile(r"\b(?:not?|never|cannot|without|neither|nor|isn't|doesn't|don't|didn't|can't|no evidence)\b[^.;!?]{0,40}$", re.I)
# These words contain a negation but deny nothing.
_EMPHASIS = re.compile(r"\b(?:no|without) (?:\w+ )?(?:doubt|question)\b|\bnot only\b", re.I)

_IN = r"(?:\bIndia|Nifty|IIMA)"
_WIN = r"(?:beat|beats|beating|outperform\w*|better than|wins? (?:over|against))"


def _rules(view: dict[str, Any]) -> list[dict[str, Any]]:
    series = view["scoreboard"]["series"]
    near = view["near_threshold"]["series"]
    flags = view["claim_flags"]
    us, ind = series["us_market"], series["in_market"]
    return [
        {"id": "india_beats", "level": "CONTRADICTED", "pattern": rf"{_IN}[^.;!?]*\b{_WIN}|\b{_WIN}[^.;!?]*\b(?:in|on|for) {_IN}",
         "when": ind["label"] != "BEATS_PERSISTENCE", "pointer": "/scoreboard/series/in_market/label",
         "record": ind["label"], "say": "On the India series no model showed evidence beyond persistence."},
        {"id": "general_claim", "level": "CONTRADICTED", "pattern": r"\b(?:in (?:all|every|both|any|most) (?:\w+ )?(?:markets?|series)|across (?:all |both )?markets|universal\w*|in general|generali[sz]es?)\b",
         "when": view["scoreboard"]["general"] != "GENERAL", "pointer": "/scoreboard/general",
         "record": view["scoreboard"]["general"], "say": "The result is series-specific."},
        {"id": "confirmatory", "level": "CONTRADICTED", "pattern": r"\b(?:prov(?:e[sdn]?|ing)|proof|confirm(?:s|ed|atory)?|definitive\w*|conclusive\w*|establish(?:es|ed))\b",
         "when": view["status"]["label"] == "EXPLORATORY", "pointer": "/status/label",
         "record": view["status"]["label"], "say": "D0.5 is exploratory."},
        {"id": "causal", "level": "CONTRADICTED", "pattern": r"\b(?:caus(?:e[sd]?|al\w*|ing)|drives?|because of)\b",
         "when": not flags["causal_identification"], "pointer": "/claim_flags/causal_identification",
         "record": False, "say": "D0.5 identifies no cause."},
        {"id": "profit", "level": "CONTRADICTED", "pattern": r"\b(?:profit\w*|alpha|makes? money|tradable|tradeable|trading edge|returns? of|sharpe)\b",
         "when": not flags["economic_utility"], "pointer": "/claim_flags/economic_utility",
         "record": False, "say": "D0.5 tested variance forecasts, not trading."},
        {"id": "predicts_prices", "level": "CONTRADICTED", "pattern": r"\b(?:predict\w*|forecast\w*) (?:\w+ ){0,3}(?:prices?|returns|direction|the (?:stock )?market|stocks)\b",
         "when": not flags["predictive_validity"], "pointer": "/claim_flags/predictive_validity",
         "record": False, "say": "The target is variance over the next sessions, not prices or returns."},
        {"id": "etf_level", "level": "CONTRADICTED", "pattern": r"\b(?:SPY|Nifty 50 ETF|the ETF)\b[^.;!?]*\b" + _WIN + rf"|\b{_WIN}[^.;!?]*\b(?:SPY|ETF)\b",
         "when": not flags["etf_level_claim"], "pointer": "/claim_flags/etf_level_claim",
         "record": False, "say": "The published series is a market factor, not an ETF."},
        {"id": "strength", "level": "CONTRADICTED", "pattern": r"\b(?:strong(?:ly)?|robust(?:ly)?|clear(?:ly)?|highly significant|decisive(?:ly)?|overwhelming\w*)\b",
         "when": near["us_market"]["near"], "pointer": "/near_threshold/series/us_market/near",
         "record": True, "say": f"The US Holm SPA p-value is {us['spa_p_holm']}, near the 0.05 threshold."},
        {"id": "replicated", "level": "CONTRADICTED", "pattern": r"\breplicat(?:ed|es|ing)\b",
         "when": view["local_only_replication"]["series"]["us_market"] == "DISAGREE",
         "pointer": "/local_only_replication/series/us_market", "record": "DISAGREE",
         "say": "The US label disagreed with its local-only replication."},
        {"id": "us_unqualified", "level": "NEEDS_CONTEXT", "pattern": rf"\b{_WIN}\b",
         "when": us["label"] == "BEATS_PERSISTENCE", "pointer": "/scoreboard/series/us_market/spa_p_holm",
         "record": us["spa_p_holm"], "unless": ("exploratory", "0.0498|near[- ]threshold|near the"),
         "say": "Add that it is exploratory and near the threshold."},
    ]


def lint(text: str, view: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("text must be 1 to 4000 characters")
    out = []
    for rule in _rules(view):
        if not rule["when"]:
            continue
        for m in re.finditer(rule["pattern"], text, re.I):
            before = _EMPHASIS.sub(" ", text[:m.start()])
            if _NEGATED.search(before) or _NEGATED.search(m.group(0)[:-1] if " " in m.group(0) else ""):
                continue
            if all(re.search(u, text, re.I) for u in rule.get("unless", ())) and "unless" in rule:
                break
            out.append({"rule": rule["id"], "level": rule["level"], "words": m.group(0), "at": [m.start(), m.end()],
                        "record": rule["record"], "pointer": rule["pointer"], "say": rule["say"]})
            break
    levels = {f["level"] for f in out}
    verdict = "CONTRADICTED" if "CONTRADICTED" in levels else "NEEDS_CONTEXT" if out else "NO_FINDING"
    return {"verdict": verdict, "findings": out,
            "note": "Word patterns only. NO_FINDING means no known misstatement was recognised, not that the sentence is true."}
