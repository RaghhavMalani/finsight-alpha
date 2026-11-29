"""Contender interface and the eight preregistered families.

Contract: ``fit(r_train, train_origins, y_train)`` sees returns only up to the last training
label; ``predict(r, origins)`` returns annualized-variance forecasts of y_t and may use only
r[0..t] for origin t (checked by the prefix-invariance tests). Fitted parameters are frozen
within a fold; only the state is filtered forward.
"""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np

from . import spec
from .target import ewma_variance, gbt_features, har_features, trailing_variance

FLOOR = 1e-6  # annualized variance floor (0.1% vol)


def _smear(log_resid: np.ndarray) -> float:
    """Duan smearing factor for log-scale forecasts."""
    return float(np.mean(np.exp(log_resid[np.isfinite(log_resid)])))


class Contender:
    family = ""

    def __init__(self, **config: Any):
        self.config = config

    @property
    def id(self) -> str:
        return spec.config_id(self.family, self.config)

    def fit(self, r_train: np.ndarray, train_origins: np.ndarray, y_train: np.ndarray) -> "Contender":
        return self

    def predict(self, r: np.ndarray, origins: np.ndarray) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError


class Naive(Contender):
    family = "naive"

    def predict(self, r, origins):
        return np.maximum(trailing_variance(r, self.config["window"])[origins], FLOOR)


class HAR(Contender):
    family = "har"

    def _x(self, r, origins):
        x = har_features(r)[origins]
        if self.config["scale"] == "log":
            x = np.log(x + 1e-8)
        return np.column_stack([np.ones(len(origins)), x])

    def fit(self, r_train, train_origins, y_train):
        x = self._x(r_train, train_origins)
        y = np.log(y_train) if self.config["scale"] == "log" else y_train
        self.beta, *_ = np.linalg.lstsq(x, y, rcond=None)
        self.smear = _smear(y - x @ self.beta) if self.config["scale"] == "log" else 1.0
        self.floor = max(FLOOR, 0.5 * float(np.min(y_train)))
        return self

    def predict(self, r, origins):
        z = self._x(r, origins) @ self.beta
        f = np.exp(z) * self.smear if self.config["scale"] == "log" else z
        return np.maximum(f, self.floor)


class GARCH(Contender):
    family = "garch"

    def _model(self, r):
        from arch import arch_model

        dist = {"normal": "normal", "t": "t"}[self.config["dist"]]
        return arch_model(np.asarray(r) * spec.FIXED["garch"]["scale"], mean="Zero", vol="GARCH",
                          p=1, q=1, dist=dist, rescale=False)

    def fit(self, r_train, train_origins, y_train):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.params = self._model(r_train).fit(disp="off", show_warning=False).params
        return self

    def predict(self, r, origins):
        fixed = self._model(r[: int(origins.max()) + 1]).fix(self.params)
        fc = fixed.forecast(horizon=spec.HORIZON, start=int(origins.min()), reindex=False, method="analytic")
        var = fc.variance.to_numpy().sum(axis=1)  # rows: origins min..max, in (scale * return)^2
        f = var[origins - int(origins.min())] * spec.ANNUALIZATION / spec.HORIZON / spec.FIXED["garch"]["scale"] ** 2
        return np.maximum(f, FLOOR)


class Heston(Contender):
    """Heston/CIR variance dynamics dv = kappa (theta - v) dt + xi sqrt(v) dW (no option data).

    kappa, theta, xi by Euler quasi-likelihood (weighted least squares) on a variance proxy;
    forecast = expected average integrated variance over 20 sessions given v_t = proxy_t.
    """

    family = "heston"

    def _proxy(self, r):
        if self.config["proxy"] == "ewma94":
            return ewma_variance(r, 0.94)
        return trailing_variance(r, 22)

    def fit(self, r_train, train_origins, y_train):
        v = self._proxy(r_train)
        lo = int(train_origins.min())
        v = np.maximum(v[lo:], FLOOR)
        dt = spec.FIXED["heston"]["dt_years"]
        dv, v0 = np.diff(v), v[:-1]
        root = np.sqrt(v0)
        x = np.column_stack([dt / root, -dt * root])
        (a, b), *_ = np.linalg.lstsq(x, dv / root, rcond=None)
        kappa = max(float(b), 0.01)
        theta = float(a) / float(b) if b > 0 else float(np.mean(v))
        theta = theta if theta > 0 else float(np.mean(v))
        resid = dv / root - x @ np.array([kappa * theta, kappa])
        self.kappa, self.theta, self.xi = kappa, theta, float(np.std(resid) / math.sqrt(dt))
        self.feller = 2 * kappa * theta >= self.xi ** 2
        return self

    def predict(self, r, origins):
        v = np.maximum(self._proxy(r[: int(origins.max()) + 1])[origins], FLOOR)
        tau = spec.HORIZON * spec.FIXED["heston"]["dt_years"]
        w = (1 - math.exp(-self.kappa * tau)) / (self.kappa * tau)
        return np.maximum(self.theta + (v - self.theta) * w, FLOOR)


