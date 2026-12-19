"""D4: D0.5's SINDy finalist, unchanged, on industries D0.5 never used; every fitted equation goes through U7."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from src.dynamics_d05 import spec as d05
from src.dynamics_d05.contenders import build, transition_index
from src.dynamics_d05.metrics import qlike
from src.dynamics_d05.runner import run_fold
from src.dynamics_d05.splits import make_plan
from src.dynamics_d05.target import forward_variance, trailing_variance
from src.verifier_network.claim import Claim, Equation
from src.verifier_network.ledger import LedgerRegistry
from src.verifier_network.network import VerifierNetwork
from src.verifier_network.stats import diebold_mariano

from . import spec


def _loglik(residual: np.ndarray) -> float:
    n = len(residual)
    return float(-0.5 * n * (math.log(2 * math.pi * residual.var()) + 1))


def describe(r: np.ndarray, origins: np.ndarray) -> tuple[dict[str, Any], Equation]:
    """The equation fitted on the last training set, on every twentieth transition so residuals do not overlap."""
    y = forward_variance(r)[origins]
    model = build("sindy", spec.SINDY).fit(r, origins, y)
    idx = transition_index(origins)[:: d05.HORIZON]
    z = (np.log(trailing_variance(r, d05.HORIZON)[origins[idx]]) - model.m) / model.s
    z_next = (np.log(y[idx]) - model.m) / model.s
    used = [c for c in model.coefficients if c]
    resid = z_next - np.polyval(model.coefficients[::-1], z)
    simple = z_next - np.polyval(np.polyfit(z, z_next, 1), z)
    equation = Equation(n_terms=len(used), n_params=len(used) + 1, loglik=_loglik(resid), n_obs=len(z),
                        baseline_n_params=3, baseline_loglik=_loglik(simple))
    return {"coefficients": [float(c) for c in model.coefficients], "nonlinear_terms": model.nonlinear_terms,
            "state_mean": model.m, "state_sd": model.s}, equation


def run_test(industries: np.ndarray) -> dict[str, Any]:
    registry = LedgerRegistry()
    prepared, failed = {}, {}
    for j, name in enumerate(spec.INDUSTRIES):
        if name in spec.SINDY_EXCLUDED:
            continue
        r = industries[:, j]
        # One scope per industry holds that industry's baselines; the shared family makes N count them all.
        ledger = registry.open(f"dynamics-d1:sindy:{name}", spec.SINDY_FAMILY, loss_horizon=d05.HORIZON)
        plan = make_plan(len(r))
        losses: dict[str, np.ndarray] = {}
        for family, config in (("sindy", spec.SINDY), *spec.SINDY_BASELINES):
            parts = [run_fold(r, fold, family, config) for fold in (*plan.folds, plan.holdout)]
            bad = [p["error"] for p in parts if p["status"] != "OK"]
            if bad:
                failed[name] = f"{family}: {bad[0]}"
                break
            losses[family] = np.concatenate([qlike(p["y"], p["f"]) for p in parts])
        if name in failed:
            ledger.record(f"sindy:{name}", outcome="failed")
            continue
        p = diebold_mariano(losses["sindy"], losses["naive"], d05.HORIZON)["p"]
        ledger.record(f"sindy:{name}", p_value=p, data=losses["sindy"])
        for family, _ in spec.SINDY_BASELINES:
            ledger.record_baseline(family, losses[family])
        fit, equation = describe(r[: plan.holdout.max_label_index + 1], plan.holdout.train)
        prepared[name] = (p, losses, fit, equation)
    network, rows = VerifierNetwork(registry=registry), {}
    for name, (p, losses, fit, equation) in prepared.items():
        report = network.run(Claim(
            claim_id=f"sindy:{name}", produced_by="dynamics-d1", scope=f"dynamics-d1:sindy:{name}", p_value=p, equation=equation,
            statement=f"The D0.5 SINDy map forecasts 20-session variance of {name} better than simple baselines",
            model_losses=losses["sindy"],
            trial_losses=losses["sindy"][:, None], baseline_losses={f: losses[f] for f, _ in spec.SINDY_BASELINES}))
        rows[name] = {**fit, "p_vs_persistence": p, "mean_qlike": {k: float(v.mean()) for k, v in losses.items()},
                      "n_origins": len(losses["sindy"]), "verdict": report.verdict,
                      "verifiers": report.to_dict()}
    return {"industries": rows, "failed": failed, "config": spec.SINDY,
            "n_hypotheses": registry.n_hypotheses([f"dynamics-d1:sindy:{n}" for n in (*prepared, *failed)])}
