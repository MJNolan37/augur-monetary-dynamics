"""Null distributions for a lag-searched cross-correlation peak.

Question: "Is the best lead of X on Y, searched over lags 0..K, stronger than it would be if
X and Y were independent but each kept its own persistence?"

v0.2.0 used circular shifts of X over a restricted range of offsets. That null was miscalibrated:
neighbouring shifts produce overlapping lag windows, so a few hundred 'draws' contained only a handful of
independent windows. At n = 120 the test behaved like "is the observed peak larger than every
other alignment?" and rejected ~25% of independent white-noise pairs at a nominal 5%
(see docs/validation/statistical-validity.md for the derivation and the Monte Carlo).

The methods here generate *independent* null replicates, each of which repeats the full lag search:

  phase     Fourier phase randomization of X (Theiler et al. 1992; Ebisuzaki 1997). Preserves X's
            periodogram exactly, hence its autocorrelation; assumes X is stationary and roughly
            linear-Gaussian. Well-sized but weak when both series are persistent.
  sieve     AR-sieve bootstrap of X: AR(p) with p chosen by AIC, residuals resampled.
  prewhiten Filter X and Y by X's fitted AR polynomial; under H0 the cross-correlations of the
            filtered series are ~N(0, 1/n) and the max is evaluated analytically (Šidák-type).
            Powerful, but oversized when an AR(p) cannot whiten X (e.g. overlapping y/y rates).
  pw_phase  Prewhiten as above, then calibrate the max statistic with phase surrogates of the
            *filtered* X. Keeps prewhitening's power; surrogates absorb whatever structure the AR
            filter left behind. Slightly oversized with heavy-tailed innovations.
  pw_iaaft  As pw_phase, but with IAAFT surrogates that also preserve the filtered series' marginal
            distribution (heavy tails). Default, selected by the Monte Carlo in docs/validation.
  circular  All n circular shifts with circular correlations: exact only for circularly
            stationary data (e.g. iid). Kept for comparison, not as a default.

All methods need a gap-free, contiguous sample; `contiguous_pair` enforces that.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import signal, stats

from .. import align

METHODS = ("pw_iaaft", "pw_phase", "phase", "sieve", "prewhiten", "circular")


# ------------------------------------------------------------------------------------ data prep
def contiguous_pair(x: pd.Series, y: pd.Series) -> tuple[np.ndarray, np.ndarray, pd.DatetimeIndex]:
    """Longest run of consecutive *calendar months* in which both series are observed.

    Both series are first placed on one complete month-start grid, so a month whose row was removed
    and a month present as NaN are treated identically: either one breaks the run. (v0.2.1 selected
    runs of adjacent *rows*, so every-other-month data looked like one long consecutive sample.)
    Raises ValueError for dates that are not month starts: resample before testing.
    """
    for name, s in (("x", x), ("y", y)):
        idx = pd.DatetimeIndex(s.index)
        if len(idx) and not (idx == idx.to_period("M").to_timestamp()).all():
            raise ValueError(f"{name} has dates that are not month starts; resample to month-start before testing")
    df = align.outer({"x": x, "y": y})  # v0.2.8: not pandas' index union (review finding R6-01)
    if df.empty:
        return np.array([]), np.array([]), pd.DatetimeIndex([])
    grid = pd.date_range(df.index.min(), df.index.max(), freq="MS")
    df = df.reindex(grid)
    ok = df.notna().all(axis=1).to_numpy()
    if not ok.any():
        return np.array([]), np.array([]), pd.DatetimeIndex([])
    best_start = best_len = cur_start = cur_len = 0
    for i, v in enumerate(ok):
        if v:
            if cur_len == 0:
                cur_start = i
            cur_len += 1
            if cur_len > best_len:
                best_start, best_len = cur_start, cur_len
        else:
            cur_len = 0
    seg = df.iloc[best_start : best_start + best_len]
    return seg["x"].to_numpy(float), seg["y"].to_numpy(float), seg.index


# ------------------------------------------------------------------------------------ statistics
# A window is constant when its spread is at most CONSTANT_RTOL of its magnitude (v0.2.7). Pearson
# correlation is undefined for a constant window, but floating-point arithmetic rarely returns an exact
# NaN: the mean of 300 copies of 0.1 is not exactly 0.1, so the centred values are ~1e-17 rounding residue
# and the "correlation" of that residue can be anything up to ±1. The tolerance sits about six orders of
# magnitude above double-precision rounding (~2e-16 per operation) and far below the precision of any
# published economic series (≤ ~7 significant digits), so genuine variation is never mistaken for none.
CONSTANT_RTOL = 1e-10


def is_constant(a, axis: int = -1):
    """True where the values (along `axis`) have no variation beyond floating-point resolution."""
    a = np.asarray(a, float)
    if a.shape[axis] == 0:
        return np.ones(np.delete(a.shape, axis if axis >= 0 else a.ndim + axis), bool) if a.ndim > 1 else True
    return np.ptp(a, axis=axis) <= CONSTANT_RTOL * np.max(np.abs(a), axis=axis)


def pearson(a, b) -> float:
    """Pearson correlation of two aligned, NaN-free arrays; NaN when either is constant (see `is_constant`)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 2 or is_constant(a) or is_constant(b):
        return float("nan")
    a, b = a - a.mean(), b - b.mean()
    return float((a @ b) / np.sqrt((a @ a) * (b @ b)))


