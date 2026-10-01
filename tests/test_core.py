import unittest
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
from scipy.integrate import quad
from options_hedging.black import price, greeks, implied_vol
from options_hedging.smile import Surface, fit_surface
from options_hedging.ledger import FuturesLedger
from options_hedging.quotes import snapshot
from options_hedging.evaluation import paired_gain_ci


class BlackTests(unittest.TestCase):
    def test_parity_grid(self):
        for f in [80,100,130]:
            for k in [90,100,120]:
                for tau in [.01,.2,2]:
                    for vol in [.1,.3,.8]:
                        d=np.exp(-.04*tau)
                        self.assertAlmostEqual(float(price(f,k,tau,vol,d)-price(f,k,tau,vol,d,"put")),d*(f-k),places=11)

    def test_discounted_expectation_quadrature(self):
        f,k,tau,vol,d=100,110,.3,.27,.98
        value=quad(lambda z:max(f*np.exp(-vol**2*tau/2+vol*np.sqrt(tau)*z)-k,0)*np.exp(-z*z/2)/np.sqrt(2*np.pi),-10,10,epsabs=1e-10)[0]*d
        self.assertAlmostEqual(float(price(f,k,tau,vol,d)),value,places=7)

    def test_greeks(self):
        f,k,t,v,d=5000,5050,.2,.23,.992
        for right in ["call","put"]:
            g=greeks(f,k,t,v,d,right)
            bump=.05
            delta=(price(f+bump,k,t,v,d,right)-price(f-bump,k,t,v,d,right))/(2*bump)
            gamma=(price(f+bump,k,t,v,d,right)-2*price(f,k,t,v,d,right)+price(f-bump,k,t,v,d,right))/bump**2
            vega=(price(f,k,t,v+1e-5,d,right)-price(f,k,t,v-1e-5,d,right))/(2e-5)
            self.assertAlmostEqual(float(g["delta"]),float(delta),places=8)
            self.assertAlmostEqual(float(g["gamma"]),float(gamma),places=7)
            self.assertAlmostEqual(float(g["vega"]),float(vega),places=5)
        self.assertAlmostEqual(float(greeks(f,k,t,v,d)["delta"]-greeks(f,k,t,v,d,"put")["delta"]),d)

    def test_iv_roundtrips(self):
        for k in [90,100,110]:
            for t in [.1,.5,1]:
                for vol in [.15,.3,.7]:
                    for right in ["call","put"]:
                        p=float(price(100,k,t,vol,.99,right))
                        self.assertAlmostEqual(implied_vol(p,100,k,t,.99,right),vol,places=8)

    def test_boundaries(self):
        self.assertEqual(float(price(100,90,0,.2)),10)
        self.assertEqual(float(price(100,90,.2,0,.99)),9.9)
        self.assertEqual(implied_vol(9.9,100,90,.2,.99),0)
        for p in [-1,100,101]:
            with self.assertRaises(ValueError): implied_vol(p,100,100,.2)
        with self.assertRaises(ValueError): greeks(100,100,0,.2)
        with self.assertRaises(ValueError): price(-1,100,.1,.2)
        with self.assertRaises(ValueError): price(100,100,.1,.2,right="bad")


class SmileTests(unittest.TestCase):
    def setUp(self):
        self.s=Surface(np.array([.05,.1,.2]),np.array([.002,.0045,.01]),-.6,.7)

    def test_slope_and_delta_conventions(self):
        f,k,t,d=5000,4900,.1,.996
        sigma=self.s.volatility(np.log(k/f),t)
        h=.01
        sticky_strike=(price(f+h,k,t,sigma,d)-price(f-h,k,t,sigma,d))/(2*h)
        sticky_moneyness=(price(f+h,k,t,self.s.volatility(np.log(k/(f+h)),t),d)-price(f-h,k,t,self.s.volatility(np.log(k/(f-h)),t),d))/(2*h)
        self.assertAlmostEqual(float(self.s.delta(f,k,t,d)),float(sticky_strike),places=8)
        self.assertAlmostEqual(float(self.s.delta(f,k,t,d,convention="sticky_moneyness")),float(sticky_moneyness),places=8)
        self.assertGreater(abs(float(sticky_strike-sticky_moneyness)),.001)

    def test_flat_limit(self):
        s=Surface(np.array([.1]),np.array([.004]),0,0)
        self.assertEqual(float(s.slope(0,.1)),0)
        self.assertEqual(float(s.delta(100,100,.1)),float(s.delta(100,100,.1,convention="sticky_moneyness")))

    def test_constraints_and_calendar(self):
        k=np.linspace(-1,1,201)
        self.assertTrue(np.all(self.s.variance(k,.2)>=self.s.variance(k,.1)))
        strike=np.linspace(3000,7000,401)
        values=price(5000,strike,.1,self.s.volatility(np.log(strike/5000),.1))
        self.assertTrue(np.all(np.diff(values)<=1e-9))
        self.assertTrue(np.all(np.diff(values,2)>=-1e-9))
        with self.assertRaises(ValueError): self.s.volatility(0,.3)
        with self.assertRaises(ValueError): Surface([.1],[.04],.5,3)
        with self.assertRaises(ValueError): Surface([.1,.2],[.03,.02],0,.2)

    def test_calibration_recovery_and_flat_baseline(self):
        t=np.repeat(self.s.maturities,21)
        k=np.tile(np.linspace(-.08,.08,21),3)
        strike=5000*np.exp(k); d=np.exp(-.04*t)
        right=np.where(k<0,"put","call")
        vol=self.s.volatility(k,t)
        p=np.where(right=="call",price(5000,strike,t,vol,d),price(5000,strike,t,vol,d,"put"))
        fitted,info=fit_surface(5000,strike,t,p,np.ones(len(t)),d,right)
        self.assertTrue(info["success"])
        self.assertLess(info["weighted_rmse"],1e-5)
        self.assertLess(np.max(abs(fitted.volatility(k,t)-vol)),1e-6)
        _,flatinfo=fit_surface(5000,strike,t,p,np.ones(len(t)),d,right,flat=True)
        self.assertGreater(flatinfo["weighted_rmse"],1)


