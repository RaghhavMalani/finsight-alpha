"""What a claim hands to the verifier network: numbers it produced, never its own grade.

Every field is optional except the identity fields. A verifier whose inputs are absent reports
NOT_MEASURED with the missing input named; a missing input is never read as zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Mapping, Sequence

import numpy as np

from .ledger import TrialLedger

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
    """A fitted equation and, optionally, the simpler model it must beat after penalties."""

    n_terms: int
    n_params: int
    loglik: float
    n_obs: int
    baseline_n_params: int | None = None
    baseline_loglik: float | None = None


@dataclass(frozen=True)
class Claim:
    claim_id: str
    produced_by: str  # the engine/agent that produced the claim; it may not verify itself
    statement: str = ""
    direction: Literal["effect", "null"] = "effect"
    alpha: float = 0.05
    # Testing and search
    p_value: float | None = None
    family_p_values: Mapping[str, float] | None = None  # includes this claim under claim_id
    n_hypotheses_declared: int | None = None
    ledger: TrialLedger | None = None  # set by the network from its registry; never the producer's own
    # Power
    n_obs: int | None = None
    smallest_effect_of_interest: float | None = None  # standardised (Cohen's d) for a mean test
    # Sharpe-based claims
    sharpe: float | None = None  # per-period, of the selected trial
    trial_sharpes: Sequence[float] | None = None  # per-period, every trial in the search
    returns: np.ndarray | None = None  # per-period returns of the selected trial
    # Forecast comparisons (aligned per-origin losses, lower is better)
    model_losses: np.ndarray | None = None
    baseline_losses: Mapping[str, np.ndarray] | None = None
    trial_losses: np.ndarray | None = None  # (origins, trials): every model tried, for SPA/RC
    # Data properties
    series: np.ndarray | None = None  # the series the claim assumes stationary/stable
    regressors: np.ndarray | None = None  # (n, k) for the break test; default: a constant
    # Model structure
    parameters: tuple[Parameter, ...] = ()
    plausibility: tuple[PlausibilityRule, ...] = ()
    equation: Equation | None = None
    extra: Mapping[str, object] = field(default_factory=dict)
    scope: str | None = None  # the search scope whose ledger (in the harness registry) holds this claim

    def __post_init__(self) -> None:
        if not alpha_ok(self.alpha):
            raise ValueError(f"alpha {self.alpha} is looser than the network's policy alpha {POLICY_ALPHA}")
