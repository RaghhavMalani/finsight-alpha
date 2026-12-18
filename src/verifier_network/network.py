"""Run every verifier on a claim and combine their grades without letting any of them be skipped.

The producer of a claim may not grade it: a claim whose ``produced_by`` names a verifier in
the network is refused. That guard is name-based: it stops a producer that labels itself as a
verifier, and the real separation is structural (verifiers read the claim's data and never call
the producer's code).

The ledger comes from the harness, never from the claim: the network looks it up in its
``LedgerRegistry`` by the claim's ``scope`` and overwrites whatever ledger the claim carried. A
``ledger_provenance`` result records where it came from; it FAILs when the claim brought a
different ledger, and without a registry it is NOT_MEASURED. N is never smaller than the number
of hypotheses across the related scopes: every scope of the same family (who ran the search),
plus every scope that fingerprinted the claim's data. So neither a search spread over one-entry
scopes nor a mined winner re-run alone in a fresh scope shrinks the correction.

Verdicts: any FAIL is REJECTED. VERIFIED needs every verifier measured (at least
``min_measured``). VERIFIED_PARTIAL needs ``min_measured`` and both mandatory results measured:
``ledger_provenance`` and ``multiple_testing``, which passes only when a significance check (Holm
or Bonferroni over the ledger p, deflated Sharpe, or SPA) ran and passed. A claim with nothing
tested is therefore INCOMPLETE. A verifier with any missing check is NOT_MEASURED, never a pass.
Otherwise INCOMPLETE, with what is missing listed. Significance is graded at the claim's alpha,
capped at ``POLICY_ALPHA``; fail-to-reject tests (KPSS, CUSUM, QLR) use the policy alpha.

Some inputs are only declared by the producer and cannot be checked against the ledger: fitted
parameters and profiles, plausibility values and equation log-likelihoods. Those verifiers can
reject a claim, but no verdict above INCOMPLETE is reachable without the mandatory, ledger-backed
significance check.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Iterable

from src.verifiers.core import CheckResult, VerificationStatus

from .claim import POLICY_ALPHA, Claim, alpha_ok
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
        fps = ledger.fingerprint_sets.get(claim.claim_id, set())
        if not fps:
            return replace(claim, ledger=ledger), NetworkResult.of(
                PROVENANCE, checks, ["the ledger's data fingerprint for the claim (needed to trace re-runs across scopes)"])
        related = self.registry.related(claim.scope, fps)
        n_total = self.registry.n_hypotheses(related)
        checks.append(CheckResult("registered_scope", True,
                                  f"ledger for scope {claim.scope!r} (family {ledger.family!r}) from the registry; "
                                  f"N = {n_total} across {len(related)} related scope(s)",
                                  {"scope": claim.scope, "family": ledger.family, "related": related,
                                   "n_hypotheses": n_total, "digest": ledger.digest()[:16]}))
        declared = max(claim.n_hypotheses_declared or 0, n_total)
        return (replace(claim, ledger=ledger, n_hypotheses_declared=declared),
                NetworkResult.of(PROVENANCE, checks))

    def run(self, claim: Claim) -> NetworkReport:
        if type(claim) is not Claim:
            raise TypeError("the network grades Claim instances only (a subclass could bypass its checks)")
        if not alpha_ok(claim.alpha):
            raise ValueError(f"alpha {claim.alpha} is looser than the policy alpha {POLICY_ALPHA}")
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
