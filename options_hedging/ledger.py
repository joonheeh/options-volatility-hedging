"""Single-future event ledger with real cash and separate unrealized P&L.

Trade at execution prices: do not separately subtract spreads. FIFO realizes
closed lots; exchange settlement realizes open lots and resets their bases.
Dates are timezone-aware. Rates are continuously compounded ACT/365 inputs.
No margin model, taxes, automatic expiry or corporate-action handling.
"""
from dataclasses import dataclass, field
from datetime import datetime
import math


@dataclass
class FuturesLedger:
    now: datetime
    multiplier: float = 50.0
    cash: float = 0.0
    lend_rate: float = 0.0
    borrow_rate: float = 0.0
    lots: list = field(default_factory=list)
    history: list = field(default_factory=list)

    def __post_init__(self):
        if self.now.tzinfo is None or self.now.utcoffset() is None:
            raise ValueError("Timezone-aware timestamps required")
        if not all(math.isfinite(v) for v in (self.multiplier,self.cash,self.lend_rate,self.borrow_rate)) or self.multiplier <= 0:
            raise ValueError("Invalid ledger parameters")
        if self.lots:
            raise ValueError("Initialize empty, then enter positions through trade")

    @property
    def quantity(self):
        return sum(q for q, _ in self.lots)

    def advance(self, when):
        if when.tzinfo is None or when.utcoffset() is None or when < self.now:
            raise ValueError("Chronological timezone-aware events required")
        dt = (when-self.now).total_seconds()/(365*86400)
        old = self.cash
        self.cash *= math.exp((self.lend_rate if self.cash >= 0 else self.borrow_rate)*dt)
        self.now = when
        if dt:
            self._record("interest", self.cash-old)

    def _record(self, kind, amount):
        self.history.append({"time":self.now.isoformat(),"kind":kind,"amount":amount,
                             "cash":self.cash,"futures_quantity":self.quantity})

    def cashflow(self, when, amount, kind="option_premium"):
        if not math.isfinite(amount):
            raise ValueError("Finite cashflow required")
        self.advance(when)
        self.cash += amount
        self._record(kind,amount)

    def trade(self, when, target, execution_price, fee_per_contract=0):
        if not all(math.isfinite(x) for x in (target,execution_price,fee_per_contract)) or execution_price <= 0 or fee_per_contract < 0:
            raise ValueError("Invalid futures trade")
        self.advance(when)
        change = target-self.quantity
        fee = abs(change)*fee_per_contract
        remainder, realized = change, 0.0
        while self.lots and remainder*self.lots[0][0] < 0:
            qty, basis = self.lots[0]
            closed = min(abs(qty),abs(remainder))
            direction = math.copysign(1,qty)
            realized += closed*direction*self.multiplier*(execution_price-basis)
            qty -= closed*direction
            remainder += closed*direction
            if abs(qty) < 1e-12:
                self.lots.pop(0)
            else:
                self.lots[0] = [qty,basis]
        if abs(remainder) > 1e-12:
            self.lots.append([remainder,execution_price])
        self.cash += realized-fee
        self._record("trade_realized_less_fee",realized-fee)

    def settle(self, when, settlement_price):
        if not math.isfinite(settlement_price) or settlement_price <= 0:
            raise ValueError("Invalid settlement")
        self.advance(when)
        variation = self.unrealized(settlement_price)
        self.cash += variation
        self.lots = [[q,settlement_price] for q,_ in self.lots]
        self._record("variation_margin",variation)

    def unrealized(self, mark):
        if not math.isfinite(mark) or mark <= 0:
            raise ValueError("Invalid mark")
        return sum(q*self.multiplier*(mark-basis) for q,basis in self.lots)

    def wealth(self, future_mark, option_quantity=0, option_mark=0, option_multiplier=50):
        return self.cash+self.unrealized(future_mark)+option_quantity*option_multiplier*option_mark