def lag_corrs(X: np.ndarray, y: np.ndarray, K: int) -> np.ndarray:
    """Pearson corr(X[:, t-k], y[t]) for k = 0..K. X may be 1-D or (B, n). Returns (..., K+1).

    A lag whose X window (per row) or y window is constant is NaN, never rounding residue (v0.2.7).
    """
    X2 = np.atleast_2d(X)
    n = X2.shape[1]
    out = np.empty((X2.shape[0], K + 1))
    for k in range(K + 1):
        a = X2[:, : n - k]
        b = y[k:]
        flat = is_constant(a, axis=1) | bool(is_constant(b))
        a = a - a.mean(axis=1, keepdims=True)
        b = b - b.mean()
        with np.errstate(invalid="ignore", divide="ignore"):
            out[:, k] = (a @ b) / np.sqrt((a * a).sum(axis=1) * (b @ b))
        out[flat, k] = np.nan
    return out if X.ndim == 2 else out[0]


def _stat(c: np.ndarray, sign: int) -> np.ndarray:
    return (sign * c).max(axis=-1) if sign else np.abs(c).max(axis=-1)


# ------------------------------------------------------------------------------------ surrogates
def phase_surrogates(x: np.ndarray, B: int, rng: np.random.Generator) -> np.ndarray:
    n = len(x)
    f = np.fft.rfft(x - x.mean())
    ph = rng.uniform(0, 2 * np.pi, size=(B, len(f)))
    ph[:, 0] = 0.0
    if n % 2 == 0:
        ph[:, -1] = 0.0  # Nyquist term must stay real
    return np.fft.irfft(f[None, :] * np.exp(1j * ph), n=n, axis=1)


PHASE_TOL = 1e-9  # |coefficient| / ||spectrum|| below this is zero in exact arithmetic: its phase is undefined


TIE_TOL = 1e-9  # two correlation-scale statistics closer than this are the same value (v0.2.10, R8-04)


def exceedances(null: np.ndarray, obs: float) -> int:
    """How many null statistics are at least as large as the observed one (the inclusive Monte Carlo rule).

    Ties (v0.2.10, review finding R8-04). For integer-valued series the observed peak and a surrogate peak can be
    exactly equal: both are square roots of ratios of integers. Computed in floating point they differ by
    rounding error (~1e-16), in a direction that depends on the units of the input, so v0.2.9 counted the same
    tie in one unit and not in another and the p-value moved by 1/(B+1) across 0.05. Statistics here are
    correlations (unit-free, at most 1 in absolute value), so a null value within TIE_TOL = 1e-9 below the
    observed one is counted as equal, i.e. as an exceedance, which is the rule's intended treatment of ties.
    In exact integer arithmetic over 205,766 surrogate comparisons from fresh discrete trials of 48, 120 and
    300 months (the v0.2.10 tie census), exact ties differed by at most 2.8e-16 in floating point and distinct
    statistics by at least 9.9e-8, so 1e-9 lies orders of magnitude from both. The rule errs only in the conservative direction: treating two
    statistics within 1e-9 as tied can raise p by one draw, never lower it.
    """
    return int(np.sum(np.asarray(null) >= obs - TIE_TOL))


def best_lag(values: np.ndarray) -> int:
    """The lag of the peak statistic. Lags whose statistics tie within TIE_TOL are the same peak, and the
    earliest is reported (v0.2.10): with integer-valued data two lags can tie exactly, and v0.2.9's argmax let
    rounding error, i.e. the data's units, choose between them."""
    v = np.asarray(values, float)
    return int(np.flatnonzero(v >= np.max(v) - TIE_TOL)[0])


