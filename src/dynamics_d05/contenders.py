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


def transition_index(train_origins: np.ndarray) -> np.ndarray:
    """Every forward 20-session transition (state_t, y_t), one per training origin.

    y_t is built from r_{t+1..t+20}, disjoint from any trailing state at t, so every pair is free
    of the rolling-window artefact (i.i.d. returns give zero persistence). Consecutive pairs
    overlap, which leaves point estimates unbiased but makes naive standard errors too small;
    every reported SE is Newey-West HAC with HORIZON lags.
    """
    return np.arange(len(train_origins))


def hac_slope_se(x: np.ndarray, y: np.ndarray, columns: np.ndarray | None = None, coef: int = 1) -> float:
    """Newey-West (HORIZON lags) standard error of one OLS coefficient; default: slope of y on [1, x]."""
    import statsmodels.api as sm

    design = columns if columns is not None else sm.add_constant(np.asarray(x, dtype=float))
    fit = sm.OLS(np.asarray(y, dtype=float), design).fit(cov_type="HAC", cov_kwds={"maxlags": spec.HORIZON})
    return float(fit.bse[coef])


class Heston(Contender):
    """Heston/CIR integrated-variance mean, fitted on all forward 20-session transitions.

    Under dv = kappa (theta - v) dt + xi sqrt(v) dW, E[mean variance over tau | v_t] =
    theta + (v_t - theta) w, w = (1 - exp(-kappa tau)) / (kappa tau), tau = 20/252.
    w and theta come from WLS (weights 1/v) of y_t on the proxy v_t over all forward pairs (HAC SE);
    kappa inverts w. xi does not enter the mean and is not estimated. No option data. The proxy is
    a noisy measure of v, so w is attenuated toward 0 (errors in variables); this is disclosed.
    """

    family = "heston"

    def _proxy(self, r):
        if self.config["proxy"] == "ewma94":
            return ewma_variance(r, 0.94)
        return trailing_variance(r, 22)

    def fit(self, r_train, train_origins, y_train):
        from scipy.optimize import brentq

        idx = transition_index(train_origins)
        v = np.maximum(self._proxy(r_train)[train_origins[idx]], FLOOR)
        y = y_train[idx]
        root = np.sqrt(v)
        design = np.column_stack([1 / root, root])
        (a, b), *_ = np.linalg.lstsq(design, y / root, rcond=None)
        self.persistence_raw = float(b)
        self.persistence_se_hac = hac_slope_se(None, y / root, columns=design, coef=1)
        self.persistence = float(min(max(b, 1e-6), 1 - 1e-6))
        tau = spec.FIXED["heston"]["tau_years"]
        x = brentq(lambda k: (1 - math.exp(-k)) / k - self.persistence, 1e-9, 1e7)
        self.kappa = x / tau
        theta = float(a) / (1 - float(b)) if b < 1 else float(np.mean(y))
        self.theta = theta if theta > 0 else float(np.mean(y))
        self.n_pairs = int(len(idx))
        return self

    def predict(self, r, origins):
        v = np.maximum(self._proxy(r[: int(origins.max()) + 1])[origins], FLOOR)
        return np.maximum(self.theta + (v - self.theta) * self.persistence, FLOOR)


