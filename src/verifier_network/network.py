"""Run every verifier on a claim and combine their grades without letting any be skipped.

The network looks the claim's ledger up in the harness's registry by ``scope``; a claim carries no
data of its own. N covers every related scope, and each of those searches must be closed, so it
cannot grow after the verdict.

Verdicts:
- REJECTED: any verifier failed.
- VERIFIED: every verifier was measured and passed.
- VERIFIED_PARTIAL: none failed; ``ledger_provenance`` and ``multiple_testing`` passed, and so did
  at least one other verifier that reads the ledger.
- INCOMPLETE: anything else.
Parameters, plausibility values and equation likelihoods are declared by the producer. Those
verifiers can reject a claim but never help lift it above INCOMPLETE.

A claim whose ``produced_by`` names a verifier is refused. That guard goes by name only; the real
separation is that verifiers never call the producer's code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.verifiers.core import CheckResult, VerificationStatus

from .claim import POLICY_ALPHA, Claim, alpha_ok
from .ledger import LedgerRegistry
from .verifiers import DEFAULT_VERIFIERS, Evidence, NetworkResult

PROVENANCE = "ledger_provenance"
MANDATORY = frozenset({PROVENANCE, "multiple_testing"})
LEDGER_BACKED = frozenset({"statistical_power", "stationarity", "structural_break", "baseline_dominance"})


class SelfGradingError(PermissionError):
    """A producer tried to grade its own claim."""


@dataclass(frozen=True)
class NetworkReport:
    claim_id: str
    verdict: str
    results: tuple[NetworkResult, ...]

    def by_name(self) -> dict[str, NetworkResult]:
        return {r.verifier: r for r in self.results}

    def to_dict(self) -> dict[str, Any]:
        return {"claim_id": self.claim_id, "verdict": self.verdict,
                "counts": {s.value: sum(r.status == s for r in self.results) for s in VerificationStatus},
                "results": [r.to_dict() for r in self.results]}


class VerifierNetwork:
    def __init__(self, registry: LedgerRegistry | None = None) -> None:
        self.registry = registry
        self.verifiers = DEFAULT_VERIFIERS

    @property
    def names(self) -> tuple[str, ...]:
        return (PROVENANCE, *(v.name for v in self.verifiers))

    def _evidence(self, claim: Claim) -> tuple[Evidence | None, NetworkResult]:
        ledger = self.registry.get(claim.scope) if self.registry is not None else None
        if ledger is None:
            return None, NetworkResult.not_measured(PROVENANCE, f"a ledger the harness registered for scope {claim.scope!r}")
        if claim.claim_id not in ledger:
            return None, NetworkResult.of(PROVENANCE, [CheckResult(
                "recorded", False, "the claim is not a hypothesis the harness recorded in this scope", {"scope": claim.scope})])
        this_round, related = self.registry.grade(ledger.scope)
        if this_round is None:
            still_open = [L.scope for L in self.registry.ledgers(related) if not L.closed]
            return None, NetworkResult.not_measured(PROVENANCE, "the end of the search: still open in " + ", ".join(still_open[:5]))
        n = max(this_round.capacity, claim.declared_hypotheses)
        return Evidence(ledger, n, this_round.spend), NetworkResult.of(PROVENANCE, [CheckResult(
            "registered_scope", True, f"N = {n} in round {this_round.number}, {len(related)} related scope(s)",
            {"scope": ledger.scope, "family": ledger.family, "related": related[:20], "n_related": len(related), "n_hypotheses": n,
             "round": this_round.number, "alpha_spent": float(f"{claim.alpha * this_round.spend:.6g}"), "digest": ledger.digest()[:16]})])

    def run(self, claim: Claim) -> NetworkReport:
        if type(claim) is not Claim:
            raise TypeError("the network grades Claim instances only (a subclass could bypass its checks)")
        if not alpha_ok(claim.alpha):
            raise ValueError(f"alpha {claim.alpha} is looser than the policy alpha {POLICY_ALPHA}")
        if claim.produced_by in self.names:
            raise SelfGradingError(f"{claim.produced_by} produced this claim and may not verify it")
        evidence, provenance = self._evidence(claim)
        results = (provenance, *(v.verify(claim, evidence) for v in self.verifiers))
        passed = {r.verifier for r in results if r.status == VerificationStatus.PASS}
        if any(r.status == VerificationStatus.FAIL for r in results):
            verdict = "REJECTED"
        elif len(passed) == len(results):
            verdict = "VERIFIED"
        elif MANDATORY <= passed and passed & LEDGER_BACKED:
            verdict = "VERIFIED_PARTIAL"
        else:
            verdict = "INCOMPLETE"
        return NetworkReport(claim.claim_id, verdict, results)