class Hawkes(Contender):
    """Univariate exponential Hawkes on large-move exceedances (|r| above a training quantile).

    Fitted with the frozen src.dynamics estimator. Expected exceedances over the next 20
    sessions map to variance via a training-sample log-log calibration.
    """

    family = "hawkes"

    def _expected_rate(self, r):
        events = (np.abs(r) > self.threshold).astype(float)
        decay = math.exp(-self.beta)
        a = np.empty(len(r))
        acc = 0.0
        for i, hit in enumerate(events):
            acc = acc * decay + self.alpha * hit
            a[i] = acc
        lam = self.mu + a
        k = self.beta - self.alpha
        m_inf = self.mu * self.beta / k
        h = spec.HORIZON
        return (m_inf * h + (lam - m_inf) * (1 - math.exp(-k * h)) / k) / h

    def fit(self, r_train, train_origins, y_train):
        from src.dynamics.hawkes_identifiability import fit_exponential_hawkes

        seg = np.abs(r_train)
        self.threshold = float(np.quantile(seg, self.config["quantile"]))
        times = (np.flatnonzero(seg > self.threshold) + 1.0).tolist()
        fit = fit_exponential_hawkes([times], horizon=float(len(seg) + 1))
        self.mu = float(np.asarray(fit["baseline"])[0])
        self.alpha = float(np.asarray(fit["alpha"])[0, 0])
        self.beta = float(fit["beta"])
        self.branching = self.alpha / self.beta
        x = np.log(self._expected_rate(r_train)[train_origins] + 1e-6)
        design = np.column_stack([np.ones(len(x)), x])
        self.coef, *_ = np.linalg.lstsq(design, np.log(y_train), rcond=None)
        self.smear = _smear(np.log(y_train) - design @ self.coef)
        return self

    def predict(self, r, origins):
        x = np.log(self._expected_rate(r[: int(origins.max()) + 1])[origins] + 1e-6)
        return np.maximum(np.exp(self.coef[0] + self.coef[1] * x) * self.smear, FLOOR)


class OU(Contender):
    """Langevin/OU on the trailing 20-session variance; the target is exactly x_{t+20}."""

    family = "ou"

    def _state(self, r):
        v = trailing_variance(r, spec.HORIZON)
        return np.log(np.maximum(v, FLOOR)) if self.config["transform"] == "log" else v

    def fit(self, r_train, train_origins, y_train):
        from scipy.optimize import minimize

        from src.dynamics.ou_theory import _negative_log_likelihood

        x = self._state(r_train)[spec.HORIZON - 1:]
        x = x[np.isfinite(x)]
        origin, target, dt = x[:-1], x[1:], np.ones(len(x) - 1)
        slope, intercept = np.polyfit(origin, target, 1)
        slope = min(max(slope, 1e-4), 0.9999)
        start = np.array([-math.log(slope), intercept / (1 - slope),
                          math.log(max(np.std(target - (intercept + slope * origin)), 1e-8))])
        res = minimize(_negative_log_likelihood, start, args=(origin, target, dt), method="L-BFGS-B",
                       bounds=[(1e-5, 5.0), (None, None), (-30, 5)])
        self.theta, self.mu, self.sigma = float(res.x[0]), float(res.x[1]), math.exp(float(res.x[2]))
        self.converged = bool(res.success)
        return self

    def predict(self, r, origins):
        from src.dynamics.ou_theory import _ou_distribution

        x = self._state(r[: int(origins.max()) + 1])[origins]
        mean, var = _ou_distribution(self.theta, self.mu, self.sigma, x, np.full(len(x), float(spec.HORIZON)))
        f = np.exp(mean + 0.5 * var) if self.config["transform"] == "log" else mean
        return np.maximum(f, FLOOR)


