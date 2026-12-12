"""Data models and timeframe definitions for devinvest."""

from dataclasses import dataclass, field
from typing import List, Optional


TIMEFRAMES = [
    ("1D", "1d", "5m"),
    ("5D", "5d", "15m"),
    ("1M", "1mo", "1d"),
    ("6M", "6mo", "1d"),
    ("1A", "1y", "1wk"),
    ("5A", "5y", "1mo"),
]

TIMEFRAME_MAP = {label: (yf_range, yf_interval) for label, yf_range, yf_interval in TIMEFRAMES}


@dataclass
class QuoteData:
    symbol: str
    name: str
    currency: str
    price: float
    open_price: Optional[float]
    close_price: Optional[float]
    prev_close: Optional[float]
    high: Optional[float]
    low: Optional[float]
    change: float
    change_percent: float
    exchange: str = ""
    market_time: int = 0


@dataclass
class ChartData:
    quote: QuoteData
    timeframe: str
    timestamps: List[int] = field(default_factory=list)
    closes: List[float] = field(default_factory=list)
    opens: List[float] = field(default_factory=list)
    highs: List[float] = field(default_factory=list)
    lows: List[float] = field(default_factory=list)


@dataclass
class SearchResult:
    symbol: str
    name: str
    exchange: str
    category: str = "Ação"
