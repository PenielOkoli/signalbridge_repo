"""Future domain boundaries. No adapters, background tasks or live broker."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol


@dataclass(frozen=True)
class Instrument:
    venue: Literal["bybit", "mexc"]
    market: Literal["perpetual", "spot"]
    symbol: str


@dataclass(frozen=True)
class Observation:
    instrument: Instrument
    price: Decimal
    observed_at: datetime


class PublicMarketData(Protocol):
    async def latest(self, instrument: Instrument) -> Observation: ...


class MarketScanner(Protocol):
    def select(self, observations: tuple[Observation, ...]) -> tuple[Instrument, ...]: ...


class Research(Protocol):
    def analyze(self, observation: Observation) -> str: ...


class RiskManagement(Protocol):
    def permits(self, proposed_loss_usd: Decimal, open_risk_usd: Decimal) -> bool: ...


class SimulatedExecution(Protocol):
    def simulate(self, decision_id: str, observation: Observation, units: Decimal) -> str: ...


class PaperPortfolio(Protocol):
    def equity_usd(self) -> Decimal: ...


class DecisionJournal(Protocol):
    def record(self, decision_id: str, reason: str) -> None: ...


class Notifications(Protocol):
    async def notify(self, message: str) -> None: ...


class HistoricalBacktest(Protocol):
    def replay(self, history: tuple[Observation, ...], capital_usd: Decimal) -> Decimal: ...