def iaaft_surrogates(x: np.ndarray, B: int, rng: np.random.Generator, iters: int = 30) -> np.ndarray:
    """Iterative amplitude-adjusted Fourier surrogates (Schreiber & Schmitz 1996).

    Preserve both the periodogram (approximately) and the exact marginal distribution of x,
    so heavy tails survive into the null.

    Undefined phases (v0.2.9, review finding R7-04). Each iteration keeps the phases of the current iterate
    and imposes the target amplitudes. When a Fourier coefficient of the iterate is zero in exact arithmetic,
    its phase is undefined, and ``np.angle`` returns whatever direction the rounding error happens to point
    in; the target amplitude at that frequency is then injected along that arbitrary direction. Integer-valued
    series (0/1 indicators, counts, quantized data) produce such exact zeros routinely, so v0.2.8's surrogates,
    and the p-value built on them, changed when the data were multiplied by 100, and differed between
    platforms. A coefficient whose magnitude is below ``PHASE_TOL`` times the norm of its spectrum (rounding
    error is ~1e-16 of it; the threshold is relative, so it does not depend on units) now gets a phase drawn
    uniformly at random, as the method intends for a coefficient that carries no phase information. Those
    draws come from a stream spawned from ``rng``, which leaves ``rng``'s own sequence untouched: a series
    with no undefined phase (any continuous series in practice) gets exactly the surrogates v0.2.8 gave it.
    The Nyquist coefficient of an even-length series must stay real, so its undefined phase is 0 or pi.
    """
    n = len(x)
    xs = np.sort(x)
    amp = np.abs(np.fft.rfft(x - x.mean()))
    S = np.stack([rng.permutation(x) for _ in range(B)])
    spare = None
    for _ in range(iters):
        f = np.fft.rfft(S - S.mean(axis=1, keepdims=True), axis=1)
        phase = np.angle(f)
        undefined = np.abs(f) <= PHASE_TOL * np.linalg.norm(f, axis=1, keepdims=True)
        undefined[:, 0] = False  # the mean: its target amplitude is zero
        if undefined.any():
            if spare is None:
                spare = rng.spawn(1)[0]
            phase[undefined] = spare.uniform(0, 2 * np.pi, size=int(undefined.sum()))
            if n % 2 == 0:
                nyq = undefined[:, -1]
                phase[nyq, -1] = np.where(np.cos(phase[nyq, -1]) >= 0, 0.0, np.pi)
        S = np.fft.irfft(amp[None, :] * np.exp(1j * phase), n=n, axis=1)
        ranks = np.argsort(np.argsort(S, axis=1), axis=1)
        S = xs[ranks]
    return S


