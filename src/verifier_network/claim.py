"""What a producer asks the network to grade: which recorded hypothesis, and what it declares about it.

The data behind a claim (p-value, returns, losses, baselines, series) is not here. Verifiers read
it from the harness's ledger. What a claim does carry is the producer's own declaration and can
only count against it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence

# The network owns the significance level. A claim may test at a stricter alpha, never a looser one.
POLICY_ALPHA = 0.05


def alpha_ok(alpha: float) -> bool:
    """0 < alpha <= POLICY_ALPHA, with a float32-sized tolerance (np.float32(0.05) is 0.0500000007)."""
    return 0.0 < float(alpha) <= POLICY_ALPHA * (1 + 1e-6)


@dataclass(frozen=True)
class Parameter:
    """A fitted parameter with its estimator box and uncertainty."""

    name: str
    estimate: float
    lower_bound: float | None = None
    upper_bound: float | None = None
    se: float | None = None
    # Profile likelihood: parameter grid and the maximised log-likelihood at each value.
    profile_grid: Sequence[float] | None = None
    profile_loglik: Sequence[float] | None = None


@dataclass(frozen=True)
class PlausibilityRule:
    """A declared sanity bound on a quantity the claim implies. The reason is mandatory."""

    name: str
    value: float
    lower: float | None = None
    upper: float | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError(f"plausibility rule {self.name!r} needs a declared reason")
        if self.lower is None and self.upper is None:
            raise ValueError(f"plausibility rule {self.name!r} needs a bound")


@dataclass(frozen=True)
class Equation:
    """A fitted equation and the simpler model it must beat after penalties."""

    n_terms: int
    n_params: int
    loglik: float
    n_obs: int
    baseline_n_params: int | None = None
    baseline_loglik: float | None = None

    def __post_init__(self) -> None:
        if not all(math.isfinite(x) for x in (self.loglik, self.baseline_loglik or 0.0)):
            raise ValueError("an equation's log-likelihoods must be finite")
        if min(self.n_terms, self.n_params, self.n_obs) < 1:
            raise ValueError("an equation needs at least one term, parameter and observation")


@dataclass(frozen=True)
class Claim:
    claim_id: str  # the key the ledger returned when the harness recorded the hypothesis
    produced_by: str  # the engine or agent that produced the claim; it may not verify itself
    scope: str | None = None  # the search whose ledger holds the hypothesis
    statement: str = ""
    direction: Literal["effect", "null"] = "effect"
    alpha: float = POLICY_ALPHA
    declared_hypotheses: int = 0  # tries made elsewhere; can only raise N
    parameters: tuple[Parameter, ...] = ()
    plausibility: tuple[PlausibilityRule, ...] = ()
    equation: Equation | None = None

    def __post_init__(self) -> None:
        if not alpha_ok(self.alpha):
            raise ValueError(f"alpha {self.alpha} is looser than the network's policy alpha {POLICY_ALPHA}")
        if self.direction not in ("effect", "null"):
            raise ValueError("direction must be 'effect' or 'null'")
