"""Run every verifier on a claim and combine their grades without letting any of them be skipped.

The producer of a claim may not grade it: a claim whose ``produced_by`` names a verifier in
the network is refused. That guard is name-based: it stops a producer that labels itself as a
verifier, and the real separation is structural (verifiers read the claim's data and never call
the producer's code).

Verdicts: any FAIL is REJECTED. VERIFIED needs every verifier measured (at least
``min_measured``). VERIFIED_PARTIAL needs ``min_measured`` and every *mandatory* verifier
measured: ``multiple_testing`` is mandatory whenever the claim carries a p-value, a Sharpe,
trial or model losses, or an equation, and it then needs a search ledger, so leaving out the ledger cannot skip the
anti-data-mining check. A verifier with any missing check is NOT_MEASURED, never a pass. Otherwise
INCOMPLETE, with what is missing listed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from src.verifiers.core import VerificationStatus

from .claim import Claim
from .verifiers import DEFAULT_VERIFIERS, NetworkResult


class SelfGradingError(PermissionError):
    pass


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
    def __init__(self, verifiers: Iterable[Any] | None = None, *, min_measured: int = 3) -> None:
        self.verifiers = tuple(verifiers or DEFAULT_VERIFIERS)
        names = [v.name for v in self.verifiers]
        if len(set(names)) != len(names):
            raise ValueError("verifier names must be unique")
        self.min_measured = min_measured

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(v.name for v in self.verifiers)

    def run(self, claim: Claim) -> NetworkReport:
        if claim.produced_by in self.names:
            raise SelfGradingError(f"{claim.produced_by} produced this claim and may not verify it")
        results = tuple(v.verify(claim) for v in self.verifiers)
        statuses = [r.status for r in results]
        measured = sum(s != VerificationStatus.NOT_MEASURED for s in statuses)
        by = {r.verifier: r.status for r in results}
        searched = any(x is not None for x in (claim.p_value, claim.sharpe, claim.trial_losses,
                                                claim.model_losses, claim.equation))
        mandatory = {"multiple_testing"} if searched else set()
        mandatory_ok = claim.ledger is not None or not mandatory  # a declared count alone is not a ledger
        mandatory_ok = mandatory_ok and all(
            by.get(m, VerificationStatus.NOT_MEASURED) != VerificationStatus.NOT_MEASURED for m in mandatory)
        if VerificationStatus.FAIL in statuses:
            verdict = "REJECTED"
        elif measured >= self.min_measured and measured == len(statuses):
            verdict = "VERIFIED"
        elif measured >= self.min_measured and mandatory_ok:
            verdict = "VERIFIED_PARTIAL"
        else:
            verdict = "INCOMPLETE"
        return NetworkReport(claim.claim_id, verdict, results)