class SINDy(Contender):
    """PySINDy-discovered discrete-time map z_{t+1} = Theta(z_t) xi on standardized log trailing variance.

    Discrete time, not a continuous ODE: centered finite differences of a time-reversible
    series carry no drift (their regression on the midpoint is ~0), so SINDy's default
    derivative would discover nothing by construction. The map is iterated 20 times.
    """

    family = "sindy"

    def _z(self, r):
        return (np.log(np.maximum(trailing_variance(r, spec.HORIZON), FLOOR)) - self.m) / self.s

    def _integrate(self, z):
        lo, hi = self.zmin - 0.5, self.zmax + 0.5
        for _ in range(spec.HORIZON):
            # pysindy returns AxesArray; arithmetic on it breaks, so convert to a plain ndarray.
            z = np.clip(np.asarray(self.model.predict(np.asarray(z).reshape(-1, 1)), dtype=float).ravel(), lo, hi)
        return z

    def fit(self, r_train, train_origins, y_train):
        import pysindy as ps

        raw = np.log(np.maximum(trailing_variance(r_train, spec.HORIZON), FLOOR))
        seg = raw[spec.HORIZON - 1:]
        seg = seg[np.isfinite(seg)]
        self.m, self.s = float(seg.mean()), float(seg.std())
        z = (seg - self.m) / self.s
        self.zmin, self.zmax = float(z.min()), float(z.max())
        self.model = ps.DiscreteSINDy(optimizer=ps.STLSQ(threshold=self.config["threshold"]),
                                      feature_library=ps.PolynomialLibrary(degree=self.config["degree"]))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.model.fit(z.reshape(-1, 1), t=1.0)
        self.coefficients = np.asarray(self.model.coefficients()).ravel().tolist()
        x = self._integrate(self._z(r_train)[train_origins]) * self.s + self.m
        self.smear = _smear(np.log(y_train) - x)
        return self

    def predict(self, r, origins):
        x = self._integrate(self._z(r[: int(origins.max()) + 1])[origins]) * self.s + self.m
        return np.maximum(np.exp(x) * self.smear, FLOOR)


class LightGBM(Contender):
    family = "lightgbm"

    def _new(self):
        import lightgbm as lgb

        fixed = spec.FIXED["lightgbm"]
        return lgb.LGBMRegressor(
            num_leaves=self.config["num_leaves"], n_estimators=self.config["n_estimators"],
            learning_rate=fixed["learning_rate"], min_child_samples=fixed["min_child_samples"],
            subsample=fixed["subsample"], colsample_bytree=fixed["colsample_bytree"],
            deterministic=True, force_row_wise=True, n_jobs=1, random_state=spec.SEEDS["lightgbm"], verbose=-1,
        )

    def fit(self, r_train, train_origins, y_train):
        x, y = gbt_features(r_train)[train_origins], np.log(y_train)
        # In-sample tree residuals are optimistic, so the smearing factor comes from purged
        # out-of-fold residuals: GBT_SMEAR_BLOCKS contiguous blocks of the training origins.
        from .splits import purge

        resid = []
        for idx in np.array_split(np.arange(len(train_origins)), spec.GBT_SMEAR_BLOCKS):
            keep = np.isin(train_origins, purge(train_origins, int(train_origins[idx[0]]), int(train_origins[idx[-1]])))
            resid.append(y[idx] - self._new().fit(x[keep], y[keep]).predict(x[idx]))
        self.smear = _smear(np.concatenate(resid))
        self.model = self._new().fit(x, y)
        return self

    def predict(self, r, origins):
        x = gbt_features(r[: int(origins.max()) + 1])[origins]
        return np.maximum(np.exp(self.model.predict(x)) * self.smear, FLOOR)


FAMILIES = {c.family: c for c in (Naive, HAR, GARCH, Heston, Hawkes, OU, SINDy, LightGBM)}


def build(family: str, config: dict[str, Any]) -> Contender:
    return FAMILIES[family](**config)
