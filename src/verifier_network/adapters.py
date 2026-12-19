"""Adapters from existing fitted models to verifier inputs (reuse, not re-estimation)."""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from .claim import Parameter

# The frozen D0.4.1 estimator box (src/dynamics/hawkes_identifiability.py fit_exponential_hawkes),
# in log space: baseline mu, excitation alpha, decay beta.
HAWKES_LOG_BOX = {"mu": (-7.0, 4.0), "alpha": (-8.0, 1.4), "beta": (-2.3, 2.3)}


def hawkes_parameters(fit: Mapping[str, Any]) -> tuple[Parameter, ...]:
    """Univariate D0.4.1 fit -> log-space parameters with the estimator box and inverse-Hessian SEs."""
    mu = float(np.asarray(fit["baseline"]).ravel()[0])
    alpha = float(np.asarray(fit["alpha"]).ravel()[0])
    beta = float(fit["beta"])
    cov = fit.get("log_parameter_covariance")
    se = [None, None, None]
    if cov is not None:
        d = np.diag(np.asarray(cov, dtype=float))
        se = [math.sqrt(x) if x > 0 else float("nan") for x in d[:3]]
    out = []
    for i, (name, value) in enumerate((("mu", mu), ("alpha", alpha), ("beta", beta))):
        lo, hi = HAWKES_LOG_BOX[name]
        out.append(Parameter("log_" + name, math.log(value), lo, hi, se=se[i]))
    return tuple(out)