class Hawkes(Contender):
    """Univariate exponential Hawkes on large-move exceedances (|r| above a training quantile).

    Fitted with the frozen src.dynamics estimator. Expected exceedances over the next 20
    sessions map to variance via a training-sample log-log calibration.
    """

    family = "hawkes"

    @property
    def persistence(self) -> float:
        return self.branching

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
    """OU on 20-session-sampled trailing variance (log or level), dt = 20.

    Fitted on all forward transitions (x_t, x_{t+20}) with the src.dynamics.ou_theory likelihood,
    used as a composite likelihood (overlapping pairs; the reported persistence SE is HAC). Because y_t = exp(x_{t+20}) for the log state, the fitted 20-session transition
    density gives the forecast exp(m + v/2) (or m for the level state).
    """

    family = "ou"

    def _state(self, r):
        v = trailing_variance(r, spec.HORIZON)
        return np.log(np.maximum(v, FLOOR)) if self.config["transform"] == "log" else v

    def fit(self, r_train, train_origins, y_train):
        from scipy.optimize import minimize

        from src.dynamics.ou_theory import _negative_log_likelihood

        idx = transition_index(train_origins)
        origin = self._state(r_train)[train_origins[idx]]
        target = np.log(np.maximum(y_train[idx], FLOOR)) if self.config["transform"] == "log" else y_train[idx]
        dt = np.full(len(idx), float(spec.HORIZON))
        slope, intercept = np.polyfit(origin, target, 1)
        slope_c = min(max(slope, 1e-4), 0.9999)
        start = np.array([-math.log(slope_c) / spec.HORIZON, float(np.mean(target)),
                          math.log(max(float(np.std(target - (intercept + slope * origin))), 1e-8) / math.sqrt(spec.HORIZON))])
        res = minimize(_negative_log_likelihood, start, args=(origin, target, dt), method="L-BFGS-B",
                       bounds=[(1e-6, 2.0), (None, None), (-30, 5)])
        self.theta, self.mu, self.sigma = float(res.x[0]), float(res.x[1]), math.exp(float(res.x[2]))
        self.persistence = math.exp(-self.theta * spec.HORIZON)
        self.persistence_se_hac = hac_slope_se(origin, target)  # OLS slope SE as the reference
        self.converged = bool(res.success)
        self.n_pairs = int(len(idx))
        return self

    def predict(self, r, origins):
        from src.dynamics.ou_theory import _ou_distribution

        x = self._state(r[: int(origins.max()) + 1])[origins]
        mean, var = _ou_distribution(self.theta, self.mu, self.sigma, x, np.full(len(x), float(spec.HORIZON)))
        f = np.exp(mean + 0.5 * var) if self.config["transform"] == "log" else mean
        return np.maximum(f, FLOOR)


class SINDy(Contender):
    """SINDy-selected sparse polynomial 20-session map; may reduce to a linear AR(1).

    pysindy DiscreteSINDy fits z_{t+20} = Theta(z_t) xi on all forward transitions of the
    standardized log trailing 20-session variance (one map step, no iteration of a one-day map,
    which would mostly measure the rolling-window overlap). Output is clipped to the training
    range +/- 0.5 and back-transformed with smearing.
    """

    family = "sindy"

    def _z(self, r):
        return (np.log(np.maximum(trailing_variance(r, spec.HORIZON), FLOOR)) - self.m) / self.s

    def _step(self, z):
        # pysindy returns AxesArray; arithmetic on it breaks, so convert to a plain ndarray.
        out = np.asarray(self.model.predict(np.asarray(z, dtype=float).reshape(-1, 1)), dtype=float).ravel()
        return np.clip(out, self.zmin - 0.5, self.zmax + 0.5)

    def fit(self, r_train, train_origins, y_train):
        import pysindy as ps

        idx = transition_index(train_origins)
        x = np.log(np.maximum(trailing_variance(r_train, spec.HORIZON)[train_origins[idx]], FLOOR))
        nxt = np.log(np.maximum(y_train[idx], FLOOR))
        self.m, self.s = float(x.mean()), float(x.std())
        z, z_next = (x - self.m) / self.s, (nxt - self.m) / self.s
        self.zmin, self.zmax = float(min(z.min(), z_next.min())), float(max(z.max(), z_next.max()))
        self.model = ps.DiscreteSINDy(optimizer=ps.STLSQ(threshold=self.config["threshold"]),
                                      feature_library=ps.PolynomialLibrary(degree=self.config["degree"]))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.model.fit(z.reshape(-1, 1), t=1.0, x_next=z_next.reshape(-1, 1))
        self.coefficients = np.asarray(self.model.coefficients()).ravel().tolist()
        self.persistence = float(self.coefficients[1])  # library order: 1, z, z^2, ...
        self.nonlinear_terms = int(sum(abs(c) > 0 for c in self.coefficients[2:]))
        self.persistence_se_hac = hac_slope_se(z, z_next)  # linear-term SE, HAC
        pred = self._step(self._z(r_train)[train_origins]) * self.s + self.m
        self.smear = _smear(np.log(y_train) - pred)
        self.n_pairs = int(len(idx))
        return self

    def predict(self, r, origins):
        x = self._step(self._z(r[: int(origins.max()) + 1])[origins]) * self.s + self.m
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
