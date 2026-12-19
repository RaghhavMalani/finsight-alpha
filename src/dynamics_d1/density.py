"""D1: return densities under Merton jump-diffusion and Heston, and Fokker-Planck solvers to check them."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import optimize, sparse, stats
from scipy.sparse.linalg import splu

from . import spec

LOG_2PI = math.log(2 * math.pi)


def ewma_variance(r: np.ndarray, lam: float = spec.EWMA) -> np.ndarray:
    """Daily variance known at the close of each session, started from the mean square of the first 22."""
    out = np.empty(len(r))
    v = float(np.mean(r[:22] ** 2))
    for t, x in enumerate(r):
        v = lam * v + (1 - lam) * x * x
        out[t] = v
    return out


def _normal_logpdf(x, mean, var):
    return -0.5 * (LOG_2PI + np.log(var) + (x - mean) ** 2 / var)


# -- Merton -------------------------------------------------------------------------------------
def merton_logpdf(x: Any, p: dict[str, float], tau: float) -> np.ndarray:
    """Closed form: a Poisson mixture of normals. ``mu`` is the drift of the log price without jumps."""
    x = np.atleast_1d(np.asarray(x, dtype=float))[:, None]
    n = np.arange(spec.MAX_JUMPS + 1)
    lam = p["lam"] * tau
    log_w = stats.poisson.logpmf(n, lam)
    var = p["sigma"] ** 2 * tau + n * p["delta"] ** 2
    terms = log_w + _normal_logpdf(x, p["mu"] * tau + n * p["m"], var)
    top = terms.max(axis=1, keepdims=True)
    return (top + np.log(np.exp(terms - top).sum(axis=1, keepdims=True)))[:, 0]


def merton_variance(p: dict[str, float]) -> float:
    return p["sigma"] ** 2 + p["lam"] * (p["m"] ** 2 + p["delta"] ** 2)


def fit_merton(r: np.ndarray) -> dict[str, float]:
    """Maximum likelihood on daily returns, three declared starts, per-session units."""
    s = float(r.std(ddof=1))

    def unpack(q):
        return {"mu": q[0] * s, "sigma": s * math.exp(q[1]), "lam": math.exp(q[2]),
                "m": q[3] * s, "delta": s * math.exp(q[4])}

    def loss(q):
        value = -float(merton_logpdf(r, unpack(q), 1.0).mean())
        return value if math.isfinite(value) else 1e6

    # lam between one jump in 500 sessions and one a session; jump spread at least a tenth of s.
    bounds = [(-1, 1), (math.log(0.1), math.log(1.2)), (math.log(1 / 500), 0.0), (-5, 5), (math.log(0.1), math.log(10))]
    starts = [(0.05, math.log(0.8), math.log(0.05), -0.2, math.log(2.0)),
              (0.05, math.log(0.6), math.log(0.3), 0.0, math.log(1.2)),
              (0.05, math.log(0.95), math.log(0.01), -1.0, math.log(3.0))]
    best = min((optimize.minimize(loss, q, method="L-BFGS-B", bounds=bounds) for q in starts), key=lambda o: o.fun)
    if not math.isfinite(best.fun) or best.fun >= 1e6:
        raise FloatingPointError("Merton likelihood did not become finite")
    return unpack(best.x)


def scaled_to(p: dict[str, float], variance: float) -> dict[str, float]:
    """The same shape with a different daily variance: diffusion, jump mean and jump spread scale together."""
    k = math.sqrt(variance / merton_variance(p))
    return {**p, "sigma": p["sigma"] * k, "m": p["m"] * k, "delta": p["delta"] * k}


# -- Heston -------------------------------------------------------------------------------------
def fit_heston(r: np.ndarray, v: np.ndarray) -> dict[str, float]:
    """Moments of the EWMA variance path: dv = kappa (theta - v) dt + xi sqrt(v) dW, per session."""
    v0, v1 = v[:-1], v[1:]
    # Weighted least squares matches the square-root diffusion's own noise: divide by sqrt(v).
    w = 1 / np.sqrt(v0)
    design = np.column_stack([w, v0 * w])
    (a, b), *_ = np.linalg.lstsq(design, v1 * w, rcond=None)
    kappa = min(max(1 - b, 1e-4), 1.0)
    theta = a / kappa if a > 0 else float(v.mean())
    noise = (v1 - v0 - kappa * (theta - v0)) * w
    xi = float(noise.std(ddof=2))
    rho = float(np.clip(np.corrcoef((r[1:] - r[1:].mean()) * w, noise)[0, 1], -0.95, 0.95))
    if not (theta > 0 and xi > 0 and math.isfinite(rho)):
        raise FloatingPointError("Heston moments are not usable")
    return {"mu": float(r.mean()), "kappa": kappa, "theta": theta, "xi": xi, "rho": rho, "v0": float(v[-1])}


def heston_cf(u: np.ndarray, p: dict[str, float], tau: float) -> np.ndarray:
    """Characteristic function of the log return with d ln S = mu dt + sqrt(v) dW (the 'little trap' form)."""
    iu = 1j * u
    d = np.sqrt((p["kappa"] - p["rho"] * p["xi"] * iu) ** 2 + p["xi"] ** 2 * u ** 2)
    minus = p["kappa"] - p["rho"] * p["xi"] * iu - d
    g = minus / (p["kappa"] - p["rho"] * p["xi"] * iu + d)
    e = np.exp(-d * tau)
    D = minus / p["xi"] ** 2 * (1 - e) / (1 - g * e)
    C = p["kappa"] * p["theta"] / p["xi"] ** 2 * (minus * tau - 2 * np.log((1 - g * e) / (1 - g)))
    return np.exp(iu * p["mu"] * tau + C + D * p["v0"])


def density_from_cf(cf, centre: float, sd: float, n: int = 2 ** 12, width: float = 24.0) -> tuple[np.ndarray, np.ndarray]:
    """Invert a characteristic function on an even grid of ``width`` standard deviations."""
    L = width * sd
    dx = L / n
    x = centre - L / 2 + dx * np.arange(n)
    u = 2 * np.pi * np.fft.fftfreq(n, d=dx)
    f = np.fft.fft(cf(u) * np.exp(-1j * u * x[0])) / L
    return x, f.real


def heston_mean_var(p: dict[str, float], tau: float) -> tuple[float, float]:
    """Mean, and the expected integrated variance (the scale used for the grid)."""
    k = p["kappa"]
    iv = p["theta"] * tau + (p["v0"] - p["theta"]) * (1 - math.exp(-k * tau)) / k
    return p["mu"] * tau, iv


def heston_logpdf(x: float, p: dict[str, float], tau: float) -> float:
    mean, iv = heston_mean_var(p, tau)
    sd = math.sqrt(iv)
    grid, f = density_from_cf(lambda u: heston_cf(u, p, tau), mean, sd)
    if abs(float(f.sum() * (grid[1] - grid[0])) - 1) > 1e-3 or f.min() < -1e-3 * f.max():
        raise FloatingPointError("Heston density did not integrate to one")
    if not grid[0] < x < grid[-1]:
        raise FloatingPointError("the return lies outside the density grid")
    # A value at or below inversion noise is not evidence about the tail: floor it there, the same for every model.
    return math.log(max(float(np.interp(x, grid, f)), 1e-6 / sd))


# -- Fokker-Planck solvers ----------------------------------------------------------------------
def fokker_planck_merton(p: dict[str, float], tau: float, *, n: int = 1601, steps: int = 400,
                         width: float = 24.0) -> tuple[np.ndarray, np.ndarray]:
    """Forward equation f_t = -mu f_x + sigma^2/2 f_xx + lam (f * jump - f), from a narrow normal.

    Crank-Nicolson for the drift and diffusion; the jump convolution is explicit with a midpoint step.
    """
    sd = math.sqrt(merton_variance(p) * tau)
    centre = (p["mu"] + p["lam"] * p["m"]) * tau
    x = np.linspace(centre - width / 2 * sd, centre + width / 2 * sd, n)
    h = x[1] - x[0]
    t0 = min(tau / 50, 0.2)  # start from the short-time law, which is the closed form at t0
    f = np.exp(merton_logpdf(x, p, t0))
    dt = (tau - t0) / steps
    D, mu = p["sigma"] ** 2 / 2, p["mu"]
    A = sparse.diags([np.full(n - 1, D / h ** 2 + mu / (2 * h)), np.full(n, -2 * D / h ** 2 - p["lam"]),
                      np.full(n - 1, D / h ** 2 - mu / (2 * h))], [-1, 0, 1], format="csc")
    solver = splu(sparse.identity(n, format="csc") - dt / 2 * A)
    k = 2 * math.pi * np.fft.fftfreq(2 * n, d=h)
    jump = np.exp(1j * (-k) * p["m"] - 0.5 * (k * p["delta"]) ** 2)

    def jumped(g):
        return p["lam"] * np.fft.ifft(np.fft.fft(g, 2 * n) * jump).real[:n]

    for _ in range(steps):
        half = f + dt / 2 * (A @ f + jumped(f))
        f = solver.solve(f + dt / 2 * (A @ f) + dt * jumped(half))
    return x, f


def fokker_planck_cir(p: dict[str, float], tau: float, *, n: int = 1200, steps: int = 600) -> tuple[np.ndarray, np.ndarray]:
    """Density of Heston's variance: f_t = -(kappa (theta - v) f)_v + (xi^2 v f / 2)_vv, in conservative form."""
    t0 = tau / 50
    v_hi = float(cir_law(p, tau).ppf(1 - 1e-9)) * 1.3 * cir_scale(p, tau)
    v_hi = max(v_hi, float(cir_law(p, t0).ppf(1 - 1e-9)) * 1.1 * cir_scale(p, t0))
    edges = np.linspace(0.0, v_hi, n + 1)
    v, h = (edges[1:] + edges[:-1]) / 2, edges[1]
    f = cir_law(p, t0).pdf(v / cir_scale(p, t0)) / cir_scale(p, t0)
    # Flux at each inner edge: a f - (D f)_v, with zero flux through both ends.
    e = edges[1:-1]
    a = p["kappa"] * (p["theta"] - e)
    D = p["xi"] ** 2 * v / 2
    left, right = a / 2 + D[:-1] / h, a / 2 - D[1:] / h
    main = np.zeros(n)
    main[:-1] -= left / h
    main[1:] += right / h
    A = sparse.diags([left / h, main, -right / h], [-1, 0, 1], format="csc")
    dt = (tau - t0) / steps
    eye = sparse.identity(n, format="csc")
    solver = splu(eye - dt / 2 * A)
    for _ in range(steps):
        f = solver.solve(f + dt / 2 * (A @ f))
    return v, f