class LedgerTests(unittest.TestCase):
    def setUp(self): self.t=datetime(2024,1,2,tzinfo=timezone.utc)

    def test_no_notional_and_roundtrip_costs(self):
        a=FuturesLedger(self.t)
        a.trade(self.t,.5,100.125,1.5)
        self.assertAlmostEqual(a.cash,-.75)
        a.trade(self.t,0,99.875,1.5)
        self.assertAlmostEqual(a.cash,-7.75)
        self.assertEqual(a.quantity,0)

    def test_settlement_preserves_wealth(self):
        a=FuturesLedger(self.t)
        a.trade(self.t,2,100)
        before=a.wealth(103)
        a.settle(self.t,103)
        self.assertAlmostEqual(a.wealth(103),before)
        self.assertAlmostEqual(a.cash,300)
        self.assertEqual(a.unrealized(103),0)

    def test_partial_close_and_reverse(self):
        a=FuturesLedger(self.t)
        a.trade(self.t,2,100)
        a.trade(self.t,3,102)
        a.trade(self.t,1.5,104)
        self.assertAlmostEqual(a.cash,300)
        self.assertAlmostEqual(a.wealth(104),500)
        a.trade(self.t,-1,103)
        self.assertAlmostEqual(a.cash,425)
        a.trade(self.t,0,101)
        self.assertAlmostEqual(a.cash,525)

    def test_interest_rates_and_order(self):
        a=FuturesLedger(self.t,cash=100,lend_rate=.03,borrow_rate=.06)
        a.advance(self.t+timedelta(days=365))
        self.assertAlmostEqual(a.cash,100*np.exp(.03))
        b=FuturesLedger(self.t,cash=-100,lend_rate=.03,borrow_rate=.06)
        b.advance(self.t+timedelta(days=365))
        self.assertAlmostEqual(b.cash,-100*np.exp(.06))
        with self.assertRaises(ValueError): a.advance(self.t)

    def test_option_hedge_sign_and_hand_ledger(self):
        a=FuturesLedger(self.t)
        a.cashflow(self.t,50*5) # short option receives premium
        a.trade(self.t,.5,100)
        a.settle(self.t,102)
        a.trade(self.t,0,104)
        a.cashflow(self.t,-50*6,"option_close")
        self.assertAlmostEqual(a.cash,50) # 250 + 100 - 300


class QuoteTests(unittest.TestCase):
    def setUp(self):
        self.t=pd.Timestamp("2024-01-02T15:45:00Z")
        self.q=pd.DataFrame({"instrument_id":[1,1,1],"received_time":[self.t-pd.Timedelta(seconds=10),self.t+pd.Timedelta(seconds=1),self.t+pd.Timedelta(seconds=2)],"quote_time":[self.t-pd.Timedelta(seconds=11),self.t,self.t+pd.Timedelta(seconds=1)],"bid":[10,12,14],"ask":[11,11,15],"bid_size":[1,1,1],"ask_size":[1,1,1]})

    def test_no_future_join_or_resurrection(self):
        d=pd.DataFrame({"instrument_id":[1,1],"decision_time":[self.t,self.t+pd.Timedelta(seconds=1)]})
        out=snapshot(self.q,d)
        self.assertEqual(out.bid.tolist(),[10,12])
        self.assertEqual(out.valid.tolist(),[True,False])

    def test_stale_quote(self):
        d=pd.DataFrame({"instrument_id":[1],"decision_time":[self.t]})
        self.assertFalse(snapshot(self.q,d,max_age_seconds=5).valid.iloc[0])

    def test_missing_age_is_not_invented(self):
        q=self.q.copy(); q.loc[0,"quote_time"]=pd.NaT
        with self.assertRaises(ValueError): snapshot(q,pd.DataFrame({"instrument_id":[1],"decision_time":[self.t]}))


class InferenceTests(unittest.TestCase):
    def test_identical_and_proportional_losses(self):
        a=np.arange(1,101,dtype=float)
        same=paired_gain_ci(a,a,draws=100)
        self.assertEqual(same["ci95"],[0,0])
        better=paired_gain_ci(a,.8*a,draws=100)
        np.testing.assert_allclose(better["ci95"],[.2,.2],atol=1e-14)


if __name__ == "__main__": unittest.main()
