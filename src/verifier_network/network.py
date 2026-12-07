"""Run every verifier on a claim and combine their grades without letting any of them be skipped.

The producer of a claim may not grade it: a claim whose ``produced_by`` names a verifier in
the network is refused. That guard is name-based: it stops a producer that labels itself as a
verifier, and the real separation is structural (verifiers read the claim's data and never call
the producer's code).

The ledger comes from the harness, never from the claim: the network looks it up in its
``LedgerRegistry`` by the claim's ``scope`` and overwrites whatever ledger the claim carried. A
``ledger_provenance`` result records where it came from. It FAILs when the claim brought a
different ledger, or when the claim's data was also fingerprinted in another scope (a mined winner
re-run alone under a fresh scope); without a registry it is NOT_MEASURED.

Verdicts: any FAIL is REJECTED. VERIFIED needs every verifier measured (at least
``min_measured``). VERIFIED_PARTIAL needs ``min_measured`` and both mandatory results measured:
``ledger_provenance`` and ``multiple_testing``. They are mandatory for every claim, so a claim
cannot skip the anti-data-mining check by leaving out its search statistics or its ledger; a claim
with nothing tested is INCOMPLETE. A verifier with any missing check is NOT_MEASURED, never a pass.
Otherwise INCOMPLETE, with what is missing listed. Significance is graded at the claim's alpha,
which ``Claim`` caps at the network's ``POLICY_ALPHA``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Iterable

from src.verifiers.core import CheckResult, VerificationStatus

from .claim import Claim
from .ledger import LedgerRegistry
from .verifiers import DEFAULT_VERIFIERS, NetworkResult

PROVENANCE = "ledger_provenance"
MANDATORY = (PROVENANCE, "multiple_testing")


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
    def __init__(self, verifiers: Iterable[Any] | None = None, *, registry: LedgerRegistry | None = None,
                 min_measured: int = 3) -> None:
        self.verifiers = tuple(verifiers or DEFAULT_VERIFIERS)
        names = [v.name for v in self.verifiers] + [PROVENANCE]
        if len(set(names)) != len(names):
            raise ValueError("verifier names must be unique")
        self.registry = registry
        self.min_measured = min_measured

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(v.name for v in self.verifiers) + (PROVENANCE,)

    def _provenance(self, claim: Claim) -> tuple[Claim, NetworkResult]:
        """Swap in the harness's ledger for the claim's scope and check where the claim's data was seen."""
        if self.registry is None:
            return replace(claim, ledger=None), NetworkResult.not_measured(
                PROVENANCE, "a harness ledger registry (a ledger the claim carries is not trusted)")
        ledger = self.registry.get(claim.scope)
        checks: list[CheckResult] = []
        if claim.ledger is not None:
            ok = claim.ledger is ledger
            checks.append(CheckResult("ledger_is_registered", ok, "the claim's ledger " + ("is" if ok else "is not")
                                      + f" the registry's ledger for scope {claim.scope!r}", {"scope": claim.scope}))
        if ledger is None:
            return replace(claim, ledger=None), NetworkResult.of(
                PROVENANCE, checks, [f"a registered ledger for scope {claim.scope!r}"])
        fp = ledger.fingerprints.get(claim.claim_id)
        if fp is None:
            missing = ["the ledger's data fingerprint for the claim (needed to trace re-runs across scopes)"]
        else:
            missing = []
            others = [s for s in self.registry.scopes_holding(fp) if s != claim.scope]
            checks.append(CheckResult("not_searched_elsewhere", not others,
                                      "the claim's data " + (f"was also evaluated in scope(s) {others}: grade it "
                                                             "where it was searched" if others else
                                                             "appears in no other scope"), {"other_scopes": others}))
        checks.append(CheckResult("registered_scope", True, f"ledger for scope {claim.scope!r} from the registry",
                                  {"scope": claim.scope, "digest": ledger.digest()[:16]}))
        return replace(claim, ledger=ledger), NetworkResult.of(PROVENANCE, checks, missing)

    def run(self, claim: Claim) -> NetworkReport:
        if claim.produced_by in self.names:
            raise SelfGradingError(f"{claim.produced_by} produced this claim and may not verify it")
        claim, provenance = self._provenance(claim)
        results = (provenance,) + tuple(v.verify(claim) for v in self.verifiers)
        statuses = [r.status for r in results]
        measured = sum(s != VerificationStatus.NOT_MEASURED for s in statuses)
        by = {r.verifier: r.status for r in results}
        mandatory_ok = all(by.get(m, VerificationStatus.NOT_MEASURED) != VerificationStatus.NOT_MEASURED
                           for m in MANDATORY)
        if VerificationStatus.FAIL in statuses:
            verdict = "REJECTED"
        elif measured >= self.min_measured and measured == len(statuses):
            verdict = "VERIFIED"
        elif measured >= self.min_measured and mandatory_ok:
            verdict = "VERIFIED_PARTIAL"
        else:
            verdict = "INCOMPLETE"
        return NetworkReport(claim.claim_id, verdict, results)
