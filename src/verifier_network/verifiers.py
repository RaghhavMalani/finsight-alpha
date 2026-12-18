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
from .claim import POLICY_ALPHA, Claim, Parameter
from .ledger import fingerprint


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


def _f(x: float) -> float:
    return float(f"{x:.6g}")


def _horizon(c: Claim, n: int) -> tuple[int | None, str | None]:
    """The loss horizon the harness recorded for the claim's scope, never the claim's own.
    It must leave at least four origins per lag, or HAC and the SPA bootstrap degenerate."""
    if c.ledger is None:
        return None, "a ledger recording the loss horizon"
    h = c.ledger.loss_horizon
    if h > max(1, n // 4):
        return None, f"a loss horizon (ledger: {h}) of at most a quarter of the {n} origins"
    return h, None


def _data_matches(c: Claim, code: str, what: str, data: Any) -> tuple[list[CheckResult], list[str]]:
    """The claim's own data must be one the harness fingerprinted for this hypothesis."""
    if c.ledger is None:
        return [], [f"a ledger fingerprint of the claim's {what}"]
    want = c.ledger.fingerprint_sets.get(c.claim_id)
    if not want:
        return [], [f"the ledger's fingerprint of the claim's {what}"]
    ok = fingerprint(data) in want
    return [CheckResult(code, ok, f"the claim's {what} " + ("match" if ok else "differ from")
                        + " the data the ledger fingerprinted", {"recorded": len(want)})], []


def _baselines_match(c: Claim) -> tuple[list[CheckResult], list[str]]:
    """The claim's baselines must be exactly the baselines the harness fingerprinted in the ledger:
    the same names (none left out, none added) and the same per-origin losses."""
    L = c.ledger
    if L is None:
        return [], ["a ledger that recorded the baselines"]
    want = L.baselines
    if not want:
        return [], ["baseline losses recorded in the ledger (a producer's baselines alone are not graded)"]
    got = {k: fingerprint(v) for k, v in (c.baseline_losses or {}).items()}
    same = got == want
    return [CheckResult("baselines_match_ledger", same,
                        f"{len(got)} baselines " + ("match" if same else "differ from")
                        + f" the {len(want)} the ledger recorded", {"supplied": sorted(got), "ledger": sorted(want)})], []


# ----------------------------------------------------------------------------- power
@dataclass(frozen=True)
class StatisticalPower:
    """Power of a two-sided mean test at the declared smallest effect of interest (SESOI).

    Observed-effect ("post-hoc") power is never used. The declared n may not exceed the sample the
    ledger recorded for the claim. A null claim additionally needs its minimum detectable effect at
    80% power to be no larger than the SESOI.
    """

    min_power: float = 0.80
    min_n: int = 30
    name: str = "statistical_power"

    def verify(self, c: Claim) -> NetworkResult:
        missing = [k for k in ("n_obs", "smallest_effect_of_interest") if getattr(c, k) is None]
        if missing:
            return NetworkResult.not_measured(self.name, *missing)
        n, d = int(c.n_obs), abs(float(c.smallest_effect_of_interest))
        recorded = c.ledger.n_obs.get(c.claim_id) if c.ledger is not None else None
        if recorded is None:
            return NetworkResult.not_measured(self.name, "the sample size the ledger recorded for the claim")
        if n > recorded:
            return NetworkResult.of(self.name, [CheckResult(
                "n_obs_matches_ledger", False, f"declared n = {n}; the ledger recorded {recorded}",
                {"declared": n, "ledger": recorded})])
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

    Nothing the producer supplies alone can shrink a correction:
    - the family for Holm and BH is the ledger's recorded p-values, used only when the ledger has
      one for every hypothesis and the claim's own p matches its entry; otherwise Bonferroni with N;
    - a producer-supplied ``family_p_values`` is only cross-checked against the ledger;
    - a ledger is required whenever a search statistic is graded, and a claim missing from it fails;
    - the Sharpe is recomputed from ``returns`` and must match the claimed one and the ledger's;
      SR0 uses the ledger's recorded trial Sharpes, one per hypothesis. Fewer, or zero dispersion
      across N > 1 trials, is missing, never read as SR0 = 0;
    - SPA / Reality Check needs a loss column for every hypothesis.
    A check whose inputs are short is listed in ``missing``, never passed.
    """

    fdr: float = 0.10
    dsr_min: float = 0.95
    spa_block: int = 20
    spa_reps: int = 2000
    name: str = "multiple_testing"

    def verify(self, c: Claim) -> NetworkResult:
        L = c.ledger
        ledger_n = L.n_hypotheses if L is not None else None
        counts = [x for x in (ledger_n, c.n_hypotheses_declared,
                              len(c.family_p_values) if c.family_p_values else None) if x is not None]
        if not counts:
            return NetworkResult.not_measured(self.name, "ledger or n_hypotheses_declared")
        n = max(counts)
        # SPA and the deflated Sharpe correct within the scope's own ledger. Every hypothesis of the
        # related scopes (or a larger declared count) outside it is paid for by a Bonferroni factor.
        outside = 1 + max(0, n - (ledger_n or 0))
        checks: list[CheckResult] = []
        missing: list[str] = []
        ledger_p = L.p_values if L is not None else {}
        ledger_sr = L.sharpes if L is not None else {}
        ledger_fps = L.fingerprint_sets if L is not None else {}
        evaluated = L.evaluated if L is not None else set()
        if L is None:
            missing.append("a search ledger (a declared count alone cannot be checked)")
        else:
            known = {e["config"] for e in L.entries}
            checks.append(CheckResult("claim_in_ledger", c.claim_id in known,
                                      f"claim {c.claim_id[:40]!r} " + ("is" if c.claim_id in known else "is not")
                                      + " a recorded hypothesis", {"ledger": ledger_n}))
        if ledger_n is not None and c.n_hypotheses_declared is not None:
            checks.append(CheckResult("ledger_count", c.n_hypotheses_declared >= ledger_n,
                                      f"declared {c.n_hypotheses_declared} hypotheses; the ledger counted {ledger_n}",
                                      {"declared": c.n_hypotheses_declared, "ledger": ledger_n}))

        def matches_ledger(code: str, what: str, data: Any) -> None:
            if L is None:
                return  # already missing: a ledger
            ch, mi = _data_matches(c, code, what, data)
            checks.extend(ch)
            missing.extend(mi)

        if c.family_p_values is not None and ledger_p:
            same = set(c.family_p_values) == set(ledger_p) and all(
                math.isclose(float(c.family_p_values[k]), ledger_p[k], rel_tol=1e-9, abs_tol=1e-12) for k in ledger_p)
            checks.append(CheckResult("family_matches_ledger", same,
                                      "supplied family p-values " + ("match" if same else "differ from") + " the ledger",
                                      {"supplied": len(c.family_p_values), "ledger": len(ledger_p)}))
        if c.p_value is not None and L is not None:
            own = ledger_p.get(c.claim_id)
            if own is None:
                missing.append("the ledger's p-value for this claim (a producer's p alone is not graded)")
            else:
                checks.append(CheckResult("p_matches_ledger",
                                          math.isclose(own, float(c.p_value), rel_tol=1e-9, abs_tol=1e-12),
                                          f"claimed p {_f(c.p_value)}; the ledger recorded {_f(own)}",
                                          {"claimed": c.p_value, "ledger": own}))
                if evaluated <= set(ledger_p) and len(ledger_p) >= n:
                    adj = stats.holm(ledger_p)[c.claim_id]
                    q = stats.bh_qvalues(ledger_p)[c.claim_id]
                    basis = f"Holm across the ledger's {len(ledger_p)} recorded p-values"
                else:
                    adj, q = min(1.0, own * n), None
                    basis = f"Bonferroni with N = {n} (the ledger does not hold every hypothesis's p)"
                checks.append(CheckResult("fwer", adj < c.alpha, f"adjusted p {_f(adj)} ({basis})",
                                          {"raw_p": c.p_value, "adjusted_p": _f(adj), "n_hypotheses": n}))
                if q is not None:
                    checks.append(CheckResult("fdr", q < self.fdr, f"BH q {_f(q)} against {self.fdr}", {"q": _f(q)}))
        if c.sharpe is not None:
            if c.returns is None or len(c.returns) < 3:
                missing.append("returns of the selected trial (the Sharpe is recomputed from them)")
            else:
                r = np.asarray(c.returns, dtype=float)
                sr = float(r.mean() / r.std(ddof=1))
                checks.append(CheckResult("sharpe_matches_returns",
                                          abs(sr - float(c.sharpe)) <= max(0.01 * abs(sr), 1e-6),
                                          f"claimed per-period Sharpe {_f(c.sharpe)}; recomputed {_f(sr)}",
                                          {"claimed": _f(c.sharpe), "recomputed": _f(sr)}))
                matches_ledger("returns_match_ledger", "returns", r)  # catches tiled or trimmed returns
                own = ledger_sr.get(c.claim_id)
                if own is not None:
                    checks.append(CheckResult("sharpe_matches_ledger", abs(own - sr) <= max(0.01 * abs(sr), 1e-6),
                                              f"recomputed Sharpe {_f(sr)}; the ledger recorded {_f(own)}",
                                              {"ledger": _f(own), "recomputed": _f(sr)}))
                if c.trial_sharpes is not None and ledger_sr:
                    supplied = sorted(float(x) for x in c.trial_sharpes)
                    same = len(supplied) == len(ledger_sr) and all(
                        math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12) for a, b in zip(supplied, sorted(ledger_sr.values())))
                    checks.append(CheckResult("trial_sharpes_match_ledger", same,
                                              "supplied trial Sharpes " + ("match" if same else "differ from") + " the ledger",
                                              {"supplied": len(supplied), "ledger": len(ledger_sr)}))
                trials = [ledger_sr[k] for k in sorted(evaluated) if k in ledger_sr]
                lacking = sorted(evaluated - set(ledger_sr))
                if L is None:
                    pass  # already missing: a ledger
                elif lacking:
                    missing.append(f"a recorded Sharpe for every evaluated hypothesis ({len(lacking)} lack one)")
                elif ledger_n > 1 and len(trials) < 2:
                    missing.append("at least two recorded trial Sharpes for a search of N > 1")
                elif ledger_n > 1 and float(np.var(trials, ddof=1)) <= 0:
                    missing.append("dispersion of the trial Sharpes (all identical across N > 1 trials)")
                else:
                    # Variance from every evaluated trial; N counts failed fits too (conservative).
                    ds = stats.deflated_sharpe(sr, trials or [sr], ledger_n, r)
                    dsr = 1.0 - min(1.0, (1.0 - ds["dsr"]) * outside)
                    checks.append(CheckResult("deflated_sharpe", dsr >= self.dsr_min,
                                              f"deflated Sharpe {_f(dsr)}; SR0 {_f(ds['sr0'])} per period over the "
                                              f"scope's N = {ledger_n}, Bonferroni factor {outside} for N = {n}",
                                              {k_: _f(v) for k_, v in ds.items()}
                                              | {"dsr_adjusted": _f(dsr), "outside_factor": outside, "n_hypotheses": n}))
        if c.model_losses is not None:
            matches_ledger("losses_match_ledger", "per-origin losses", c.model_losses)
        if c.trial_losses is not None:
            cols = np.asarray(c.trial_losses, dtype=float)
            if cols.ndim != 2 or cols.shape[1] < 1:
                missing.append("trial_losses as an (origins, trials) matrix")
            elif not c.baseline_losses:
                missing.append("baseline_losses (SPA compares every tried model with the best naive baseline)")
            elif L is not None:
                lacking = sorted(k for k in evaluated if not ledger_fps.get(k))
                if lacking:
                    missing.append(f"a loss fingerprint for every evaluated hypothesis ({len(lacking)} lack one)")
                else:
                    owner = {fp: k for k in evaluated for fp in ledger_fps[k]}
                    mapped = [owner.get(fingerprint(cols[:, j])) for j in range(cols.shape[1])]
                    same = None not in mapped and len(set(mapped)) == len(mapped) == len(evaluated)
                    checks.append(CheckResult("loss_columns_match_ledger", same,
                                              f"{cols.shape[1]} loss columns " + ("are" if same else "are not")
                                              + f" exactly the {len(evaluated)} evaluated trials in the ledger",
                                              {"columns": int(cols.shape[1]), "evaluated": len(evaluated)}))
                    b_checks, b_missing = _baselines_match(c)
                    checks += b_checks
                    missing += b_missing
                    h, h_missing = _horizon(c, cols.shape[0])
                    if h_missing:
                        missing.append(h_missing)
                    best = int(np.argmin(cols.mean(axis=0)))
                    is_best = same and mapped[best] == c.claim_id
                    if same and not is_best:
                        # SPA tests the family's best model; it cannot approve another one.
                        missing.append("SPA evidence for this model: it is not the lowest-loss model tried, "
                                       "and SPA tests only that one")
                    if same and is_best and h is not None and b_checks and all(k.passed for k in b_checks):
                        base = min(c.baseline_losses.values(), key=lambda a: float(np.mean(a)))
                        block = min(max(self.spa_block, h), max(1, cols.shape[0] // 4))
                        p = stats.spa_pvalue(base, cols, block=block, reps=self.spa_reps)
                        adj = min(1.0, p * outside)
                        checks.append(CheckResult("spa", adj < c.alpha, f"SPA p {_f(p)} over {cols.shape[1]} tried "
                                                  f"models; {_f(adj)} after a factor {outside} for N = {n}",
                                                  {"spa_p": _f(p), "spa_p_adjusted": _f(adj), "outside_factor": outside,
                                                   "n_hypotheses": n, "models": int(cols.shape[1]), "block": block}))
        significance = {"fwer", "deflated_sharpe", "spa"}
        if not significance & {k.code for k in checks}:
            # Bookkeeping checks alone (counts, ledger matches) never make a pass: a significance
            # check must have run, for a search of any size.
            missing.append(f"a significance check (a ledger p with Holm/Bonferroni, deflated Sharpe or SPA) "
                           f"over N = {n}")
        return NetworkResult.of(self.name, checks, missing)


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
    """ADF rejects a unit root and KPSS does not reject level stationarity.

    The series must be one the harness fingerprinted for the claim. ADF (a rejection) uses the
    claim's alpha; KPSS (stability is *not* rejecting) uses the policy alpha, since a stricter
    alpha would make it looser. statsmodels clips the KPSS p to [0.01, 0.10].
    """

    min_n: int = 50
    name: str = "stationarity"

    def verify(self, c: Claim) -> NetworkResult:
        if c.series is None:
            return NetworkResult.not_measured(self.name, "series")
        x = np.asarray(c.series, dtype=float)
        if len(x) < self.min_n:
            return NetworkResult.not_measured(self.name, f"series of at least {self.min_n} points")
        checks, missing = _data_matches(c, "series_matches_ledger", "series", x)
        if missing or not all(k.passed for k in checks):
            return NetworkResult.of(self.name, checks, missing)
        r = stats.unit_root(x)
        checks.append(CheckResult("adf", r["adf_p"] < c.alpha, f"ADF p {_f(r['adf_p'])} (unit root rejected below alpha)",
                                  {"adf_p": _f(r["adf_p"])}))
        # A fail-to-reject test: a smaller alpha would be looser, so it is graded at the policy alpha.
        checks.append(CheckResult("kpss", r["kpss_p"] > POLICY_ALPHA,
                                  f"KPSS p {_f(r['kpss_p'])} (stationarity kept above {POLICY_ALPHA}; p clipped to [0.01, 0.10])",
                                  {"kpss_p": _f(r["kpss_p"])}))
        return NetworkResult.of(self.name, checks)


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
        if q not in stats.QLR_CRIT_5PCT or POLICY_ALPHA != 0.05:
            return NetworkResult.not_measured(self.name, "QLR critical value for this q at the policy alpha")
        pre, missing = _data_matches(c, "series_matches_ledger", "series", y)
        if missing or not all(k.passed for k in pre):
            return NetworkResult.of(self.name, pre, missing)
        # Both are fail-to-reject tests, graded at the policy alpha whatever the claim's alpha.
        sf = stats.sup_f(y, x)
        crit = stats.QLR_CRIT_5PCT[q]
        cp = stats.cusum(y, x)
        return NetworkResult.of(self.name, pre + [
            CheckResult("qlr", sf["sup_f"] < crit, f"sup-F {_f(sf['sup_f'])} vs 5% critical {crit} (q = {q})",
                        {"sup_f": _f(sf["sup_f"]), "break_index": sf["break_index"], "critical": crit}),
            CheckResult("cusum", cp > POLICY_ALPHA, f"CUSUM p {_f(cp)}", {"cusum_p": _f(cp)}),
        ])


# ----------------------------------------------------------------------------- baselines
@dataclass(frozen=True)
class BaselineDominance:
    """Lower mean loss than every naive baseline, significant by Diebold–Mariano (HAC, HLN).

    The model's losses and every baseline's must be the ones the harness fingerprinted in the
    ledger, so a weakened baseline (or a dropped strong one) cannot be swapped in.
    """

    name: str = "baseline_dominance"

    def verify(self, c: Claim) -> NetworkResult:
        if c.model_losses is None or not c.baseline_losses:
            return NetworkResult.not_measured(self.name, "model_losses and baseline_losses")
        checks, missing = _baselines_match(c)
        m = np.asarray(c.model_losses, dtype=float)
        ch, mi = _data_matches(c, "model_losses_match_ledger", "per-origin losses", m)
        checks += ch
        missing += mi
        if missing or not all(k.passed for k in checks):
            return NetworkResult.of(self.name, checks, missing)
        h, h_missing = _horizon(c, len(m))
        if h_missing:
            return NetworkResult.of(self.name, checks, missing + [h_missing])
        for name, base in sorted(c.baseline_losses.items()):
            b = np.asarray(base, dtype=float)
            if b.shape != m.shape:
                checks.append(CheckResult(f"beats:{name}", False, f"baseline {name} is not aligned with the model losses",
                                          {"model": list(m.shape), "baseline": list(b.shape)}))
                continue
            dm = stats.diebold_mariano(m, b, h)
            ok = dm["mean_diff"] < 0 and math.isfinite(dm["p"]) and dm["p"] < c.alpha
            checks.append(CheckResult(f"beats:{name}", ok, f"mean loss diff {_f(dm['mean_diff'])}, DM p {_f(dm['p'])}",
                                      {k: _f(v) for k, v in dm.items()}))
        return NetworkResult.of(self.name, checks, missing)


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

