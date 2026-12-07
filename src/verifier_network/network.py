"""Run every verifier on a claim and combine their grades without letting any of them be skipped.

The producer of a claim may not grade it: a claim whose ``produced_by`` names a verifier in
the network is refused. The overall verdict is VERIFIED only when every verifier that could
measure the claim passed and at least ``min_measured`` of them could; any FAIL is REJECTED;
otherwise INCOMPLETE, with what is missing listed.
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
        if VerificationStatus.FAIL in statuses:
            verdict = "REJECTED"
        elif measured >= self.min_measured and measured == len(statuses):
            verdict = "VERIFIED"
        elif measured >= self.min_measured:
            verdict = "VERIFIED_PARTIAL"
        else:
            verdict = "INCOMPLETE"
        return NetworkReport(claim.claim_id, verdict, results)
