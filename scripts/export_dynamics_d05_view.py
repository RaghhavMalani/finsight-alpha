"""Export the D0.5 Theory Tournament view: the only bridge from the frozen D0.5 evidence to the UI.

Inputs, read-only:
  - the frozen ``eval/dynamics_d05/**`` and ``docs/dynamics-d0-5-results.md``, after
    ``scripts/verify_dynamics_d0_5.py`` (anchored) has accepted them;
  - for the realized-volatility sections only (phase space, observed supports, percentiles and the
    holdout histogram), the licensed published inputs, read through
    ``src.dynamics_d05.data.load_published`` and admitted only if
    ``derived_publication_license(dataset_key, None)`` is ACTIVE with ``publish_derived``.

Nothing is read from the local-only scope. No raw return is written: every published number is a
fitted parameter from the frozen files, a closed-form function of those parameters, a frozen
statistic, or a realized-volatility quantity derived from the licensed series.

The output is content addressed and deterministic (sorted keys, fixed rounding, no clocks):

    frontend-v2/src/dynamics05/data/d05-view.<sha16>.json   (imported by Vite with ?url)
    frontend-v2/src/dynamics05/d05-pin.generated.ts           (file name, SHA-256, bytes)

    python scripts/export_dynamics_d05_view.py           # verify, build, write
    python scripts/export_dynamics_d05_view.py --check   # exit 1 if the committed files drifted
    python scripts/export_dynamics_d05_view.py --check-frozen   # less, but without the licensed inputs
"""
from __future__ import annotations

import math
import re
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any

import json

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import verify_dynamics_d0_5 as verifier  # noqa: E402
from src.data.license_policy import derived_publication_license  # noqa: E402
from src.dynamics_d05 import spec  # noqa: E402
from src.dynamics_d05.preregistration import normalized_sha256  # noqa: E402
from src.dynamics_d05.splits import make_plan  # noqa: E402
from src.dynamics_d05.target import admissible_origins, ewma_variance, forward_variance, trailing_variance  # noqa: E402
from src.truth.contracts import canonical_hash  # noqa: E402

FRONTEND = ROOT / "frontend-v2"
# Not under public/: that tree holds only reviewed publications. Imported with ?url, Vite emits it
# as a same-origin hashed asset (the Global Eye projection pattern, scripts/export_geo_projection.py).
OUT_DIR = FRONTEND / "src" / "dynamics05" / "data"
PIN = FRONTEND / "src" / "dynamics05" / "d05-pin.generated.ts"
SCHEMA = "dynamics-d05-view/1"
MAX_BYTES = 1_500_000
EVAL = "eval/dynamics_d05"
RESULTS_DOC = "docs/dynamics-d0-5-results.md"
SOURCE_FILES = (
    f"{EVAL}/freeze.json",
    f"{EVAL}/holdout-report.json",
    f"{EVAL}/development-report.json",
    f"{EVAL}/holdout-us_market.json",
    f"{EVAL}/holdout-in_market.json",
    f"{EVAL}/development-us_market.json",
    f"{EVAL}/development-in_market.json",
    f"{EVAL}/prospective-registration.json",
    f"{EVAL}/input-manifest.json",
    RESULTS_DOC,
)
THIN = 5  # phase-space thinning: every 5th admissible origin
LAG = spec.HORIZON  # delay-embedding lag, sessions
FP_TIMES = tuple(range(0, 61, 5))  # Fokker-Planck frames, sessions
FP_PERCENTILES = (10, 50, 90)
GRID = 61  # landscape grid points per model
FP_GRID = 101
HIST_BINS = 30
SWEEP = 41
KERNEL_T = tuple(range(0, 61))
OFFSPRING_K = tuple(range(0, 11))
SIG = 10  # significant digits kept for every float


class ExportError(RuntimeError):
    pass


def r(x: float, sig: int = SIG) -> float:
    """Round to ``sig`` significant digits so the bytes do not depend on the last float bit."""
    x = float(x)
    if not math.isfinite(x):
        raise ExportError("non-finite value in the export")
    if x == 0.0:
        return 0.0
    out = float(f"{x:.{sig}g}")
    return 0.0 if out == 0.0 else out


def rl(xs, sig: int = SIG) -> list[float]:
    return [r(x, sig) for x in xs]


