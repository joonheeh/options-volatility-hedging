# Pricing and hedge accounting: worked foundations

30 September 2026. This note documents implemented mathematics. It contains no market evidence.

## 1. Why Black uses the future rather than spot

Let F_t be the price of the particular future delivered by the option, K its strike, and T the option expiry. Under a pricing measure with deterministic interest rates, assume

\[
dF_t=\sigma F_t\,dW_t,\qquad
F_T=F_t\exp\{-\tfrac12\sigma^2\tau+\sigma\sqrt\tau Z\},\quad Z\sim N(0,1),
\]

where tau = T-t in years. This is a model assumption, not a statement about observed futures returns. For a premium-paid-upfront European call, with D=exp(-r tau),

\[
C=D\mathbb E[(F_T-K)^+].
\]

The exercise condition F_T>K is Z>-d2, where

\[
d_2=\frac{\log(F_t/K)-\sigma^2\tau/2}{\sigma\sqrt\tau},
\qquad d_1=d_2+\sigma\sqrt\tau.
\]

Split the expectation into two terms. The strike term is K Pr(Z>-d2)=K N(d2). Completing the square in the Gaussian density gives

\[
\mathbb E[F_T1_{F_T>K}]=F_t N(d_1).
\]

Therefore C=D[F N(d1)-K N(d2)]. Since (x-K)^+-(K-x)^+=x-K and E[F_T]=F,

\[
C-P=D(F-K).
\]

This is a futures-option formula. Applying an additional stock dividend yield to the observed future would count carry twice. A futures-style margined option needs different treatment; the real-contract margin convention remains a data gate.

At expiration, ES exercise creates a future at strike. Treating the claim as intrinsic value is an idealization valid for the mathematical model if that future is immediately valued/liquidated at the same terminal mark without friction. The synthetic convergence experiment uses this idealization. The proposed empirical five-day experiment closes before expiry.

## 2. Derive the Greeks, with units

Use the identity F phi(d1)=K phi(d2). When differentiating C with respect to F, the terms involving derivatives of the two CDF arguments cancel:

\[
\delta_C=DN(d_1),\qquad\delta_P=D[N(d_1)-1].
\]

Differentiate delta once more, and price with respect to sigma:

\[
\Gamma=\frac{D\phi(d_1)}{F\sigma\sqrt\tau},\qquad
\nu=DF\phi(d_1)\sqrt\tau.
\]

Prices are in index points. Delta is option points per futures point. Vega is option points per **1.00** change in decimal volatility; the value for a one-percentage-point change is 0.01 nu. Dollar quantities multiply by the option multiplier. The futures delta contains D: using N(d1) alone implicitly changes the discounting convention.

At positive tau, Black price is strictly increasing in sigma except numerically degenerate wings, making bracketed inversion possible. Call bounds are D max(F-K,0) <= C < DF; put bounds are D max(K-F,0) <= P < DK for finite sigma. At intrinsic value the zero-volatility limit is returned. Expiry has no identifiable implied volatility.

For small quote errors, Delta sigma approximately equals Delta price / vega. A tiny vega makes IV unstable even when the price error looks small. This motivates excluding deep wings rather than optimizing an IV score blindly. The code rejects impossible prices and does not claim to identify volatility below its price tolerance.

## 3. A surface does not determine its own delta

Let sigma=Sigma(F,K,T). A pricing function B(F,K,tau,sigma) has total sensitivity

\[
\frac{dB}{dF}=B_F+B_\sigma\Sigma_F.
\]

Sticky strike declares Sigma_F=0. For sticky log-moneyness, sigma=s(k,tau), k=log(K/F), with shape parameters fixed. Since dk/dF=-1/F,

\[
\delta_{SM}=\delta_B-\frac{\nu}{F}s_k.
\]

If the smile slopes downward, s_k<0, this convention raises delta relative to sticky strike. That is a consequence of this particular convention, not a prediction that market implied volatility rises when futures rise. A market volatility/return relationship may have the opposite sign.

For total variance w=sigma^2 tau, s_k=w_k/(2 tau sigma). In the selected SSVI family,

\[
w=\frac\theta2\left[1+\rho\varphi k+\sqrt{(\varphi k+\rho)^2+1-\rho^2}\right],
\quad \varphi=\eta/\sqrt\theta,
\]

\[
w_k=\frac{\theta\varphi}{2}\left[\rho+
\frac{\varphi k+\rho}{\sqrt{(\varphi k+\rho)^2+1-\rho^2}}\right].
\]

