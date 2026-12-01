"""Register the D0.5 prospective evaluation and store the stage-2 finalists' fitted parameters.

The preregistration ("Prospective evaluation") says the prospective models are "the stage 2 holdout
finalists and the benchmark, with the parameters fitted at stage 2 and stored in the stage 2
artifact. There is no refit; only the state is filtered forward." The holdout run did not write the
fitted parameters, so this script reproduces exactly the holdout-model fit of
``src.dynamics_d05.runner.run_fold`` (same code, same sealed inputs, same training origins: all
development origins) and stores the parameters.

This is a FIT, not a score. Returns are sliced to the development range before any model sees
them (``plan.dev_last_return_index``), no holdout origin is forecast, and no loss is computed.
The input series are read from the user data dir (``load_published``); they never enter the repo.

  python scripts/register_dynamics_d05_prospective.py      # refuses to overwrite
"""

from __future__ import annotations

import os

# Single-threaded BLAS before numpy / arch load: with multithreaded BLAS the GARCH MLE is not
# bit-reproducible across processes (about 1e-7 to 2e-5 relative); single-threaded it is.
BLAS_THREADS = 1
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_var] = str(BLAS_THREADS)

import json  # noqa: E402
import sys  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from hashlib import sha256  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dynamics_d05 import spec  # noqa: E402
from src.dynamics_d05.contenders import build  # noqa: E402
from src.dynamics_d05.data import FREEZE_DIR, load_published  # noqa: E402
from src.dynamics_d05.preregistration import (HOLDOUT_MARKER, HOLDOUT_REPORT, load_seal,  # noqa: E402
                                              verify_seal)
from src.dynamics_d05.splits import make_plan  # noqa: E402
from src.dynamics_d05.target import forward_variance  # noqa: E402
from src.truth.contracts import canonical_hash  # noqa: E402

OUT = FREEZE_DIR / "prospective-registration.json"
SCHEMA = "dynamics-d05-prospective-registration/1"
CLAIM_FLAGS = {"etf_level_claim": False, "predictive_validity": False, "economic_utility": False,
               "causal_identification": False}
SKIP = {"config"}