def _load(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------- gate

def verified_evidence() -> dict[str, Any]:
    """Run the anchored D0.5 verifier; refuse to export from evidence it does not accept."""
    try:
        result = verifier.verify(ROOT)
    except (verifier.VerificationError, KeyError, FileNotFoundError, ValueError) as error:
        raise ExportError(f"verify_dynamics_d0_5 rejected the evidence: {type(error).__name__}: {error}") from error
    if not (result.get("valid") is True and result.get("anchored") is True
            and result.get("freeze_sha256") == verifier.EXPECTED_FREEZE_SHA256):
        raise ExportError("verify_dynamics_d0_5 did not return an anchored, valid result")
    return result


def source_hashes(freeze: dict[str, Any]) -> dict[str, str]:
    """LF-normalized SHA-256 of every frozen file the export reads; each must equal the freeze."""
    out = {}
    for rel in SOURCE_FILES:
        digest = normalized_sha256(ROOT / rel)
        if rel != f"{EVAL}/freeze.json" and freeze["files"].get(rel) != digest:
            raise ExportError("source file differs from the freeze: " + rel)
        out[rel] = digest
    return out


# --------------------------------------------------------------------------------- scoreboard

def local_only_agreement() -> dict[str, Any]:
    """The preregistered local-only replication publishes agree/disagree only (results doc)."""
    text = (ROOT / RESULTS_DOC).read_text(encoding="utf-8")
    section = text.split("## Local-only replication", 1)[1].split("\n## ", 1)[0]
    found = {}
    for sid, pattern in (("us_market", r"US market factor vs local-only SPY:\*\* the labels \*\*(agree|disagree)\*\*"),
                         ("in_market", r"India market factor vs local-only NIFTY 50:\*\* the labels \*\*(agree|disagree)\*\*")):
        m = re.search(pattern, section)
        if not m:
            raise ExportError("local-only agreement not found for " + sid)
        found[sid] = m.group(1).upper()
    return {
        "series": found,
        "source": RESULTS_DOC + " (Local-only replication)",
        "comparison": {"us_market": "local-only SPY (Yahoo Finance via yfinance)",
                       "in_market": "local-only NIFTY 50 (Yahoo Finance via yfinance)"},
        "note": "Inputs and results stay outside the repository; only whether the labels agree is published.",
    }


NEAR_RULE = ("NEAR_THRESHOLD when |alpha - Holm SPA p| <= 2 Monte Carlo SEs of the Holm p. A display note "
             "about bootstrap noise only; the preregistered label is not changed.")


def near_threshold(verdicts: dict[str, Any]) -> dict[str, Any]:
    """How far each Holm-adjusted SPA p sits from alpha, against its own bootstrap Monte Carlo noise.

    The SPA p is a bootstrap fraction (count / reps), so its Monte Carlo SE is sqrt(p(1-p)/reps);
    Holm multiplies the raw p by (m - rank), so the SE of the adjusted p scales by the same factor.
    """
    raw = {sid: float(verdicts[sid]["spa_p"]) for sid in spec.SERIES}
    order = sorted(raw, key=lambda k: raw[k])
    m, reps, alpha = len(order), spec.BOOTSTRAP_REPS, spec.SPA_ALPHA
    text = (ROOT / RESULTS_DOC).read_text(encoding="utf-8")
    out: dict[str, Any] = {"rule": NEAR_RULE, "source": RESULTS_DOC + " (Margin and bootstrap noise)", "series": {}}
    for rank, sid in enumerate(order):
        mult = m - rank
        p, p_holm = raw[sid], float(verdicts[sid]["spa_p_holm"])
        own = round(min(1.0, mult * p), 4)
        if abs(p_holm - own) > 1e-12:
            # The SE below is mult x SE(own raw p); it is only valid when this series sets its own
            # Holm value. If the running max came from another series, refuse rather than mislabel.
            raise ExportError(f"{sid}: Holm SPA p {p_holm} is not its own step-down product {own}")
        se = math.sqrt(p * (1.0 - p) / reps)
        margin = alpha - p_holm
        near = abs(margin) <= 2.0 * mult * se
        if near and f"{p_holm:.4f}" not in text:
            raise ExportError(sid + ": near-threshold p is not discussed in the results doc")
        out["series"][sid] = {
            "alpha": alpha,
            "spa_p": p,
            "spa_p_holm": p_holm,
            "holm_multiplier": mult,
            "reps": reps,
            "count": round(p * reps),
            "count_cut": round(alpha / mult * reps),
            "margin": r(margin),
            "mc_se": r(se),
            "mc_se_holm": r(mult * se),
            "near": near,
        }
    return out


def scoreboard(report: dict[str, Any], dev_report: dict[str, Any]) -> dict[str, Any]:
    final = report["final"]
    out: dict[str, Any] = {
        "general": final["general"],
        "general_rule": final["general_rule"],
        "block": spec.BOOTSTRAP_BLOCK,
        "mcs_alpha": spec.MCS_ALPHA,
        "spa_alpha": spec.SPA_ALPHA,
        "reps": spec.BOOTSTRAP_REPS,
        "multiplicity": spec.MULTIPLICITY,
        "nominal_coverage": spec.NOMINAL_COVERAGE,
        "coverage_ci": spec.COVERAGE_CI,
        "series": {},
    }
    for sid in spec.SERIES:
        hold = _load(f"{EVAL}/holdout-{sid}.json")
        dev = _load(f"{EVAL}/development-{sid}.json")
        verdict = final["verdicts"][sid]
        if dev_report["series"][sid]["selected"] != hold["finalists"]:
            raise ExportError(sid + ": development report and holdout finalists differ")
        roles: dict[str, list[str]] = {}
        for family, cid in sorted(hold["finalists"].items()):
            roles.setdefault(cid, []).append("finalist:" + family)
        roles.setdefault(hold["benchmark"], []).append("benchmark")
        rows = []
        for cid, row in hold["results"].items():
            cov = row["coverage"]
            fam = row["family"]
            stab = dev["results"][cid]["fold_stability"]
            cal_key = "benchmark" if cid == hold["benchmark"] and fam not in hold["finalists"] else "finalist:" + fam
            rows.append({
                "config": cid,
                "family": fam,
                "roles": roles[cid],
                "qlike": row["qlike"],
                "rmse_vol": row["rmse_vol"],
                "mcs_p": hold["mcs"]["pvalues"][cid],
                "in_mcs": cid in hold["mcs"]["included"],
                "coverage": cov["empirical"],
                "coverage_ci": cov["ci"],
                "calibration": hold["labels"]["calibration"][cal_key],
                "stability": hold["labels"]["stability"].get(fam, "NOT_AVAILABLE"),
                "beats_benchmark_folds": stab["beats_benchmark_folds"],
                "folds": stab["folds"],
                "dev_qlike": dev["results"][cid]["qlike"],
                "n": row["n"],
            })
        rows.sort(key=lambda x: (x["qlike"], x["config"]))
        sens = {}
        for block in spec.SENSITIVITY_BLOCKS:
            mcs = hold["mcs"] if block == spec.BOOTSTRAP_BLOCK else hold["sensitivity"][f"mcs@{block}"]
            spa = hold["spa"] if block == spec.BOOTSTRAP_BLOCK else hold["sensitivity"][f"spa@{block}"]
            sens[str(block)] = {
                "decisive": block == spec.BOOTSTRAP_BLOCK,
                "spa_p": spa["pvalues"]["consistent"],
                "benchmark_mcs_p": mcs["pvalues"][hold["benchmark"]],
                "mcs_excluded": sorted(mcs["excluded"]),
            }
        out["series"][sid] = {
            "label": verdict["label"],
            "spa_p": verdict["spa_p"],
            "spa_p_holm": verdict["spa_p_holm"],
            "benchmark_mcs_p": verdict["benchmark_mcs_p"],
            "benchmark_mcs_p_holm": verdict["benchmark_mcs_p_holm"],
            "benchmark": hold["benchmark"],
            "superior_set_basis": verdict["superior_set_basis"],
            "theory_vs_har": hold["labels"]["theory_vs_har"],
            "stability_note": hold["labels"]["stability_note"],
            "rows": rows,
            "sensitivity": sens,
        }
    return out


# ------------------------------------------------------------------------------ model sections

def _models(reg: dict[str, Any], sid: str) -> dict[str, dict[str, Any]]:
    entry = reg["series"][sid]
    return {fam: entry["models"][cid] for fam, cid in entry["finalists"].items()}


def _poly(coefficients: list[float]):
    c = [float(x) for x in coefficients]
    f = lambda z: sum(ck * z ** k for k, ck in enumerate(c))  # noqa: E731
    df = lambda z: sum(k * ck * z ** (k - 1) for k, ck in enumerate(c) if k)  # noqa: E731
    return c, f, df


def fixed_points(coefficients: list[float], zmin: float, zmax: float) -> list[dict[str, Any]]:
    """Real roots of p(z) - z for the SINDy map, with |p'(z*)| and support/clip membership."""
    c, _, df = _poly(coefficients)
    g = list(c)
    g[1] -= 1.0
    while len(g) > 1 and g[-1] == 0.0:
        g.pop()
    if len(g) == 1:
        return []
    roots = np.roots(list(reversed(g)))
    out = []
    for z in sorted(float(x.real) for x in roots if abs(x.imag) < 1e-12):
        slope = df(z)
        out.append({
            "z": z,
            "slope": slope,
            "stable": abs(slope) < 1.0,
            "in_support": zmin <= z <= zmax,
            "in_clip": zmin - 0.5 <= z <= zmax + 0.5,
        })
    return out


def _fp_row(fp: dict[str, Any], m: float, s: float) -> dict[str, Any]:
    x = m + s * fp["z"]
    return {"z": r(fp["z"]), "log_var": r(x), "vol": r(math.exp(0.5 * x)), "slope": r(fp["slope"]),
            "abs_slope": r(abs(fp["slope"])), "stable": fp["stable"], "in_support": fp["in_support"],
            "in_clip": fp["in_clip"]}


def regime(reg: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for sid in spec.SERIES:
        model = _models(reg, sid)["sindy"]
        p = model["parameters"]
        c = [float(x) for x in p["coefficients"]]
        zmin, zmax, m, s = float(p["zmin"]), float(p["zmax"]), float(p["m"]), float(p["s"])
        se = float(p["persistence_se_hac"])
        linear = p["nonlinear_terms"] == 0
        lo, hi = c[1] - 1.96 * se, c[1] + 1.96 * se
        sweep = []
        for i in range(SWEEP):
            c1 = lo + (hi - lo) * i / (SWEEP - 1)
            cc = list(c)
            cc[1] = c1
            fps = fixed_points(cc, zmin, zmax)
            sweep.append({"c1": r(c1), "fixed_points": [_fp_row(f, m, s) for f in fps]})
        fitted = [_fp_row(f, m, s) for f in fixed_points(c, zmin, zmax)]
        counts = {len([f for f in row["fixed_points"] if f["in_support"]]) for row in sweep}
        stab = {tuple(f["stable"] for f in row["fixed_points"] if f["in_support"]) for row in sweep}
        bif = len(counts) > 1 or len(stab) > 1
        out[sid] = {
            "config": reg["series"][sid]["finalists"]["sindy"],
            "map": "z' = c0 + c1 z + c2 z^2 + ... (one 20-session step); output clipped to [zmin - 0.5, zmax + 0.5]",
            "state": "z = (ln v - m) / s, v = annualized trailing 20-session variance (decimal^2); m, s from the training transitions",
            "coefficients": rl(c),
            "feature_names": p["feature_names"],
            "m": r(m), "s": r(s), "zmin": r(zmin), "zmax": r(zmax),
            "c1": r(c[1]),
            "c1_se_hac": r(se),
            "se_basis": ("persistence_se_hac from src/dynamics_d05/contenders.py: Newey-West (20 lags) SE of the OLS "
                         "slope of z_next on [1, z]; for a nonlinear map it is the linear-term reference, not the SE of "
                         "c1 inside the selected polynomial"),
            "interval": [r(lo), r(hi)],
            "interval_rule": "c1 +/- 1.96 SE (HAC); a counterfactual sweep around the fitted point, other coefficients held",
            "linear": linear,
            "nonlinear_terms": p["nonlinear_terms"],
            "fitted_fixed_points": fitted,
            "sweep": sweep,
            "bifurcation_in_interval": bif,
            "statement": ("The selected map is linear AR(1): exactly one fixed point, so no bifurcation is possible."
                          if linear else
                          ("The number or stability of fixed points inside the fitted support changes within the interval."
                           if bif else
                           "Inside the fitted support the number and stability of fixed points do not change across the interval.")),
        }
    return out


def hawkes(reg: dict[str, Any]) -> dict[str, Any]:
    lower = math.exp(-2.3)
    series = {}
    for sid in spec.SERIES:
        model = _models(reg, sid)["hawkes"]
        p = model["parameters"]
        mu, alpha, beta = float(p["mu"]), float(p["alpha"]), float(p["beta"])
        n = alpha / beta
        if abs(n - float(p["branching"])) > 1e-12:
            raise ExportError(sid + ": branching ratio does not equal alpha / beta")
        at_bound = abs(math.log(beta) - (-2.3)) < 1e-9
        series[sid] = {
            "config": reg["series"][sid]["finalists"]["hawkes"],
            "mu": r(mu), "alpha": r(alpha), "beta": r(beta), "branching": r(n),
            "threshold_abs_log_return": r(float(p["threshold"])),
            "quantile": model["config"]["quantile"],
            "cascade_size": r(1.0 / (1.0 - n)),
            "stationary_rate": r(mu / (1.0 - n)),
            "half_life_sessions": r(math.log(2.0) / beta),
            "kernel": {"t": list(KERNEL_T), "phi": [r(alpha * math.exp(-beta * t)) for t in KERNEL_T]},
            "offspring": {"k": list(OFFSPRING_K), "n_k": [r(n ** k) for k in OFFSPRING_K]},
            "beta_lower_bound": r(lower),
            "beta_at_lower_bound": at_bound,
            "decay_identified": not at_bound,
            "decay_note": ("beta equals exp(-2.3), the lower bound of the frozen estimator's log-decay box "
                           "[-2.3, 2.3] (src/dynamics/hawkes_identifiability.py): the decay is not identified. "
                           "n = alpha / beta and 1 / (1 - n) are computed at this bound-constrained beta and inherit it.")
            if at_bound else "beta is inside the estimator's box",
        }
    return {
        "units": {"time": "session", "mu": "events per session", "alpha": "events per session per event",
                  "beta": "per session", "threshold": "|ln(1 + R)| (decimal log return)"},
        "events": "large-move exceedances: |r_t| above the training-sample quantile",
        "model": "univariate exponential Hawkes per series; phi(t) = alpha exp(-beta t); n = alpha / beta",
        "series": series,
        "cross_edges": [
            {"from": "us_market", "to": "in_market", "status": "not estimated"},
            {"from": "in_market", "to": "us_market", "status": "not estimated"},
        ],
        "cross_note": "Each series is a separate univariate fit. No cross-series contagion is estimated.",
    }


# ------------------------------------------------------------------------------ data sections

def licensed_series(manifest: dict[str, Any]) -> dict[str, Any]:
    from src.dynamics_d05.data import load_published

    out = {}
    for sid in spec.SERIES:
        record = next(x for x in manifest["published"] if x["series_id"] == sid)
        licence = derived_publication_license(record["dataset_key"], None)
        if licence.get("status") != "ACTIVE" or "publish_derived" not in licence.get("permitted_uses", []):
            raise ExportError(f"{sid}: {record['dataset_key']} is not ACTIVE with publish_derived")
        series = load_published(sid, manifest)
        if series.local_only:
            raise ExportError(sid + ": local-only series refused")
        out[sid] = (series, licence, record)
    return out


def _range(values: np.ndarray) -> tuple[float, float]:
    v = values[np.isfinite(values)]
    return float(v.min()), float(v.max())


def data_sections(reg: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    loaded = licensed_series(manifest)
    phase, landscape, fokker, licences = {}, {}, {}, {}
    for sid, (series, licence, record) in loaded.items():
        r_all = series.log_returns
        dates = series.dates
        plan = make_plan(len(r_all))
        entry = reg["series"][sid]
        fit = entry["fit_window"]
        train = plan.holdout.train
        hold = plan.holdout.test
        # The plan must be the one the registration's fit used.
        if (len(train) != fit["n_training_origins"] or dates[int(train[0])] != fit["first_training_origin"]
                or dates[int(train[-1])] != fit["last_training_origin"]
                or plan.dev_last_return_index + 1 != fit["n_returns_used"]
                or dates[int(hold[0])] != entry["stage2_holdout_window"]["first_origin"]
                or dates[int(hold[-1])] != entry["stage2_holdout_window"]["last_origin"]):
            raise ExportError(sid + ": make_plan differs from the registered fit window")
        r_fit = r_all[: plan.dev_last_return_index + 1]
        tv_fit = trailing_variance(r_fit, spec.HORIZON)
        y_fit = forward_variance(r_fit)[train]
        models = _models(reg, sid)

        # Training transitions as the sealed contenders see them (log variance).
        x_train = np.log(np.maximum(tv_fit[train], 1e-6))
        nxt_train = np.log(np.maximum(y_fit, 1e-6))
        sp = models["sindy"]["parameters"]
        if abs(float(x_train.mean()) - sp["m"]) > 1e-9 or abs(float(x_train.std()) - sp["s"]) > 1e-9:
            raise ExportError(sid + ": recomputed SINDy standardisation differs from the registration")

        # Phase space: log RV20 = 0.5 ln(trailing variance), delay 20, every 5th origin.
        tv_all = trailing_variance(r_all, spec.HORIZON)
        log_rv = 0.5 * np.log(np.maximum(tv_all, 1e-6))
        origins = admissible_origins(len(r_all))
        dev_set = set(int(t) for t in origins if t <= plan.holdout.test[0] - spec.PURGE - spec.EMBARGO - 1)
        hold_set = set(int(t) for t in hold)
        points, shown = [], {0: 0, 1: 0}
        for i, t in enumerate(origins):
            t = int(t)
            if i % THIN:
                continue
            cls = 0 if t in dev_set else 1 if t in hold_set else None
            if cls is None:
                continue
            shown[cls] += 1
            points.append([dates[t], r(log_rv[t], 6), r(log_rv[t - LAG], 6), r(log_rv[t - 2 * LAG], 6), cls])
        phase[sid] = {
            "points": points,
            "n_development": len(dev_set),
            "n_holdout": len(hold_set),
            "n_gap": int(len(origins) - len(dev_set) - len(hold_set)),
            "shown_development": shown[0],
            "shown_holdout": shown[1],
            "first_origin": dates[int(origins[0])],
            "last_origin": dates[int(origins[-1])],
        }

        # Observed supports (training transitions) for the models without a recorded support.
        ou_lo, ou_hi = _range(np.concatenate([x_train, nxt_train]))
        v_proxy = np.maximum(ewma_variance(r_fit, 0.94)[train], 1e-6)
        he_lo, he_hi = _range(np.concatenate([v_proxy, y_fit]))

        ou = models["ou"]["parameters"]
        th, mu, sig = float(ou["theta"]), float(ou["mu"]), float(ou["sigma"])
        xs = np.linspace(ou_lo, ou_hi, GRID)
        u_ou = th * (xs - mu) ** 2 / 2
        hp = models["heston"]["parameters"]
        kappa, theta_v = float(hp["kappa"]), float(hp["theta"])
        vs = np.linspace(he_lo, he_hi, GRID)
        u_he = kappa * (vs - theta_v) ** 2 / 2
        c, f, _ = _poly(sp["coefficients"])
        zs = np.linspace(float(sp["zmin"]), float(sp["zmax"]), GRID)
        inc = np.array([f(z) - z for z in zs])
        u_si = -np.array([sum(ck * z ** (k + 1) / (k + 1) for k, ck in enumerate(c)) - z * z / 2 for z in zs])
        landscape[sid] = {
            "ou": {
                "config": entry["finalists"]["ou"],
                "state": "x = ln v, v = annualized trailing 20-session variance (decimal^2)",
                "drift": "theta (mu - x) per session",
                "potential": "U(x) = theta (x - mu)^2 / 2, per session, shifted so its minimum on the support is 0",
                "theta": r(th), "mu": r(mu), "sigma": r(sig),
                "minimum": r(mu), "minimum_in_support": ou_lo <= mu <= ou_hi,
                "support": [r(ou_lo), r(ou_hi)],
                "support_rule": "observed range of ln v over the registered fit's training transitions (x_t and x_t+20)",
                "grid": {"x": rl(xs), "u": rl(u_ou - u_ou.min()), "drift": rl(th * (mu - xs))},
            },
            "sindy": {
                "config": entry["finalists"]["sindy"],
                "state": "z = (ln v - m) / s (standardised)",
                "drift": "p(z) - z per 20-session step (the map's increment)",
                "potential": "U(z) = -integral of (p(z) - z) dz, shifted so its minimum on the support is 0",
                "coefficients": rl(c), "m": r(float(sp["m"])), "s": r(float(sp["s"])),
                "linear": sp["nonlinear_terms"] == 0,
                "shape": ("linear AR(1): the potential is a parabola" if sp["nonlinear_terms"] == 0
                          else "nonlinear map: the potential is a polynomial of degree " + str(len(c))),
                "support": [r(float(sp["zmin"])), r(float(sp["zmax"]))],
                "support_rule": "zmin..zmax recorded by the fit (training transitions)",
                "grid": {"x": rl(zs), "u": rl(u_si - u_si.min()), "drift": rl(inc)},
            },
            "heston": {
                "config": entry["finalists"]["heston"],
                "state": "v = annualized variance (decimal^2); the fit's state is the EWMA(0.94) proxy",
                "drift": "kappa (theta - v) per year (CIR mean equation; xi not estimated)",
                "potential": "U(v) = kappa (v - theta)^2 / 2, per year, shifted so its minimum on the support is 0",
                "kappa": r(kappa), "theta": r(theta_v), "persistence": r(float(hp["persistence"])),
                "minimum": r(theta_v), "minimum_in_support": he_lo <= theta_v <= he_hi,
                "support": [r(he_lo), r(he_hi)],
                "support_rule": "observed range of the EWMA(0.94) proxy and the target y over the training transitions",
                "grid": {"x": rl(vs), "u": rl(u_he - u_he.min()), "drift": rl(kappa * (theta_v - vs))},
            },
        }

        # Fokker-Planck: OU transition density from the 10/50/90th percentile states.
        x_obs = np.log(np.maximum(tv_all[origins], 1e-6))
        x0s = [float(np.percentile(x_obs, q)) for q in FP_PERCENTILES]
        realised = np.log(np.maximum(forward_variance(r_all)[hold], 1e-6))
        sd_inf = sig / math.sqrt(2 * th)
        lo_x = min(float(x_obs.min()), float(realised.min()), mu - 4 * sd_inf)
        hi_x = max(float(x_obs.max()), float(realised.max()), mu + 4 * sd_inf)
        grid = np.linspace(lo_x, hi_x, FP_GRID)
        frames = []
        for t in FP_TIMES:
            rows = []
            for x0 in x0s:
                mean = mu + (x0 - mu) * math.exp(-th * t)
                var = sig * sig * (1 - math.exp(-2 * th * t)) / (2 * th)
                dens = (None if t == 0 else
                        rl(np.exp(-(grid - mean) ** 2 / (2 * var)) / math.sqrt(2 * math.pi * var), 6))
                rows.append({"mean": r(mean), "var": r(var), "density": dens})
            frames.append({"t": t, "paths": rows})
        edges = np.linspace(lo_x, hi_x, HIST_BINS + 1)
        counts, _ = np.histogram(realised, bins=edges)
        width = (hi_x - lo_x) / HIST_BINS
        fokker[sid] = {
            "config": entry["finalists"]["ou"],
            "theta": r(th), "mu": r(mu), "sigma": r(sig),
            "state": "x = ln v, v = annualized trailing 20-session variance (decimal^2)",
            "x0_percentiles": list(FP_PERCENTILES),
            "x0": rl(x0s),
            "x0_vol": rl(math.exp(0.5 * x) for x in x0s),
            "x0_rule": "percentiles of ln v over every admissible origin of the sealed sample",
            "grid": rl(grid),
            "frames": frames,
            "stationary": {"mean": r(mu), "var": r(sd_inf ** 2),
                           "density": rl(np.exp(-(grid - mu) ** 2 / (2 * sd_inf ** 2)) / math.sqrt(2 * math.pi) / sd_inf, 6)},
            "holdout_histogram": {
                "edges": rl(edges), "counts": [int(k) for k in counts],
                "density": rl(counts / (len(realised) * width), 6), "n": int(len(realised)),
                "what": "realised ln y_t (forward 20-session annualized variance) at the 504 stage-2 holdout origins; "
                        "unconditional, so it is compared with the curves, not conditioned on x0",
            },
        }
        licences[sid] = {
            "dataset_key": record["dataset_key"],
            "status": licence["status"],
            "permitted_uses": licence["permitted_uses"],
            "attribution": licence.get("attribution"),
            "terms_url": licence.get("terms_url"),
            "basis": licence.get("basis"),
            "series_sha256": record["series_sha256"],
            "first_session": record["first_session"],
            "last_session": record["last_session"],
        }
    return {"phase": phase, "landscape": landscape, "fokker_planck": fokker, "licences": licences}


# ----------------------------------------------------------------------------------- assembly

def model_sections(reg: dict[str, Any], report: dict[str, Any], dev_report: dict[str, Any]) -> dict[str, Any]:
    """Everything computable from the frozen files alone (CI rebuilds and compares these)."""
    return {
        "scoreboard": scoreboard(report, dev_report),
        "near_threshold": near_threshold(report["final"]["verdicts"]),
        "local_only_replication": local_only_agreement(),
        "hawkes": hawkes(reg),
        "regime": regime(reg),
    }


def build() -> bytes:
    result = verified_evidence()
    freeze = _load(f"{EVAL}/freeze.json")
    hashes = source_hashes(freeze)
    reg = _load(f"{EVAL}/prospective-registration.json")
    report = _load(f"{EVAL}/holdout-report.json")
    dev_report = _load(f"{EVAL}/development-report.json")
    manifest = _load(f"{EVAL}/input-manifest.json")
    claim_flags = report["final"]["claim_flags"]
    if any(v is not False for v in claim_flags.values()):
        raise ExportError("a claim flag is not false")
    data = data_sections(reg, manifest)
    series = {}
    for sid in spec.SERIES:
        record = next(x for x in manifest["published"] if x["series_id"] == sid)
        series[sid] = {"label": record["label"], "proxy_for": record["proxy_for"],
                       "proxy_note": record["proxy_note"], "definition": record["definition"],
                       "licence": data["licences"][sid]}
    view = {
        "schema": SCHEMA,
        "generator": "scripts/export_dynamics_d05_view.py",
        "version": spec.VERSION,
        "status": {
            "label": "EXPLORATORY",
            "why": ("Deviation 2: the development and holdout runs did not limit BLAS to one thread as preregistered; "
                    "the GARCH finalist in every decisive test is not bit-reproducible, so every stage 2 verdict is "
                    "labelled exploratory."),
            "source": RESULTS_DOC + " (Deviations from the preregistration, 2)",
        },
        "evidence": {
            "verifier": "scripts/verify_dynamics_d0_5.py",
            "verified": result["valid"],
            "anchored": result["anchored"],
            "freeze_sha256": freeze["freeze_sha256"],
            "seal_sha256": freeze["seal_sha256"],
            "spec_sha256": freeze["spec_sha256"],
            "preregistration_sha256": freeze["preregistration_sha256"],
            "registration_sha256": reg["registration_sha256"],
            "hash_rule": freeze["hash_rule"],
            "files": hashes,
        },
        "claim_flags": claim_flags,
        "series_order": list(spec.SERIES),
        "series": series,
        "units": {
            "variance": "annualized variance, decimal^2 (252 sessions)",
            "log_var": "ln of annualized variance",
            "log_rv": "ln of annualized realized volatility = ln v / 2",
            "time": "trading sessions unless stated (Heston: years)",
        },
        "phase": {
            "definition": "delay embedding (x_t, x_t-20, x_t-40), x = ln RV20 = ln of annualized trailing 20-session realized volatility",
            "computed_by": "src/dynamics_d05/target.py trailing_variance on the licensed series",
            "classes": ["development", "holdout"],
            "class_rule": "src/dynamics_d05/splits.py make_plan: development origins and the 504 holdout origins; "
                          "the purge/embargo gap between them is in neither and is not drawn",
            "thinning": f"every {THIN}th admissible origin (index from the first admissible origin)",
            "rounding": "coordinates rounded to 6 significant digits",
            "caveat": "A picture of the data, not of a model. Holdout points are public history.",
            "series": data["phase"],
        },
        "landscape": {
            "caveat": "Potentials are defined only up to a constant and drawn only inside each model's support.",
            "series": data["landscape"],
        },
        "fokker_planck": {
            "model": "OU transition density N(mu + (x0 - mu) e^(-theta t), sigma^2 (1 - e^(-2 theta t)) / (2 theta))",
            "times": list(FP_TIMES),
            "caveat": "The density belongs to the model, not to the market.",
            "series": data["fokker_planck"],
        },
        **model_sections(reg, report, dev_report),
    }
    view["export_sha256"] = canonical_hash({k: v for k, v in view.items() if k != "export_sha256"})
    body = json.dumps(view, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(body) > MAX_BYTES:
        raise ExportError(f"export is {len(body)} bytes, over the {MAX_BYTES} limit")
    return body


def pin_text(name: str, digest: str, size: int) -> str:
    return (
        "// Generated by scripts/export_dynamics_d05_view.py. Do not edit; rerun the exporter.\n"
        f'import url from "./data/{name}?url";\n'
        "\n"
        "export const D05_VIEW_PIN = {\n"
        f'  file: "{name}",\n'
        "  url,\n"
        f'  sha256: "{digest}",\n'
        f"  bytes: {size},\n"
        f"  maxBytes: {MAX_BYTES},\n"
        "} as const;\n"
    )


def committed() -> tuple[Path, bytes] | None:
    files = sorted(OUT_DIR.glob("d05-view.*.json")) if OUT_DIR.exists() else []
    if len(files) != 1:
        return None
    return files[0], files[0].read_bytes()


def check_frozen() -> list[str]:
    """What can be checked without the licensed inputs: the pin, the source hashes, and every section built
    from the frozen files alone. The charts of the data itself need the inputs."""
    found = committed()
    if found is None:
        return [f"expected exactly one d05-view.<sha16>.json in {OUT_DIR}"]
    path, body = found
    digest, view, problems = sha256(body).hexdigest(), json.loads(body), []
    if path.name != f"d05-view.{digest[:16]}.json":
        problems.append(f"{path.name} does not hash to its name")
    if not PIN.exists() or PIN.read_bytes().replace(b"\r\n", b"\n") != pin_text(path.name, digest, len(body)).encode():
        problems.append(f"{PIN.name} does not pin {path.name}")
    if canonical_hash({k: v for k, v in view.items() if k != "export_sha256"}) != view["export_sha256"]:
        problems.append("export_sha256 does not match the page")
    if view["status"]["label"] != "EXPLORATORY" or not view["claim_flags"] or any(v is not False for v in view["claim_flags"].values()):
        problems.append("the page must be labelled exploratory, with every claim flag false")
    verified_evidence()
    if view["evidence"]["files"] != source_hashes(_load("eval/dynamics_d05/freeze.json")):
        problems.append("the page names other source files, or other hashes")
    fresh = model_sections(_load("eval/dynamics_d05/prospective-registration.json"), _load("eval/dynamics_d05/holdout-report.json"),
                           _load("eval/dynamics_d05/development-report.json"))
    for key, section in json.loads(json.dumps(fresh, sort_keys=True)).items():
        if view.get(key) != section:
            problems.append(f"section {key} differs from the frozen files")
    return problems


def main(argv: list[str]) -> int:
    if "--check-frozen" in argv:
        problems = check_frozen()
        for p in problems:
            print(f"DRIFT: {p}", file=sys.stderr)
        if not problems:
            print("D0.5 view matches the frozen files (its data charts need the licensed inputs)")
        return 1 if problems else 0
    try:
        body = build()
    except ExportError as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        return 1
    digest = sha256(body).hexdigest()
    name = f"d05-view.{digest[:16]}.json"
    pin = pin_text(name, digest, len(body))
    if "--check" in argv:
        existing = sorted(p.name for p in OUT_DIR.glob("d05-view.*.json")) if OUT_DIR.exists() else []
        problems = []
        if existing != [name]:
            problems.append(f"expected only {name} in {OUT_DIR}, found {existing}")
        elif (OUT_DIR / name).read_bytes() != body:
            problems.append(f"{name} bytes differ from a fresh export")
        if not PIN.exists() or PIN.read_bytes().replace(b"\r\n", b"\n") != pin.encode():
            problems.append(f"{PIN.name} differs from a fresh export")
        for p in problems:
            print(f"DRIFT: {p}", file=sys.stderr)
        if problems:
            print("Rerun: python scripts/export_dynamics_d05_view.py", file=sys.stderr)
            return 1
        print(f"D0.5 view matches a fresh export: {name} ({len(body)} bytes)")
        return 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("d05-view.*.json"):
        if old.name != name:
            old.unlink()
    (OUT_DIR / name).write_bytes(body)
    PIN.write_bytes(pin.encode())
    print(f"Wrote {name} ({len(body)} bytes) and {PIN.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