def cir_scale(p: dict[str, float], tau: float) -> float:
    return p["xi"] ** 2 * (1 - math.exp(-p["kappa"] * tau)) / (4 * p["kappa"])


def cir_law(p: dict[str, float], tau: float):
    """v_tau / scale is noncentral chi-square."""
    return stats.ncx2(4 * p["kappa"] * p["theta"] / p["xi"] ** 2,
                      p["v0"] * math.exp(-p["kappa"] * tau) / cir_scale(p, tau))


# -- scoring ------------------------------------------------------------------------------------
def score_origins(r: np.ndarray) -> dict[str, Any]:
    """Log scores at non-overlapping origins. Every fit sees only the window that ends at its origin."""
    h, w = spec.HORIZON, spec.FIT_WINDOW
    var = ewma_variance(r)
    origins = np.arange(w - 1, len(r) - h, h)
    rows, failures = [], []
    for t in origins:
        past, realised = r[t - w + 1: t + 1], float(r[t + 1: t + 1 + h].sum())
        mean, v = float(past.mean()), float(var[t])
        floor = math.log(1e-6 / math.sqrt(h * v))
        try:
            m = fit_merton(past)
            s = scaled_to(m, v)
            heston = fit_heston(past, var[t - w + 1: t + 1])
            row = {"origin": int(t), "realised": realised,
                   "normal": float(_normal_logpdf(realised, h * mean, h * v)),
                   "merton": float(merton_logpdf(realised, m, h)[0]),
                   "merton_scaled": float(merton_logpdf(realised, s, h)[0]),
                   "heston": heston_logpdf(realised, heston, h)}
        except (FloatingPointError, np.linalg.LinAlgError) as error:
            failures.append({"origin": int(t), "error": str(error)[:120]})
            continue
        rows.append({k: max(x, floor) if k in {"normal", *spec.DENSITY_MODELS} else x for k, x in row.items()})
    return {"rows": rows, "failures": failures, "n_origins": len(origins)}