def _plain(value: Any) -> Any:
    """JSON-compatible copy at full float precision (no rounding)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, pd.Series):
        return {str(k): _plain(v) for k, v in value.to_dict().items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return [_plain(v) for v in value.tolist()]
    if isinstance(value, (np.floating, float)):
        if not np.isfinite(float(value)):
            raise ValueError("non-finite fitted parameter")
        return float(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def parameters(model: Any) -> dict[str, Any]:
    """Every fitted attribute of a contender; library objects are stored in a reloadable form."""
    out: dict[str, Any] = {}
    for key, value in sorted(vars(model).items()):
        if key in SKIP:
            continue
        if key == "model" and model.family == "sindy":
            out["feature_names"] = list(value.get_feature_names())
            continue  # the coefficients and standardization are stored separately
        if key == "model" and model.family == "lightgbm":
            text = value.booster_.model_to_string()
            out["booster_model_text"] = text
            out["booster_model_text_sha256"] = sha256(text.encode("utf-8")).hexdigest()
            out["booster_num_trees"] = int(value.booster_.num_trees())
            continue
        out[key] = _plain(value)
    return out


def interval_quantiles(r_fit: np.ndarray, train: np.ndarray, family: str, cfg: dict[str, Any]) -> list[float]:
    """The nominal-80% interval log-residual quantiles, exactly as run_fold builds them (training data only)."""
    y_train = forward_variance(r_fit)[train]
    cal = train[-spec.CALIBRATION_ORIGINS:]
    inner = train[train <= cal[0] - spec.PURGE - spec.EMBARGO - 1]
    r_inner = r_fit[: int(inner.max()) + spec.HORIZON + 1]
    probe = build(family, cfg).fit(r_inner, inner, forward_variance(r_inner)[inner])
    resid = np.log(y_train[-len(cal):]) - np.log(probe.predict(r_fit[: int(cal.max()) + 1], cal))
    lo, hi = np.quantile(resid[np.isfinite(resid)], spec.INTERVAL_QUANTILES)
    return [float(lo), float(hi)]


def register_series(sid: str) -> dict[str, Any]:
    tag = sid.replace(":", "_")
    dev = json.loads((FREEZE_DIR / f"development-{tag}.json").read_text(encoding="utf-8"))
    hold = json.loads((FREEZE_DIR / f"holdout-{tag}.json").read_text(encoding="utf-8"))
    if hold["finalists"] != dev["selected"] or hold["benchmark"] != dev["benchmark"]:
        raise SystemExit("holdout finalists differ from the development selection: " + sid)
    series = load_published(sid)
    r_all = series.log_returns
    plan = make_plan(len(r_all))
    fold = plan.holdout
    if fold.max_label_index != plan.dev_last_return_index:
        raise SystemExit("holdout-model training labels do not end at the development boundary")
    r_dev = np.array(r_all[: plan.dev_last_return_index + 1])  # no holdout-period return beyond this index
    del r_all
    y_train = forward_variance(r_dev)[fold.train]
    if not np.all(np.isfinite(y_train)):
        raise SystemExit("training labels must be fully realized inside the development range")
    ids = list(dict.fromkeys(list(hold["finalists"].values()) + [hold["benchmark"]]))
    models = {}
    for cid in ids:
        family, cfg = dev["results"][cid]["family"], dev["results"][cid]["config"]
        fitted = parameters(build(family, cfg).fit(r_dev, fold.train, y_train))
        again = parameters(build(family, cfg).fit(r_dev, fold.train, y_train))
        if canonical_hash(fitted) != canonical_hash(again):
            raise SystemExit("non-deterministic fit: " + cid)
        roles = [f"finalist:{f}" for f, c in hold["finalists"].items() if c == cid]
        if cid == hold["benchmark"]:
            roles.append("benchmark")
        models[cid] = {"family": family, "config": cfg, "roles": roles, "parameters": fitted,
                       "parameters_sha256": canonical_hash(fitted),
                       "interval_log_residual_quantiles": interval_quantiles(r_dev, fold.train, family, cfg),
                       "deterministic_refit_checked": True}
        print(sid, cid, "fitted", flush=True)
    dates = series.dates
    return {
        "series_id": sid,
        "label": series.label,
        "finalists": hold["finalists"],
        "benchmark": hold["benchmark"],
        "config_ids": ids,
        "fit_window": {
            "rule": "all development origins (the holdout-model fit of run_fold): returns r[0..dev_last_return_index]",
            "n_returns_used": int(len(r_dev)),
            "first_session": dates[0],
            "last_return_session_used": dates[plan.dev_last_return_index],
            "n_training_origins": int(len(fold.train)),
            "first_training_origin": dates[int(fold.train[0])],
            "last_training_origin": dates[int(fold.train[-1])],
        },
        "stage2_holdout_window": {
            "n_origins": int(len(fold.test)),
            "first_origin": dates[int(fold.test[0])],
            "last_origin": dates[int(fold.test[-1])],
            "note": "dates only; no holdout origin is forecast and no loss is computed by this registration",
        },
        "sealed_sample_last_session": dates[-1],
        "vintage_rule": spec.PROSPECTIVE["vintages"][sid],
        "models": models,
    }


def main() -> int:
    if OUT.exists():
        raise SystemExit("Refusing to overwrite " + OUT.relative_to(ROOT).as_posix())
    if not HOLDOUT_MARKER.exists() or not HOLDOUT_REPORT.exists():
        raise SystemExit("The prospective registration follows the published holdout")
    seal = load_seal()
    verify_seal(seal, check_environment=True)
    from src.dynamics_d05.preregistration import library_versions

    body = {
        "schema": SCHEMA,
        "version": spec.VERSION,
        "status": "REGISTERED_NOT_SCORED",
        "registered_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "blas_threads": BLAS_THREADS,
        "preregistration_sha256": seal["preregistration_sha256"],
        "seal_sha256": seal["seal_sha256"],
        "spec_sha256": spec.spec_sha256(),
        "input_manifest_sha256": seal["input_manifest_sha256"],
        "library_versions": library_versions(),
        "preregistered_prospective": spec.PROSPECTIVE,
        "fitted_parameters_required": True,
        "fitted_parameters_basis": ("docs/dynamics-d0-5-preregistration.md, Prospective evaluation: 'the stage 2 "
                                    "holdout finalists and the benchmark, with the parameters fitted at stage 2 and "
                                    "stored in the stage 2 artifact. There is no refit; only the state is filtered "
                                    "forward.'"),
        "refit_rule": ("none: parameters below are frozen; for each prospective origin the state is filtered forward "
                       "on the qualifying vintage's returns r[0..t] with these parameters"),
        "origins": {
            "first": "the first session dated after the 2026-11-29 capture (earliest calendar date 2026-11-30)",
            "last": "2027-11-30 (last admissible origin dated on or before it)",
            "rule": spec.PROSPECTIVE["origins"],
        },
        "scoring": {
            "targets_complete_after": "2027-12-31",
            "rule": spec.PROSPECTIVE["scoring_date"],
            "us_market": "not before the capture of the first Kenneth R. French daily FF3 file whose last session "
                         "is >= 2027-12-31 (expected about 2028-02)",
            "in_market": "not before the capture of the first IIMA daily file whose last session is >= 2027-12-31 "
                         "(expected vintage label 2027-12; not expected before late 2028)",
            "metrics": spec.PROSPECTIVE["metrics"],
            "ledger": "separate; the prospective evaluation keeps its own ledger and is not in ledger-published.json",
        },
        "provenance": ("parameters reproduced by a deterministic refit of the holdout-model fit (identical sealed code, "
                       "inputs and training origins), fitted with single-threaded BLAS (blas_threads); each fit was "
                       "run twice and the parameter hashes compared. The original holdout run used multithreaded "
                       "BLAS, under which GARCH fits are not bit-reproducible across processes. The holdout run "
                       "itself did not persist parameters; see the deviations in "
                       "docs/dynamics-d0-5-results.md."),
        "deviations": [{
            "date": "2026-12-01",
            "what": ("parameters are stored in this registration file, from a deterministic refit, instead of in the "
                     "stage 2 holdout artifact as preregistered; equality with the in-run fit cannot be verified"),
            "affected_comparison": "prospective evaluation",
            "label": "EXPLORATORY",
        }],
        "interval_note": ("interval_log_residual_quantiles are the nominal-80% interval quantiles built as in "
                          "run_fold from training origins only (purged inner fit on the last 252 training origins); "
                          "the preregistered prospective metrics do not include coverage"),
        "series": {sid: register_series(sid) for sid in spec.SERIES},
        "claim_flags": dict(CLAIM_FLAGS),
    }
    record = body | {"registration_sha256": canonical_hash(body)}
    OUT.write_bytes((json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8"))
    print(json.dumps({"written": OUT.relative_to(ROOT).as_posix(), "registration_sha256": record["registration_sha256"],
                      "series": {s: list(v["models"]) for s, v in record["series"].items()}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
