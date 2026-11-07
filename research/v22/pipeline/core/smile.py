"""Constrained power-law SSVI over one underlying future and finite maturities.

Based on Gatheral & Jacquier, arXiv:1204.0646, section 4. No dynamic model
is implied. Calendar constraints must not be used across different futures.
"""
from dataclasses import dataclass
import numpy as np
from scipy.special import expit
from scipy.optimize import least_squares
from .black import price, greeks


@dataclass(frozen=True)
class Surface:
    maturities: np.ndarray
    theta: np.ndarray
    rho: float
    eta: float

    def __post_init__(self):
        t, th = np.asarray(self.maturities, float).copy(), np.asarray(self.theta, float).copy()
        if (t.ndim != 1 or len(t) == 0 or th.shape != t.shape
                or not np.all(np.isfinite(t)) or not np.all(np.isfinite(th))
                or np.any(t <= 0) or np.any(th <= 0) or np.any(np.diff(t) <= 0)
                or np.any(np.diff(th) < 0)):
            raise ValueError("Positive ordered maturities and nondecreasing total variances required")
        if not np.isfinite(self.rho) or not np.isfinite(self.eta):
            raise ValueError("Finite parameters required")
        if abs(self.rho) >= 1 or self.eta < 0:
            raise ValueError("Invalid SSVI parameters")
        if self.eta*np.sqrt(th[-1])*(1+abs(self.rho)) >= 4:
            raise ValueError("SSVI wing condition fails")
        if self.eta**2*(1+abs(self.rho)) > 4:
            raise ValueError("SSVI butterfly sufficient condition fails")
        t.setflags(write=False); th.setflags(write=False)
        object.__setattr__(self, "maturities", t)
        object.__setattr__(self, "theta", th)

    def _theta(self, tau):
        tau = np.asarray(tau, float)
        if np.any(~np.isfinite(tau)) or np.any(tau < self.maturities[0]-1e-12) or np.any(tau > self.maturities[-1]+1e-12):
            raise ValueError("No maturity extrapolation")
        return np.interp(tau, self.maturities, self.theta)

    def variance(self, k, tau):
        theta = self._theta(tau)
        z = self.eta / np.sqrt(theta) * np.asarray(k)
        return theta/2 * (1+self.rho*z+np.sqrt((z+self.rho)**2+1-self.rho**2))

    def volatility(self, k, tau):
        return np.sqrt(self.variance(k, tau)/tau)

    def slope(self, k, tau):
        theta = self._theta(tau)
        phi = self.eta / np.sqrt(theta)
        z = phi*np.asarray(k)+self.rho
        wk = theta*phi/2*(self.rho+z/np.sqrt(z*z+1-self.rho**2))
        return wk/(2*np.asarray(tau)*self.volatility(k, tau))

    def delta(self, f, strike, tau, discount=1, right="call", convention="sticky_strike"):
        k = np.log(np.asarray(strike)/f)
        sigma = self.volatility(k, tau)
        g = greeks(f, strike, tau, sigma, discount, right)
        if convention == "sticky_strike":
            return g["delta"]
        if convention == "sticky_moneyness":
            return g["delta"]-g["vega"]*self.slope(k, tau)/f
        raise ValueError("Unknown convention")


def fit_surface(f, strike, tau, observed, scale, discount=1, right=None, flat=False):
    """Weighted price least squares, multi-start. Caller supplies cleaned quotes.

    Returns a Surface plus optimizer diagnostics. Flat eta=0 is the baseline.
    Each fitted maturity must have at least 3 distinct strikes. This numerical
    guard is weaker than the empirical protocol's 15-strike requirement.
    """
    strike, tau, observed, scale, discount = np.broadcast_arrays(
        *[np.asarray(x, float) for x in (strike, tau, observed, scale, discount)])
    if strike.ndim != 1 or len(strike) == 0 or not np.isfinite(f) or f <= 0:
        raise ValueError("Nonempty one-dimensional quote arrays and positive future required")
    if any(np.any(~np.isfinite(x)) for x in (strike,tau,observed,scale,discount)):
        raise ValueError("Nonfinite quote input")
    if np.any(scale <= 0) or np.any(observed < 0) or np.any(tau <= 0) or np.any(strike <= 0) or np.any(discount <= 0):
        raise ValueError("Invalid quote input")
    rights = np.asarray(right if right is not None else np.where(strike < f,"put","call"))
    if rights.shape != strike.shape or not np.all(np.isin(rights,["call","put"])):
        raise ValueError("One valid option right per quote required")
    ts = np.unique(tau)
    if any(len(np.unique(strike[tau == t])) < 3 for t in ts):
        raise ValueError("Too few strikes")
    n = len(ts)
    def decode(x):
        theta = np.cumsum(np.exp(x[:n]))
        if flat:
            return Surface(ts, theta, 0, 0)
        rho = .999*np.tanh(x[n])
        cap = min(np.sqrt(3.999/(1+abs(rho))),3.999/(np.sqrt(theta[-1])*(1+abs(rho))))
        return Surface(ts, theta, rho, cap*expit(x[n+1]))
    def residual(x):
        s = decode(x)
        vol = s.volatility(np.log(strike/f),tau)
        values = np.where(rights=="call",price(f,strike,tau,vol,discount,"call"),
                          price(f,strike,tau,vol,discount,"put"))
        return (values-observed)/scale
    increment = np.diff(np.r_[0, .20**2*ts])
    base = np.log(increment)
    starts = [base] if flat else [np.r_[base,r,-.8] for r in (-1.,0.,1.)]
    fits = [least_squares(residual,x,bounds=(-25,10),max_nfev=1500,
                          ftol=1e-10,xtol=1e-10,gtol=1e-10) for x in starts]
    successful = [x for x in fits if x.success and np.all(np.isfinite(x.fun))]
    if not successful:
        raise RuntimeError("Calibration failed on every start")
    best = min(successful, key=lambda x: np.dot(x.fun,x.fun))
    return decode(best.x), {"success":bool(best.success),"weighted_rmse":float(np.sqrt(np.mean(best.fun**2))),
                           "evaluations":int(best.nfev),"successful_starts":len(successful),
                           "optimality":float(best.optimality)}