The implementation checks analytic deltas against independent central bumps. For sticky strike the evaluated IV stays fixed; for sticky moneyness the surface parameters stay fixed and k changes. Recalibrating to bumped or future quotes would test a different object.

The sufficient constraints implemented for the bounded maturity domain are ordered positive theta, |rho|<1, eta>=0, eta sqrt(theta_max)(1+|rho|)<4, and eta^2(1+|rho|)<=4. These are specializations of Gatheral–Jacquier's SSVI conditions. They are applied only within one underlying-future group. Numerical convexity checks are diagnostics in addition to these analytic restrictions. See [the primary preprint, section 4](https://arxiv.org/abs/1204.0646).

## 4. Self-financing means keeping a cash account

For one short option, receive its market premium and buy h=(m_o/m_f)delta futures. Entering a future does not cost its notional F m_f. It creates future gains/losses and may require collateral.

In an idealized cash-settled-at-each-step ledger,

\[
B_0=m_oC_0-TC_0,\qquad
B_{i+1}=B_i e^{r\Delta t_i}+m_fh_i(F_{i+1}-F_i)-TC_{i+1}.
\]

At a pre-expiry close, Pi=B_H-m_o C_H. At model expiry use the modeled payoff instead. Every model receives the same initial market premium; funding from each model's theoretical price would contaminate a hedge comparison.

The event ledger in `ledger.py` is more explicit. Opening a futures lot stores its executed price as its basis. Closing all or part of it realizes multiplier × closed quantity × direction × (exit price-basis). A settlement event pays variation margin on remaining lots and resets their basis. Between settlement events, the gain remains unrealized. Wealth is cash plus unrealized futures gains plus the marked option position.

Hand example, zero rates and costs: sell one option for 5 points ($250); buy 0.5 future at 100; settle at 102 (receive $50); liquidate at 104 (receive another $50); buy the option back for 6 points ($300). Net P&L is $50. The futures trade never debits $2,500 of notional. Fractional futures here are a research normalization, not a tradeable half-contract.

The event ledger accepts execution prices, so bid/ask cost is already embedded. Deduct fees separately, not the spread again. For example, buy 0.5 future at 100.125 and sell at 99.875 with a $1.50 per-contract per-side fee: the loss is 0.5 × 50 × 0.25 + 0.5 × 1.50 × 2 = $7.75.

The ledger has configurable borrowing/lending rates, but no broker-specific margin engine. Settlement timestamps and premium payment dates must come from actual contract/broker conventions. Its current synthetic example is not a historical clearing replay.

## 5. Where discrete hedge error comes from

For a call value V, expand over a short interval:

\[
\Delta V\approx V_t\Delta t+\delta\Delta F+\tfrac12\Gamma(\Delta F)^2+
\nu\Delta\sigma+V_{F\sigma}\Delta F\Delta\sigma+
\tfrac12V_{\sigma\sigma}(\Delta\sigma)^2.
\]

Subtract the delta hedge and financing. In the constant-volatility Black model, the pricing PDE is V_t + 0.5 sigma^2 F^2 Gamma - rV=0. The leading short-option hedge error is therefore proportional to

\[
-\tfrac12\Gamma[(\Delta F)^2-\sigma^2F^2\Delta t].
\]

The squared move fluctuates even if the model is correct. Smaller time steps reduce this error in aggregate in the ideal model, while more trading raises costs. Overnight jumps, volatility changes, and nonlinear cross terms create additional errors. The synthetic test is an implementation check in a world where assumptions hold; it cannot establish which delta works best in real markets.

## 6. Minimum-variance hedging is a separate statistical problem

For financing-adjusted changes X=Delta V and Y=Delta F, differentiating Var(X-hY) yields

\[
h_{MV}=\operatorname{Cov}(X,Y)/\operatorname{Var}(Y).
\]

Under a local price expansion this is approximately delta + vega Cov(Delta sigma,Delta F)/Var(Delta F). These are real-world conditional moments. A cross-sectional price fit does not estimate them. Minimizing uncentered expected squared error instead gives E[XY]/E[Y^2]; equality with the covariance ratio requires additional mean conditions. Transaction costs further make the optimal decision depend on the existing hedge and trading policy.

## Learning checks before interviews

Explain without code: why delta contains a discount factor; why the two smile deltas differ; why a future is not purchased for its notional; why a calibration-generated SSVI victory is not empirical evidence; why one market move shared by fifty options is not fifty independent observations. The supplied code is AI-assisted scaffolding: understand and independently reproduce these steps before claiming ownership of their reasoning.
