"""The eight independent verifiers. Each reads a Claim and grades one property of it.

Status: PASS when every check passes, FAIL when any fails, NOT_MEASURED when an input the
verifier needs is absent (the result names it). No verifier calls the producer's code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import stats as sps

from src.dynamics.hawkes_identifiability import PROFILE_CUTOFF
from src.verifiers.core import CheckResult, VerificationStatus

from . import stats
from .claim import Claim, Parameter


@dataclass(frozen=True)
class NetworkResult:
    verifier: str
    status: VerificationStatus
    checks: tuple[CheckResult, ...] = ()
    missing: tuple[str, ...] = ()

    @classmethod
    def of(cls, name: str, checks: list[CheckResult]) -> "NetworkResult":
        status = VerificationStatus.PASS if all(c.passed for c in checks) else VerificationStatus.FAIL
        return cls(name, status, tuple(checks))

    @classmethod
    def not_measured(cls, name: str, *missing: str) -> "NetworkResult":
        return cls(name, VerificationStatus.NOT_MEASURED, (), tuple(missing))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"verifier": self.verifier, "status": self.status.value,
                               "checks": [c.to_dict() for c in self.checks]}
        if self.missing:
            out["missing"] = list(self.missing)
        return out


def _f(x: float) -> float:
    return float(f"{x:.6g}")


# ----------------------------------------------------------------------------- power
@dataclass(frozen=True)
class StatisticalPower:
    """Power of a two-sided mean test at the declared smallest effect of interest (SESOI).

    Observed-effect ("post-hoc") power is never used. A null claim additionally needs its
    minimum detectable effect at 80% power to be no larger than the SESOI.
    """

    min_power: float = 0.80
    min_n: int = 30
    name: str = "statistical_power"

    def verify(self, c: Claim) -> NetworkResult:
        missing = [k for k in ("n_obs", "smallest_effect_of_interest") if getattr(c, k) is None]
        if missing:
            return NetworkResult.not_measured(self.name, *missing)
        n, d = int(c.n_obs), abs(float(c.smallest_effect_of_interest))
        z = sps.norm.ppf(1 - c.alpha / 2)
        power = float(sps.norm.cdf(d * math.sqrt(n) - z) + sps.norm.cdf(-d * math.sqrt(n) - z))
        mde = float((z + sps.norm.ppf(self.min_power)) / math.sqrt(n))
        checks = [
            CheckResult("min_sample", n >= self.min_n, f"n = {n} against a minimum of {self.min_n}", {"n": n}),
            CheckResult("power_at_sesoi", power >= self.min_power,
                        f"power {_f(power)} at SESOI {_f(d)} (needs {self.min_power})",
                        {"power": _f(power), "sesoi": d, "alpha": c.alpha}),
        ]
        if c.direction == "null":
            checks.append(CheckResult("null_mde", mde <= d, f"MDE {_f(mde)} vs SESOI {_f(d)}: a null result "
                                      "only counts if an effect of interest would have been seen",
                                      {"mde": _f(mde)}))
        return NetworkResult.of(self.name, checks)


# ----------------------------------------------------------------------------- multiple testing
@dataclass(frozen=True)
class MultipleTesting:
    """Reads N_hypotheses from the search ledger and grades the claim after correction.

    Checks, each only when its inputs exist: the declared count is not below the ledger;
    Holm (family) or Bonferroni (N from the ledger) p < alpha; BH q < fdr; deflated Sharpe
    >= dsr_min; Hansen SPA / White RC over every tried model vs the baseline p < alpha.
    """

    fdr: float = 0.10
    dsr_min: float = 0.95
    spa_block: int = 20
    spa_reps: int = 2000
    name: str = "multiple_testing"

    def verify(self, c: Claim) -> NetworkResult:
        ledger_n = c.ledger.n_hypotheses if c.ledger is not None else None
        counts = [x for x in (ledger_n, c.n_hypotheses_declared,
                              len(c.family_p_values) if c.family_p_values else None) if x is not None]
        if not counts:
            return NetworkResult.not_measured(self.name, "ledger or n_hypotheses_declared")
        n = max(counts)
        checks: list[CheckResult] = []
        if ledger_n is not None and c.n_hypotheses_declared is not None:
            checks.append(CheckResult("ledger_count", c.n_hypotheses_declared >= ledger_n,
                                      f"declared {c.n_hypotheses_declared} hypotheses; the ledger counted {ledger_n}",
                                      {"declared": c.n_hypotheses_declared, "ledger": ledger_n}))
        if c.p_value is not None:
            if c.family_p_values and c.claim_id in c.family_p_values and len(c.family_p_values) >= n:
                adj = stats.holm(c.family_p_values)[c.claim_id]
                q = stats.bh_qvalues(c.family_p_values)[c.claim_id]
                basis = "Holm across the family"
            else:
                adj = min(1.0, c.p_value * n)
                q = None
                basis = f"Bonferroni with N = {n} (family p-values not supplied)"
            checks.append(CheckResult("fwer", adj < c.alpha, f"adjusted p {_f(adj)} ({basis})",
                                      {"raw_p": c.p_value, "adjusted_p": _f(adj), "n_hypotheses": n}))
            if q is not None:
                checks.append(CheckResult("fdr", q < self.fdr, f"BH q {_f(q)} against {self.fdr}", {"q": _f(q)}))
        if c.sharpe is not None and c.trial_sharpes is not None and c.returns is not None:
            ds = stats.deflated_sharpe(c.sharpe, c.trial_sharpes, max(n, len(c.trial_sharpes)), c.returns)
            checks.append(CheckResult("deflated_sharpe", ds["dsr"] >= self.dsr_min,
                                      f"deflated Sharpe {_f(ds['dsr'])}; SR0 {_f(ds['sr0'])} per period",
                                      {k: _f(v) for k, v in ds.items()}))
        if c.trial_losses is not None and c.baseline_losses:
            base = min(c.baseline_losses.values(), key=lambda a: float(np.mean(a)))
            p = stats.spa_pvalue(base, c.trial_losses, block=max(self.spa_block, c.loss_horizon), reps=self.spa_reps)
            checks.append(CheckResult("spa", p < c.alpha, f"SPA p {_f(p)} over {c.trial_losses.shape[1]} tried models",
                                      {"spa_p": _f(p), "models": int(c.trial_losses.shape[1])}))
        if not checks:
            return NetworkResult.not_measured(self.name, "p_value, sharpe+trial_sharpes+returns or trial_losses")
        return NetworkResult.of(self.name, checks)


# ----------------------------------------------------------------------------- identifiability
@dataclass(frozen=True)
class ParameterIdentifiability:
    """A parameter is identified when it is off its estimator box, has a finite SE and a
    bounded profile-likelihood interval (cutoff chi2(1)/2 = 1.92, as in D0.4.1)."""

    bound_tol: float = 1e-3
    name: str = "parameter_identifiability"

    def _checks(self, p: Parameter) -> list[CheckResult]:
        out = []
        if p.lower_bound is not None and p.upper_bound is not None:
            width = p.upper_bound - p.lower_bound
            gap = min(p.estimate - p.lower_bound, p.upper_bound - p.estimate)
            out.append(CheckResult(f"interior:{p.name}", gap > self.bound_tol * width,
                                   f"{p.name} = {_f(p.estimate)} in [{p.lower_bound}, {p.upper_bound}]",
                                   {"estimate": _f(p.estimate), "gap": _f(gap)}))
        if p.se is not None:
            out.append(CheckResult(f"finite_se:{p.name}", math.isfinite(p.se) and p.se > 0,
                                   f"{p.name} SE {p.se}", {"se": p.se}))
        if p.profile_grid is not None and p.profile_loglik is not None:
            ll = np.asarray(p.profile_loglik, dtype=float)
            admitted = np.flatnonzero(ll.max() - ll <= PROFILE_CUTOFF)
            bounded = admitted.size > 0 and admitted.min() > 0 and admitted.max() < len(ll) - 1
            grid = np.asarray(p.profile_grid, dtype=float)
            out.append(CheckResult(f"profile:{p.name}", bool(bounded),
                                   f"profile interval [{_f(grid[admitted.min()])}, {_f(grid[admitted.max()])}] "
                                   + ("is bounded" if bounded else "reaches the grid edge"),
                                   {"cutoff": PROFILE_CUTOFF}))
        return out

    def verify(self, c: Claim) -> NetworkResult:
        if not c.parameters:
            return NetworkResult.not_measured(self.name, "parameters")
        checks = [chk for p in c.parameters for chk in self._checks(p)]
        if not checks:
            return NetworkResult.not_measured(self.name, "bounds, se or profile for any parameter")
        return NetworkResult.of(self.name, checks)


# ----------------------------------------------------------------------------- stationarity
@dataclass(frozen=True)
class Stationarity:
    """ADF rejects a unit root and KPSS does not reject level stationarity."""

    min_n: int = 50
    name: str = "stationarity"

    def verify(self, c: Claim) -> NetworkResult:
        if c.series is None:
            return NetworkResult.not_measured(self.name, "series")
        x = np.asarray(c.series, dtype=float)
        if len(x) < self.min_n:
            return NetworkResult.not_measured(self.name, f"series of at least {self.min_n} points")
        r = stats.unit_root(x)
        return NetworkResult.of(self.name, [
            CheckResult("adf", r["adf_p"] < c.alpha, f"ADF p {_f(r['adf_p'])} (unit root rejected below alpha)",
                        {"adf_p": _f(r["adf_p"])}),
            CheckResult("kpss", r["kpss_p"] > c.alpha, f"KPSS p {_f(r['kpss_p'])} (stationarity kept above alpha)",
                        {"kpss_p": _f(r["kpss_p"])}),
        ])


# ----------------------------------------------------------------------------- structural break
@dataclass(frozen=True)
class StructuralBreak:
    """No break: CUSUM of OLS residuals and the QLR sup-F scan (15% trimming) both accept stability."""

    min_n: int = 60
    name: str = "structural_break"

    def verify(self, c: Claim) -> NetworkResult:
        if c.series is None:
            return NetworkResult.not_measured(self.name, "series")
        y = np.asarray(c.series, dtype=float)
        x = np.ones((len(y), 1)) if c.regressors is None else np.asarray(c.regressors, dtype=float)
        if len(y) < self.min_n:
            return NetworkResult.not_measured(self.name, f"series of at least {self.min_n} points")
        q = x.shape[1]
        if q not in stats.QLR_CRIT_5PCT or c.alpha != 0.05:
            return NetworkResult.not_measured(self.name, "QLR critical value for this q and alpha")
        sf = stats.sup_f(y, x)
        crit = stats.QLR_CRIT_5PCT[q]
        cp = stats.cusum(y, x)
        return NetworkResult.of(self.name, [
            CheckResult("qlr", sf["sup_f"] < crit, f"sup-F {_f(sf['sup_f'])} vs 5% critical {crit} (q = {q})",
                        {"sup_f": _f(sf["sup_f"]), "break_index": sf["break_index"], "critical": crit}),
            CheckResult("cusum", cp > c.alpha, f"CUSUM p {_f(cp)}", {"cusum_p": _f(cp)}),
        ])


# ----------------------------------------------------------------------------- baselines
@dataclass(frozen=True)
class BaselineDominance:
    """Lower mean loss than every naive baseline, significant by Diebold–Mariano (HAC, HLN)."""

    name: str = "baseline_dominance"

    def verify(self, c: Claim) -> NetworkResult:
        if c.model_losses is None or not c.baseline_losses:
            return NetworkResult.not_measured(self.name, "model_losses and baseline_losses")
        checks = []
        m = np.asarray(c.model_losses, dtype=float)
        for name, base in sorted(c.baseline_losses.items()):
            b = np.asarray(base, dtype=float)
            if b.shape != m.shape:
                raise ValueError(f"baseline {name} is not aligned with the model losses")
            dm = stats.diebold_mariano(m, b, c.loss_horizon)
            ok = dm["mean_diff"] < 0 and math.isfinite(dm["p"]) and dm["p"] < c.alpha
            checks.append(CheckResult(f"beats:{name}", ok, f"mean loss diff {_f(dm['mean_diff'])}, DM p {_f(dm['p'])}",
                                      {k: _f(v) for k, v in dm.items()}))
        return NetworkResult.of(self.name, checks)


# ----------------------------------------------------------------------------- plausibility
@dataclass(frozen=True)
class EconomicPlausibility:
    """Every declared sign/magnitude rule holds. Rules carry their reason; none are invented here."""

    name: str = "economic_plausibility"

    def verify(self, c: Claim) -> NetworkResult:
        if not c.plausibility:
            return NetworkResult.not_measured(self.name, "declared plausibility rules")
        checks = []
        for r in c.plausibility:
            ok = (r.lower is None or r.value >= r.lower) and (r.upper is None or r.value <= r.upper)
            checks.append(CheckResult(f"rule:{r.name}", ok, f"{r.name} = {_f(r.value)} within "
                                      f"[{r.lower}, {r.upper}]: {r.reason}",
                                      {"value": _f(r.value), "lower": r.lower, "upper": r.upper}))
        return NetworkResult.of(self.name, checks)


# ----------------------------------------------------------------------------- complexity
@dataclass(frozen=True)
class TheoryComplexity:
    """Penalise equation size: at most ``max_terms`` terms, and BIC must beat the simpler baseline."""

    max_terms: int = 6
    name: str = "theory_complexity"

    def verify(self, c: Claim) -> NetworkResult:
        e = c.equation
        if e is None:
            return NetworkResult.not_measured(self.name, "equation")
        bic = e.n_params * math.log(e.n_obs) - 2 * e.loglik
        checks = [CheckResult("terms", e.n_terms <= self.max_terms, f"{e.n_terms} terms (max {self.max_terms})",
                              {"n_terms": e.n_terms, "bic": _f(bic)})]
        if e.baseline_loglik is not None and e.baseline_n_params is not None:
            base = e.baseline_n_params * math.log(e.n_obs) - 2 * e.baseline_loglik
            checks.append(CheckResult("bic_vs_baseline", bic < base,
                                      f"BIC {_f(bic)} vs simpler baseline {_f(base)}",
                                      {"bic": _f(bic), "baseline_bic": _f(base)}))
        return NetworkResult.of(self.name, checks)


DEFAULT_VERIFIERS = (StatisticalPower(), MultipleTesting(), ParameterIdentifiability(), Stationarity(),
                     StructuralBreak(), BaselineDominance(), EconomicPlausibility(), TheoryComplexity())

