"""The eight independent verifiers. Each grades one property of a claim.

Status: PASS when every check passes, FAIL when any fails, NOT_MEASURED when an input is absent
(the result names it). Data comes from the harness's ledger, through ``Evidence``; no verifier
reads a producer's copy of it or calls the producer's code.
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
from .claim import POLICY_ALPHA, Claim, Parameter
from .ledger import TrialLedger


@dataclass(frozen=True)
class Evidence:
    """The harness's ledger for a claim's scope, and the correction its round of grading carries."""

    ledger: TrialLedger
    n_hypotheses: int  # over every related scope
    spend: float = 1.0  # this round's part of alpha

    @property
    def outside(self) -> int:
        """Bonferroni factor for the tries a within-scope correction does not see."""
        return 1 + max(0, self.n_hypotheses - self.ledger.n_hypotheses)


@dataclass(frozen=True)
class NetworkResult:
    verifier: str
    status: VerificationStatus
    checks: tuple[CheckResult, ...] = ()
    missing: tuple[str, ...] = ()

    @classmethod
    def of(cls, name: str, checks: list[CheckResult], missing: tuple[str, ...] | list[str] = ()) -> "NetworkResult":
        """FAIL if any check that ran failed; PASS only if every check ran and passed.

        A verifier with a missing check is NOT_MEASURED even when the checks that ran passed:
        a partial pass must never count as a pass (the checks that ran are still reported).
        """
        if any(not c.passed for c in checks):
            return cls(name, VerificationStatus.FAIL, tuple(checks), tuple(missing))
        if missing or not checks:
            return cls(name, VerificationStatus.NOT_MEASURED, tuple(checks), tuple(missing) or ("checks",))
        return cls(name, VerificationStatus.PASS, tuple(checks))

    @classmethod
    def not_measured(cls, name: str, *missing: str) -> "NetworkResult":
        return cls(name, VerificationStatus.NOT_MEASURED, (), tuple(missing))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"verifier": self.verifier, "status": self.status.value,
                               "checks": [c.to_dict() for c in self.checks]}
        if self.missing:
            out["missing"] = list(self.missing)
        return out


def _f(x: float) -> float | None:
    return float(f"{x:.6g}") if math.isfinite(x) else None


# ----------------------------------------------------------------------------- power
@dataclass(frozen=True)
class StatisticalPower:
    """Power of a two-sided mean test at the smallest effect the harness fixed before the search.

    Observed-effect ("post-hoc") power is never used. Overlapping forecasts count once per horizon.
    A null claim also needs its minimum detectable effect to be no larger than that smallest effect.
    Too little power withholds the pass and never fails a claim: it says that the sample could have
    missed a small effect, not that the effect found is wrong.
    """

    min_power: float = 0.80
    min_n: int = 30
    name: str = "statistical_power"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        if e is None:
            return NetworkResult.not_measured(self.name, "a registered ledger")
        data = e.ledger.get(c.claim_id, "returns")
        data = e.ledger.get(c.claim_id, "losses") if data is None else data
        missing = [k for k, v in (("the ledger's returns or losses", data), ("the ledger's smallest effect", e.ledger.smallest_effect))
                   if v is None]
        if missing:
            return NetworkResult.not_measured(self.name, *missing)
        n, d = len(data) // e.ledger.loss_horizon, float(e.ledger.smallest_effect)
        z = sps.norm.ppf(1 - c.alpha / 2)
        power = float(sps.norm.cdf(d * math.sqrt(n) - z) + sps.norm.cdf(-d * math.sqrt(n) - z))
        checks = [CheckResult("min_sample", n >= self.min_n, f"{n} separate observations (needs {self.min_n})", {"n": n}),
                  CheckResult("power", power >= self.min_power, f"power {_f(power)} at {_f(d)} sd (needs {self.min_power})",
                              {"power": _f(power), "smallest_effect": d, "alpha": c.alpha})]
        if c.direction == "null":
            mde = float((z + sps.norm.ppf(self.min_power)) / math.sqrt(n)) if n else math.inf
            checks.append(CheckResult("null_mde", mde <= d, f"smallest detectable effect {_f(mde)} against {_f(d)}", {"mde": _f(mde)}))
        return NetworkResult.of(self.name, [k for k in checks if k.passed], [k.message for k in checks if not k.passed])


# ----------------------------------------------------------------------------- multiple testing
@dataclass(frozen=True)
class MultipleTesting:
    """The claim survives correction for every hypothesis tried.

    Every statistic the ledger holds for the hypothesis is graded and all must pass, so a failing
    one cannot be left out:
    - p-value: Holm if the ledger holds one for all N, otherwise Bonferroni;
    - returns: the deflated Sharpe, and a dependence-robust mean test times N;
    - losses: Diebold-Mariano against every baseline times N, and SPA over every model tried.
    The level is the claim's alpha times its round's part of it (``ledger.Round``).
    A null claim ("no effect") is supported by an equivalence test, never by a large p-value.
    """

    spa_reps: int = 2000
    name: str = "multiple_testing"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        if e is None:
            return NetworkResult.not_measured(self.name, "a registered ledger")
        p, returns, losses = (e.ledger.get(c.claim_id, k) for k in ("p_value", "returns", "losses"))
        checks: list[CheckResult] = []
        missing: list[str] = []
        if c.direction == "null":
            self._null(c, e, p, returns, losses, checks, missing)
            return NetworkResult.of(self.name, checks, missing)
        if p is not None:
            checks.append(self._p_value(c, e, p))
        if returns is not None:
            self._returns(c, e, returns, checks, missing)
        if losses is not None:
            self._losses(c, e, losses, checks, missing)
        if p is None and returns is None and losses is None:
            missing.append("a recorded p-value, returns or losses to test")
        return NetworkResult.of(self.name, checks, missing)

    @staticmethod
    def _p_value(c: Claim, e: Evidence, p: float) -> CheckResult:
        family, n = e.ledger.values("p_value"), e.n_hypotheses
        if len(family) == n:
            adj, how = stats.holm(family)[c.claim_id], "Holm"
        else:
            adj, how = min(1.0, p * n), "Bonferroni"
        return CheckResult("fwer", adj < c.alpha * e.spend, f"adjusted p {_f(adj)} ({how}, N = {n})",
                           {"raw_p": p, "adjusted_p": _f(adj), "method": how, "n_hypotheses": n,
                            "bh_q": _f(stats.bh_qvalues(family)[c.claim_id])})

    @staticmethod
    def _returns(c: Claim, e: Evidence, r: np.ndarray, checks: list[CheckResult], missing: list[str]) -> None:
        h, n, alpha = e.ledger.loss_horizon, e.n_hypotheses, c.alpha * e.spend
        if not stats.enough_origins(len(r), h):
            missing.append(f"at least {max(50, 20 * h)} returns (the ledger holds {len(r)})")
        elif not math.isfinite(stats.sharpe(r)):
            missing.append("returns that vary")
        else:
            d = stats.deflated_sharpe(r, n)
            checks.append(CheckResult("deflated_sharpe", 1 - d["dsr"] < alpha, f"1 - deflated Sharpe = {_f(1 - d['dsr'])}, N = {n}",
                                      {k: _f(v) for k, v in d.items()} | {"n_hypotheses": n}))
            t = stats.mean_test(r, h)
            p_mean = min(1.0, float(sps.t.sf(t["stat"], t["df"])) * n)
            checks.append(CheckResult("mean_return", p_mean < alpha, f"mean return p {_f(p_mean)} after Bonferroni, N = {n}",
                                      {"p_adjusted": _f(p_mean), "stat": _f(t["stat"]), "df": t["df"], "n_hypotheses": n}))

    def _losses(self, c: Claim, e: Evidence, m: np.ndarray, checks: list[CheckResult], missing: list[str]) -> None:
        h, n, alpha = e.ledger.loss_horizon, e.n_hypotheses, c.alpha * e.spend
        baselines, tried = e.ledger.baselines, e.ledger.values("losses")
        lacking = len(e.ledger.evaluated) - len(tried)
        if not baselines:
            missing.append("baseline losses in the ledger")
        elif not stats.enough_origins(len(m), h):
            missing.append(f"at least {max(50, 20 * h)} origins at horizon {h} (the ledger holds {len(m)})")
        elif lacking:
            missing.append(f"losses for every evaluated hypothesis ({lacking} lack them)")
        else:
            worst = max(_dm_p(m, b, h) for b in baselines.values())
            p_dm = min(1.0, worst * n)
            checks.append(CheckResult("beats_baselines", p_dm < alpha,
                                      f"Diebold-Mariano p {_f(p_dm)} against the hardest baseline after Bonferroni, N = {n}",
                                      {"p_adjusted": _f(p_dm), "n_hypotheses": n}))
            best = min(baselines.values(), key=lambda a: float(a.mean()))
            p_spa = min(1.0, e.outside * stats.spa_pvalue(best, np.column_stack(list(tried.values())), horizon=h,
                                                          block=min(max(20, h), len(m) // 4), reps=self.spa_reps))
            checks.append(CheckResult("spa", p_spa < alpha, f"SPA p {_f(p_spa)} that none of the {len(tried)} models beats the best baseline",
                                      {"p_adjusted": _f(p_spa), "models": len(tried), "n_hypotheses": n}))

    @staticmethod
    def _null(c: Claim, e: Evidence, p: float | None, r: np.ndarray | None, losses: np.ndarray | None,
              checks: list[CheckResult], missing: list[str]) -> None:
        if p is not None:
            checks.append(CheckResult("no_evidence_against", p >= POLICY_ALPHA, f"recorded p {_f(p)} for an effect", {"p": p}))
        if losses is not None:
            missing.append("an equivalence test for losses (only returns have one)")
        if r is None or e.ledger.smallest_effect is None:
            missing.append("returns and a smallest effect in the ledger: a large p-value alone does not show there is no effect")
        elif not stats.enough_origins(len(r), e.ledger.loss_horizon) or not math.isfinite(stats.sharpe(r)):
            missing.append(f"at least {max(50, 20 * e.ledger.loss_horizon)} returns that vary")
        else:
            q = stats.equivalence(r, e.ledger.smallest_effect, e.ledger.loss_horizon)
            adj = min(1.0, q["p"] * e.n_hypotheses)
            checks.append(CheckResult("equivalence", adj < c.alpha * e.spend,
                                      f"p {_f(adj)} that the mean is as large as {_f(q['bound'])}, N = {e.n_hypotheses}",
                                      {k: _f(v) for k, v in q.items()} | {"p_adjusted": _f(adj), "n_hypotheses": e.n_hypotheses}))


def _dm_p(model: np.ndarray, baseline: np.ndarray, horizon: int) -> float:
    """Identical losses have no test statistic; they are no improvement, so p = 1."""
    p = stats.diebold_mariano(model, baseline, horizon)["p"]
    return p if math.isfinite(p) else 1.0


# ----------------------------------------------------------------------------- identifiability
@dataclass(frozen=True)
class ParameterIdentifiability:
    """Every parameter is off each bound it declares and has a finite SE or a bounded profile
    interval (cutoff chi2(1)/2 = 1.92, as in D0.4.1)."""

    bound_tol: float = 1e-3
    name: str = "parameter_identifiability"

    def _checks(self, p: Parameter) -> list[CheckResult]:
        out = []
        lo, hi = p.lower_bound, p.upper_bound
        gaps = [g for g in (None if lo is None else p.estimate - lo, None if hi is None else hi - p.estimate) if g is not None]
        if gaps:
            # On a bound means closer to it than the estimate is known. Without an SE, use the box or the bound.
            gap, known = min(gaps), p.se is not None and math.isfinite(p.se) and p.se > 0
            box = sum(gaps) if len(gaps) == 2 else max(abs(p.estimate), abs(hi if lo is None else lo))
            out.append(CheckResult(f"interior:{p.name}", gap > (0.1 * p.se if known else self.bound_tol * box),
                                   f"{p.name} = {_f(p.estimate)} in [{p.lower_bound}, {p.upper_bound}]",
                                   {"estimate": _f(p.estimate), "gap": _f(gap)}))
        if p.se is not None:
            out.append(CheckResult(f"finite_se:{p.name}", math.isfinite(p.se) and p.se > 0, f"{p.name} SE {_f(p.se)}", {"se": _f(p.se)}))
        if p.profile_grid is not None and p.profile_loglik is not None:
            ll = np.asarray(p.profile_loglik, dtype=float)
            grid = np.asarray(p.profile_grid, dtype=float)
            if ll.shape != grid.shape or ll.size < 3 or not (np.isfinite(ll).all() and np.isfinite(grid).all()):
                out.append(CheckResult(f"profile:{p.name}", False,
                                       f"{p.name} profile is non-finite, too short or misaligned with its grid",
                                       {"grid_points": int(grid.size), "loglik_points": int(ll.size)}))
                return out
            admitted = np.flatnonzero(ll.max() - ll <= PROFILE_CUTOFF)
            bounded = admitted.size > 0 and admitted.min() > 0 and admitted.max() < len(ll) - 1
            out.append(CheckResult(f"profile:{p.name}", bool(bounded),
                                   f"profile interval [{_f(grid[admitted.min()])}, {_f(grid[admitted.max()])}] "
                                   + ("is bounded" if bounded else "reaches the grid edge"),
                                   {"cutoff": PROFILE_CUTOFF}))
        return out

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        if not c.parameters:
            return NetworkResult.not_measured(self.name, "parameters")
        missing = [f"an SE or a profile for {p.name}" for p in c.parameters
                   if p.se is None and (p.profile_grid is None or p.profile_loglik is None)]
        return NetworkResult.of(self.name, [chk for p in c.parameters for chk in self._checks(p)], missing)


# ----------------------------------------------------------------------------- stationarity
def _series(c: Claim, e: Evidence | None, min_n: int) -> np.ndarray | None:
    x = e.ledger.get(c.claim_id, "series") if e is not None else None
    return x if x is not None and len(x) >= min_n and x.std() > 0 else None


@dataclass(frozen=True)
class Stationarity:
    """ADF rejects a unit root and KPSS does not reject level stationarity.

    ADF (a rejection) uses the claim's alpha. KPSS passes by *not* rejecting, so it uses the policy
    alpha: a smaller one would make it looser. statsmodels clips the KPSS p to [0.01, 0.10].
    """

    min_n: int = 60
    name: str = "stationarity"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        x = _series(c, e, self.min_n)
        if x is None:
            return NetworkResult.not_measured(self.name, f"a varying series of at least {self.min_n} points in the ledger")
        r = stats.unit_root(x)
        return NetworkResult.of(self.name, [
            CheckResult("adf", r["adf_p"] < c.alpha, f"ADF p {_f(r['adf_p'])}", {"adf_p": _f(r["adf_p"])}),
            CheckResult("kpss", r["kpss_p"] > POLICY_ALPHA, f"KPSS p {_f(r['kpss_p'])} (clipped to [0.01, 0.10])", {"kpss_p": _f(r["kpss_p"])}),
        ])


# ----------------------------------------------------------------------------- structural break
@dataclass(frozen=True)
class StructuralBreak:
    """No break in the series' mean or persistence: QLR sup-F (15% trimming) and CUSUM both accept.

    Both tests assume independent errors, so they run on a regression on a constant and the previous
    value. On a constant alone they call ordinary autocorrelation a break. Both pass by not
    rejecting and use the policy alpha.
    """

    min_n: int = 60
    name: str = "structural_break"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        s = _series(c, e, self.min_n)
        if s is None:
            return NetworkResult.not_measured(self.name, f"a varying series of at least {self.min_n} points in the ledger")
        y, x = s[1:], np.column_stack([np.ones(len(s) - 1), s[:-1]])
        sf, crit, cp = stats.sup_f(y, x), stats.QLR_CRIT_5PCT[2], stats.cusum(y, x)
        return NetworkResult.of(self.name, [
            CheckResult("qlr", sf["sup_f"] < crit, f"sup-F {_f(sf['sup_f'])} against {crit}",
                        {"sup_f": _f(sf["sup_f"]), "break_index": sf["break_index"] + 1, "critical": crit}),
            CheckResult("cusum", cp > POLICY_ALPHA, f"CUSUM p {_f(cp)}", {"cusum_p": _f(cp)}),
        ])


# ----------------------------------------------------------------------------- baselines
@dataclass(frozen=True)
class BaselineDominance:
    """Lower mean loss than each naive baseline the harness recorded, by Diebold-Mariano at alpha.

    This says which baselines are beaten. ``MultipleTesting`` applies the correction for N.
    """

    name: str = "baseline_dominance"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        m = e.ledger.get(c.claim_id, "losses") if e is not None else None
        if m is None or not e.ledger.baselines:
            return NetworkResult.not_measured(self.name, "the model's and a baseline's losses in the ledger")
        if c.direction == "null":
            return NetworkResult.not_measured(self.name, "an effect claim (a null claim does not say the model is better)")
        h = e.ledger.loss_horizon
        if not stats.enough_origins(len(m), h):
            return NetworkResult.not_measured(self.name, f"at least {max(50, 20 * h)} origins at horizon {h}")
        checks = []
        for name, b in sorted(e.ledger.baselines.items()):
            dm, p = stats.diebold_mariano(m, b, h), _dm_p(m, b, h)
            checks.append(CheckResult(f"beats:{name}", p < c.alpha, f"mean loss difference {_f(dm['mean_diff'])}, p {_f(p)}",
                                      {"p": _f(p), "mean_diff": _f(dm["mean_diff"]), "df": dm["df"]}))
        return NetworkResult.of(self.name, checks)


# ----------------------------------------------------------------------------- plausibility
@dataclass(frozen=True)
class EconomicPlausibility:
    """Every declared sign/magnitude rule holds. Rules carry their reason; none are invented here."""

    name: str = "economic_plausibility"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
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
    """At most ``max_terms`` terms, and a BIC better than the simpler baseline's."""

    max_terms: int = 6
    name: str = "theory_complexity"

    def verify(self, c: Claim, e: Evidence | None = None) -> NetworkResult:
        q = c.equation
        if q is None or q.baseline_loglik is None or q.baseline_n_params is None:
            return NetworkResult.not_measured(self.name, "an equation and the simpler model it must beat")
        bic = q.n_params * math.log(q.n_obs) - 2 * q.loglik
        base = q.baseline_n_params * math.log(q.n_obs) - 2 * q.baseline_loglik
        return NetworkResult.of(self.name, [
            CheckResult("terms", q.n_terms <= self.max_terms, f"{q.n_terms} terms (maximum {self.max_terms})", {"n_terms": q.n_terms}),
            CheckResult("bic", bic < base, f"BIC {_f(bic)} against {_f(base)} for the simpler model", {"bic": _f(bic), "baseline_bic": _f(base)}),
        ])


DEFAULT_VERIFIERS = (StatisticalPower(), MultipleTesting(), ParameterIdentifiability(), Stationarity(),
                     StructuralBreak(), BaselineDominance(), EconomicPlausibility(), TheoryComplexity())
