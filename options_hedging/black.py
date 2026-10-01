"""Premium-style Black prices in index points; Greeks per index point.

Futures price, strike, time and volatility may broadcast. Time is in years,
volatility in decimals, discount is a positive discount factor. No dividend
yield is applied to a futures price. Greeks require positive time/volatility.
"""
import numpy as np
from scipy.special import ndtr
from scipy.optimize import brentq


def _inputs(f, k, tau, sigma, discount):
    x = np.broadcast_arrays(*[np.asarray(v, dtype=float)
                              for v in (f, k, tau, sigma, discount)])
    if any(np.any(~np.isfinite(v)) for v in x):
        raise ValueError("Inputs must be finite")
    f, k, tau, sigma, discount = x
    if np.any(f <= 0) or np.any(k <= 0) or np.any(discount <= 0):
        raise ValueError("Futures, strike and discount must be positive")
    if np.any(tau < 0) or np.any(sigma < 0):
        raise ValueError("Time and volatility cannot be negative")
    return x


def _right(right):
    if right not in ("call", "put"):
        raise ValueError("right must be call or put")


def price(f, k, tau, sigma, discount=1.0, right="call"):
    _right(right)
    f, k, tau, sigma, discount = _inputs(f, k, tau, sigma, discount)
    v = sigma * np.sqrt(tau)
    safe = np.where(v > 0, v, 1.0)
    d1 = np.log(f / k) / safe + safe / 2
    d2 = d1 - safe
    # Compute the OTM leg directly, then parity; reduces ITM cancellation.
    c = f * ndtr(d1) - k * ndtr(d2)
    p = k * ndtr(-d2) - f * ndtr(-d1)
    c = np.where(f <= k, c, p + f - k)
    p = np.where(f >= k, p, c + k - f)
    value = c if right == "call" else p
    intrinsic = np.maximum((f-k) if right == "call" else (k-f), 0)
    return discount * np.where(v > 0, np.maximum(value, 0), intrinsic)


def greeks(f, k, tau, sigma, discount=1.0, right="call"):
    _right(right)
    f, k, tau, sigma, discount = _inputs(f, k, tau, sigma, discount)
    if np.any(tau <= 0) or np.any(sigma <= 0):
        raise ValueError("Greeks require positive time and volatility")
    v = sigma * np.sqrt(tau)
    d1 = np.log(f / k) / v + v / 2
    density = np.exp(-d1*d1/2) / np.sqrt(2*np.pi)
    return {"delta": discount * (ndtr(d1) - (right == "put")),
            "gamma": discount*density/(f*v),
            "vega": discount*f*density*np.sqrt(tau)}


def implied_vol(value, f, k, tau, discount=1.0, right="call",
                price_tolerance=1e-10, max_sigma=16.0):
    """Scalar, bracketed inversion. At intrinsic value, return zero.

    Ill-conditioned wing observations may have unidentifiable volatility;
    this routine does not pretend to recover IV below the price tolerance.
    """
    _right(right)
    _inputs(f, k, tau, 0, discount)
    if tau <= 0 or not np.isfinite(value) or price_tolerance <= 0 or max_sigma <= 0:
        raise ValueError("Invalid inversion input")
    lo = float(price(f, k, tau, 0, discount, right))
    hi = discount * (f if right == "call" else k)
    if value < lo-price_tolerance or value >= hi:
        raise ValueError("Price outside finite-volatility Black bounds")
    if abs(value-lo) <= price_tolerance:
        return 0.0
    upper = min(0.5, max_sigma)
    objective = lambda s: float(price(f, k, tau, s, discount, right)) - value
    while objective(upper) < 0 and upper < max_sigma:
        upper = min(2*upper, max_sigma)
    if objective(upper) < 0:
        raise ValueError("IV exceeds configured maximum")
    return brentq(objective, 0, upper, xtol=1e-12, rtol=1e-12)