def fit_ar(x: np.ndarray, pmax: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """AR(p) by Yule–Walker (Toeplitz solve) with p chosen by AIC. Returns (phi, residuals).

    v0.2.8: every candidate order is scored on the same estimation sample (observations pmax..n-1), as AIC
    comparisons require. v0.2.7 scored order p on its own n - p residuals and order 0 on all n observations,
    so rescaling the data by s moved the comparison by 2·p·log(s): the chosen order, and the significance test
    built on it, depended on the units of the data (multiplying a series by 100 drove the choice to pmax).
    """
    from scipy.linalg import solve_toeplitz

    n = len(x)
    pmax = pmax or int(min(24, max(1, n // 10)))
    xc = x - x.mean()
    acov = np.array([xc[: n - k] @ xc[k:] / n for k in range(pmax + 1)])
    m = n - pmax  # common estimation sample for every candidate order
    best = (m * np.log(xc[pmax:].var()), np.array([]), xc)
    for p in range(1, pmax + 1):
        phi = solve_toeplitz(acov[:p], acov[1 : p + 1])
        resid = signal.lfilter(np.r_[1, -phi], [1], xc)[p:]
        aic = m * np.log(resid[pmax - p :].var()) + 2 * p
        if aic < best[0]:
            best = (aic, phi, resid)
    return best[1], best[2]


def sieve_surrogates(x: np.ndarray, B: int, rng: np.random.Generator) -> np.ndarray:
    n = len(x)
    phi, resid = fit_ar(x)
    resid = resid - resid.mean()
    burn = 200
    e = rng.choice(resid, size=(B, n + burn), replace=True)
    sims = signal.lfilter([1], np.r_[1, -phi] if len(phi) else [1], e, axis=1)
    return sims[:, burn:]


# ------------------------------------------------------------------------------------ tests
def peak_test(
    x: pd.Series | np.ndarray,
    y: pd.Series | np.ndarray,
    max_lag: int = 30,
    sign: int = 0,
    method: str = "pw_iaaft",
    n_null: int = 499,
    seed: int = 0,
) -> dict:
    """Family-wise p-value for the best lead of x on y over lags 0..max_lag."""
    if isinstance(x, pd.Series):
        xa, ya, idx = contiguous_pair(x, y)
    else:
        xa, ya, idx = np.asarray(x, float), np.asarray(y, float), None
    n = len(xa)
    K = int(min(max_lag, max(1, n // 4)))
    if n < 48:
        return {
            "p_familywise": np.nan,
            "lag": None,
            "stat": np.nan,
            "n": n,
            "method": method,
            "available": False,
            "note": f"unavailable: longest run of consecutive observed months is {n} (< 48)",
        }
    obs_c = lag_corrs(xa, ya, K)

    def undefined(why: str) -> dict:
        # The peak over a family of lags is defined only if every member is. A missing statistic must
        # never be compared with the null: every comparison with NaN is False, which would return the
        # smallest attainable p-value, 1/(n_null + 1), for a test that never happened.
        return {
            "p_familywise": np.nan,
            "lag": None,
            "stat": np.nan,
            "null_95": np.nan,
            "n": n,
            "method": method,
            "available": False,
            "note": f"unavailable: {why}",
        }

    if not np.isfinite(obs_c).all():
        bad = int((~np.isfinite(obs_c)).sum())
        return undefined(
            f"{bad} of {K + 1} lag correlations are undefined (a series is constant over part of the lag range)"
        )
    obs = float(_stat(obs_c, sign))
    lag = best_lag(sign * obs_c if sign else np.abs(obs_c))
    rng = np.random.default_rng(seed)
    null95 = np.nan
    if method in ("pw_phase", "pw_iaaft"):
        phi, _ = fit_ar(xa)
        filt = np.r_[1, -phi] if len(phi) else np.array([1.0])
        p0 = len(phi)
        ex = signal.lfilter(filt, [1], xa - xa.mean())[p0:]
        ey = signal.lfilter(filt, [1], ya - ya.mean())[p0:]
        c = lag_corrs(ex, ey, K)
        if not np.isfinite(c).all():
            return undefined("lag correlations of the prewhitened series are undefined")
        obs = float(_stat(c, sign))
        lag = best_lag(sign * c if sign else np.abs(c))
        gen = phase_surrogates if method == "pw_phase" else iaaft_surrogates
        null = _stat(lag_corrs(gen(ex, n_null, rng), ey, K), sign)
        if not np.isfinite(null).all():
            return undefined("the surrogate null distribution is undefined")
        p = (1 + exceedances(null, obs)) / (n_null + 1)
        null95 = float(np.quantile(null, 0.95))
    elif method in ("phase", "sieve"):
        S = phase_surrogates(xa, n_null, rng) if method == "phase" else sieve_surrogates(xa, n_null, rng)
        null = _stat(lag_corrs(S, ya, K), sign)
        if not np.isfinite(null).all():
            return undefined("the surrogate null distribution is undefined")
        p = (1 + exceedances(null, obs)) / (n_null + 1)
        null95 = float(np.quantile(null, 0.95))
    elif method == "prewhiten":
        phi, _ = fit_ar(xa)
        filt = np.r_[1, -phi] if len(phi) else np.array([1.0])
        p0 = len(phi)
        ex = signal.lfilter(filt, [1], xa - xa.mean())[p0:]
        ey = signal.lfilter(filt, [1], ya - ya.mean())[p0:]
        c = lag_corrs(ex, ey, K)
        if not np.isfinite(c).all():
            return undefined("lag correlations of the prewhitened series are undefined")
        m = float(_stat(c, sign))
        nk = len(ex) - np.arange(K + 1)
        if sign:
            p_each = stats.norm.sf(m * np.sqrt(nk))
        else:
            p_each = 2 * stats.norm.sf(m * np.sqrt(nk))
        p = float(1 - np.prod(1 - p_each))
        lag = best_lag(sign * c if sign else np.abs(c))
        obs = m
    elif method == "circular":
        xs = (xa - xa.mean()) / xa.std()
        ys = (ya - ya.mean()) / ya.std()
        # circular cross-correlation at every alignment via FFT
        cc = np.fft.irfft(np.conj(np.fft.rfft(xs)) * np.fft.rfft(ys), n=n) / n  # cc[e] = mean x_t * y_{t+e}
        win = np.array([_stat(cc[(np.arange(K + 1) + s) % n], sign) for s in range(n)])
        obs = float(win[0])
        p = exceedances(win, obs) / len(win)  # exact rank p under circular exchangeability (ties conservative)
    else:
        raise ValueError(f"unknown method {method!r}; choose from {METHODS}")
    return {
        "p_familywise": float(p),
        "lag": lag,
        "stat": obs,
        "null_95": null95,
        "n": n,
        "n_lags": K + 1,
        "method": method,
        "start": None if idx is None else idx[0],
        "end": None if idx is None else idx[-1],
    }
