"""Yahoo Finance API client with TTL cache and curated B3/US catalogs."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

from .models import ChartData, QuoteData, SearchResult, TIMEFRAME_MAP

USER_AGENT = "Mozilla/5.0"

B3_TICKERS: List[Tuple[str, str]] = [
    ("PETR4.SA", "Petrobras PN"),
    ("PETR3.SA", "Petrobras ON"),
    ("VALE3.SA", "Vale ON"),
    ("ITUB4.SA", "Itaú Unibanco PN"),
    ("BBDC4.SA", "Bradesco PN"),
    ("BBAS3.SA", "Banco do Brasil ON"),
    ("WEGE3.SA", "WEG ON"),
    ("ABEV3.SA", "Ambev ON"),
    ("B3SA3.SA", "B3 ON"),
    ("ITSA4.SA", "Itaúsa PN"),
    ("RENT3.SA", "Localiza ON"),
    ("PRIO3.SA", "Prio ON"),
    ("ELET3.SA", "Eletrobras ON"),
    ("SUZB3.SA", "Suzano ON"),
    ("GGBR4.SA", "Gerdau PN"),
    ("EMBR3.SA", "Embraer ON"),
    ("RADL3.SA", "Raia Drogasil ON"),
    ("RDOR3.SA", "Rede D'Or ON"),
    ("LREN3.SA", "Lojas Renner ON"),
    ("MGLU3.SA", "Magazine Luiza ON"),
    ("HAPV3.SA", "Hapvida ON"),
    ("VIVT3.SA", "Telefônica Brasil ON"),
    ("SBSP3.SA", "Sabesp ON"),
    ("CMIG4.SA", "Cemig PN"),
    ("EQTL3.SA", "Equatorial ON"),
    ("TOTS3.SA", "Totvs ON"),
]

US_TICKERS: List[Tuple[str, str]] = [
    ("^GSPC", "S&P 500"),
    ("^IXIC", "Nasdaq Composite"),
    ("^DJI", "Dow Jones"),
    ("AAPL", "Apple Inc."),
    ("MSFT", "Microsoft Corp."),
    ("NVDA", "NVIDIA Corp."),
    ("GOOGL", "Alphabet Inc."),
    ("AMZN", "Amazon.com Inc."),
    ("META", "Meta Platforms Inc."),
    ("TSLA", "Tesla Inc."),
    ("AMD", "Advanced Micro Devices"),
    ("NFLX", "Netflix Inc."),
    ("JPM", "JPMorgan Chase & Co."),
    ("BRK-B", "Berkshire Hathaway B"),
]

SPECIAL_TICKERS: List[Tuple[str, str, str, str]] = [
    ("^BVSP", "Ibovespa", "B3", "Índice"),
    ("USDBRL=X", "Dólar Americano (USD/BRL)", "FX", "Moeda"),
]

FII_TICKERS: List[Tuple[str, str]] = [
    ("MXRF11.SA", "Maxi Renda FII"),
    ("HGLG11.SA", "CSHG Logística FII"),
    ("KNRI11.SA", "Kinea Renda Imobiliária FII"),
    ("XPML11.SA", "XP Malls FII"),
    ("BTLG11.SA", "BTG Pactual Logística FII"),
    ("VISC11.SA", "Vinci Shopping Centers FII"),
    ("HGRU11.SA", "CSHG Renda Urbana FII"),
    ("KNCR11.SA", "Kinea Rendimentos Imobiliários FII"),
    ("XPLG11.SA", "XP Log FII"),
    ("BCFF11.SA", "BTG Pactual Fundo de Fundos"),
]

CRYPTO_TICKERS: List[Tuple[str, str]] = [
    ("BTC-USD", "Bitcoin (USD)"),
    ("BTC-BRL", "Bitcoin (BRL)"),
    ("ETH-USD", "Ethereum (USD)"),
    ("SOL-USD", "Solana (USD)"),
    ("BNB-USD", "BNB (USD)"),
    ("XRP-USD", "XRP (USD)"),
]

_B3_CODE_RE = re.compile(r"^[A-Z]{4}\d{1,2}$")
_FII_CODE_RE = re.compile(r"^[A-Z]{4}11$")


class FinanceClient:
    """Lightweight Yahoo Finance v8/v1 client using stdlib urllib."""

    def __init__(self, timeout: float = 6.0) -> None:
        self.timeout = timeout
        self._cache: Dict[str, Tuple[float, object]] = {}

    def _get_json(self, url: str) -> dict:
        urls = [url]
        if "query1.finance.yahoo.com" in url:
            urls.append(url.replace("query1.finance.yahoo.com", "query2.finance.yahoo.com"))
        last_err: Optional[Exception] = None
        for attempt in range(3):
            target = urls[attempt % len(urls)]
            req = urllib.request.Request(
                target,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                last_err = exc
                if exc.code in (429, 500, 502, 503, 504):
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise
            except Exception as exc:
                last_err = exc
                time.sleep(0.2)
        if last_err is not None:
            raise last_err
        raise RuntimeError("Falha desconhecida ao consultar API")

    def _get_cached(self, key: str, ttl: float) -> Optional[object]:
        entry = self._cache.get(key)
        if entry is None:
            return None
        ts, val = entry
        if time.time() - ts > ttl:
            self._cache.pop(key, None)
            return None
        return val

    def _set_cached(self, key: str, val: object) -> None:
        if len(self._cache) > 256:
            # Keep memory bounded by dropping oldest quarter of cache
            oldest = sorted(self._cache.items(), key=lambda kv: kv[1][0])[:64]
            for k, _ in oldest:
                self._cache.pop(k, None)
        self._cache[key] = (time.time(), val)

    def clear_cache(self) -> None:
        self._cache.clear()

    def fetch_chart(self, symbol: str, timeframe: str = "1D") -> ChartData:
        """Fetch quote + historical series for a symbol and timeframe."""
        yf_range, yf_interval = TIMEFRAME_MAP.get(timeframe, ("1d", "5m"))
        cache_key = f"chart:{symbol}:{timeframe}"
        ttl = 45.0 if timeframe == "1D" else 180.0
        cached = self._get_cached(cache_key, ttl)
        if isinstance(cached, ChartData):
            return cached

        encoded = urllib.parse.quote(symbol, safe="")
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}"
            f"?range={yf_range}&interval={yf_interval}&includePrePost=false"
        )
        raw = self._get_json(url)
        chart = self._parse_chart_response(raw, symbol, timeframe)
        self._set_cached(cache_key, chart)
        return chart

    @staticmethod
    def _parse_chart_response(raw: dict, symbol: str, timeframe: str) -> ChartData:
        result_list = raw.get("chart", {}).get("result") or []
        if not result_list:
            err = raw.get("chart", {}).get("error") or {}
            raise ValueError(err.get("description") or f"Sem dados para {symbol}")

        item = result_list[0]
        meta = item.get("meta") or {}
        timestamps = item.get("timestamp") or []
        quote_block = (item.get("indicators") or {}).get("quote") or [{}]
        q0 = quote_block[0] if quote_block else {}

        raw_opens = q0.get("open") or []
        raw_closes = q0.get("close") or []
        raw_highs = q0.get("high") or []
        raw_lows = q0.get("low") or []

        clean_ts: List[int] = []
        clean_closes: List[float] = []
        clean_opens: List[float] = []
        clean_highs: List[float] = []
        clean_lows: List[float] = []

        for idx, c in enumerate(raw_closes):
            if c is None:
                continue
            ts = timestamps[idx] if idx < len(timestamps) else 0
            o = raw_opens[idx] if idx < len(raw_opens) and raw_opens[idx] is not None else c
            h = raw_highs[idx] if idx < len(raw_highs) and raw_highs[idx] is not None else c
            l = raw_lows[idx] if idx < len(raw_lows) and raw_lows[idx] is not None else c
            clean_ts.append(int(ts))
            clean_closes.append(float(c))
            clean_opens.append(float(o))
            clean_highs.append(float(h))
            clean_lows.append(float(l))

        price = meta.get("regularMarketPrice")
        if price is None and clean_closes:
            price = clean_closes[-1]
        price = float(price or 0.0)

        prev_close = meta.get("chartPreviousClose")
        if prev_close is None:
            prev_close = meta.get("previousClose")
        prev_close_f = float(prev_close) if prev_close is not None else None

        open_price = meta.get("regularMarketOpen")
        if open_price is None and clean_opens:
            open_price = clean_opens[0]
        open_f = float(open_price) if open_price is not None else None

        close_price = clean_closes[-1] if clean_closes else price
        high_val = meta.get("regularMarketDayHigh")
        if high_val is None and clean_highs:
            high_val = max(clean_highs)
        low_val = meta.get("regularMarketDayLow")
        if low_val is None and clean_lows:
            low_val = min(clean_lows)

        if prev_close_f and prev_close_f != 0:
            change = price - prev_close_f
            change_pct = (change / prev_close_f) * 100.0
        elif open_f and open_f != 0:
            change = price - open_f
            change_pct = (change / open_f) * 100.0
        else:
            change = 0.0
            change_pct = float(meta.get("regularMarketChangePercent") or 0.0)

        name = (
            meta.get("shortName")
            or meta.get("longName")
            or _lookup_known_name(symbol)
            or symbol
        )
        quote = QuoteData(
            symbol=meta.get("symbol") or symbol,
            name=name,
            currency=meta.get("currency") or "",
            price=price,
            open_price=open_f,
            close_price=float(close_price) if close_price is not None else None,
            prev_close=prev_close_f,
            high=float(high_val) if high_val is not None else None,
            low=float(low_val) if low_val is not None else None,
            change=change,
            change_percent=change_pct,
            exchange=meta.get("fullExchangeName") or meta.get("exchangeName") or "",
            market_time=int(meta.get("regularMarketTime") or 0),
        )
        return ChartData(
            quote=quote,
            timeframe=timeframe,
            timestamps=clean_ts,
            closes=clean_closes,
            opens=clean_opens,
            highs=clean_highs,
            lows=clean_lows,
        )

    def fetch_quotes_batch(self, symbols: List[str]) -> List[QuoteData]:
        """Fetch 1D quotes for multiple symbols in parallel."""
        quotes: List[QuoteData] = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(self.fetch_chart, sym, "1D"): sym for sym in symbols}
            for fut in as_completed(futures):
                try:
                    chart = fut.result()
                    quotes.append(chart.quote)
                except Exception:
                    continue
        return quotes

    def fetch_b3_movers(self, limit: int = 6) -> Tuple[List[QuoteData], List[QuoteData]]:
        """Return (top_gainers, top_losers) among liquid B3 stocks."""
        cache_key = f"b3_movers:{limit}"
        cached = self._get_cached(cache_key, 45.0)
        if cached is not None:
            return cached  # type: ignore[return-value]

        symbols = [sym for sym, _ in B3_TICKERS]
        quotes = self.fetch_quotes_batch(symbols)
        name_map = dict(B3_TICKERS)
        for q in quotes:
            if q.symbol in name_map and (not q.name or q.name == q.symbol):
                q.name = name_map[q.symbol]

        gainers = sorted(quotes, key=lambda q: q.change_percent, reverse=True)[:limit]
        losers = sorted(quotes, key=lambda q: q.change_percent)[:limit]
        result = (gainers, losers)
        self._set_cached(cache_key, result)
        return result

    def fetch_us_highlights(self) -> List[QuoteData]:
        """Fetch quotes for major US indices and stocks."""
        cache_key = "us_highlights"
        cached = self._get_cached(cache_key, 60.0)
        if cached is not None:
            return cached  # type: ignore[return-value]

        symbols = [sym for sym, _ in US_TICKERS]
        quotes = self.fetch_quotes_batch(symbols)
        order = {sym: i for i, sym in enumerate(symbols)}
        name_map = dict(US_TICKERS)
        for q in quotes:
            if q.symbol in name_map:
                q.name = name_map[q.symbol]
        quotes.sort(key=lambda q: order.get(q.symbol, 999))
        self._set_cached(cache_key, quotes)
        return quotes

    def search_symbols(self, query: str, remote: bool = True) -> List[SearchResult]:
        """Search local catalog and optionally Yahoo Finance search API."""
        q_clean = query.strip()
        if not q_clean:
            return self.default_search_items()

        q_upper = q_clean.upper()
        results: List[SearchResult] = []
        seen = set()

        def add_result(sym: str, name: str, exch: str, cat: str) -> None:
            if sym in seen:
                return
            seen.add(sym)
            results.append(SearchResult(symbol=sym, name=name, exchange=exch, category=cat))

        # 1. Local catalog matching (Special + B3 + FII + Crypto + US)
        for sym, name, exch, cat in SPECIAL_TICKERS:
            if q_upper in sym.upper() or q_upper in name.upper():
                add_result(sym, name, exch, cat)

        for sym, name in B3_TICKERS:
            base = sym.replace(".SA", "")
            if q_upper in base or q_upper in sym or q_upper in name.upper():
                add_result(sym, name, "B3", "Ação BR")

        for sym, name in FII_TICKERS:
            base = sym.replace(".SA", "")
            if q_upper in base or q_upper in sym or q_upper in name.upper() or q_upper in ("FII", "FIIS"):
                add_result(sym, name, "B3", "FII")

        for sym, name in CRYPTO_TICKERS:
            if q_upper in sym.upper() or q_upper in name.upper() or q_upper in ("CRIPTO", "CRYPTO"):
                add_result(sym, name, "Cripto", "Cripto")

        for sym, name in US_TICKERS:
            if q_upper in sym.upper() or q_upper in name.upper():
                cat = "Índice EUA" if sym.startswith("^") else "Ação EUA"
                add_result(sym, name, "EUA", cat)

        # 2. If query looks like a B3 ticker (e.g. PETR4, MXRF11, MXRF11.SA), suggest <CODE>.SA
        b3_code = q_upper[:-3] if q_upper.endswith(".SA") else q_upper
        if _FII_CODE_RE.match(b3_code):
            sa_sym = f"{b3_code}.SA"
            if sa_sym not in seen:
                add_result(sa_sym, f"{b3_code} (FII B3)", "B3", "FII")
        elif _B3_CODE_RE.match(b3_code):
            sa_sym = f"{b3_code}.SA"
            if sa_sym not in seen:
                add_result(sa_sym, f"{b3_code} (B3)", "B3", "Ação BR")

        # 3. Remote Yahoo Finance search
        if remote and len(q_clean) >= 2:
            cache_key = f"search:{q_upper}"
            remote_items = self._get_cached(cache_key, 300.0)
            if remote_items is None:
                remote_items = self._remote_search(q_clean)
                self._set_cached(cache_key, remote_items)
            for item in remote_items:  # type: ignore[attr-defined]
                add_result(item.symbol, item.name, item.exchange, item.category)

        return results[:15]

    def _remote_search(self, query: str) -> List[SearchResult]:
        items: List[SearchResult] = []
        encoded = urllib.parse.quote(query, safe="")
        urls = [
            f"https://query1.finance.yahoo.com/v1/finance/search?q={encoded}&quotesCount=8&newsCount=0&region=BR",
            f"https://query1.finance.yahoo.com/v1/finance/search?q={encoded}&quotesCount=8&newsCount=0",
        ]
        seen = set()
        for url in urls:
            try:
                data = self._get_json(url)
            except Exception:
                continue
            for q in data.get("quotes") or []:
                sym = q.get("symbol")
                if not sym or sym in seen:
                    continue
                qtype = q.get("quoteType", "")
                if qtype not in ("EQUITY", "INDEX", "CURRENCY", "CRYPTOCURRENCY", "ETF", ""):
                    continue
                seen.add(sym)
                name = q.get("shortname") or q.get("longname") or sym
                exch = q.get("exchange") or ""
                if sym.endswith(".SA"):
                    cat = "FII" if _FII_CODE_RE.match(sym[:-3]) else "Ação BR"
                elif qtype == "CRYPTOCURRENCY":
                    cat = "Cripto"
                elif qtype == "CURRENCY":
                    cat = "Moeda"
                else:
                    cat = "Global"
                items.append(SearchResult(symbol=sym, name=name, exchange=exch, category=cat))
        return items

    @staticmethod
    def default_search_items() -> List[SearchResult]:
        items = [
            SearchResult("^BVSP", "Ibovespa", "B3", "Índice"),
            SearchResult("USDBRL=X", "Dólar Americano (USD/BRL)", "FX", "Moeda"),
        ]
        for sym, name in B3_TICKERS[:5]:
            items.append(SearchResult(sym, name, "B3", "Ação BR"))
        for sym, name in FII_TICKERS[:4]:
            items.append(SearchResult(sym, name, "B3", "FII"))
        for sym, name in CRYPTO_TICKERS[:2]:
            items.append(SearchResult(sym, name, "Cripto", "Cripto"))
        for sym, name in US_TICKERS[:4]:
            cat = "Índice EUA" if sym.startswith("^") else "Ação EUA"
            items.append(SearchResult(sym, name, "EUA", cat))
        return items


def _lookup_known_name(symbol: str) -> Optional[str]:
    for sym, name, _, _ in SPECIAL_TICKERS:
        if sym == symbol:
            return name
    for sym, name in B3_TICKERS:
        if sym == symbol:
            return name
    for sym, name in FII_TICKERS:
        if sym == symbol:
            return name
    for sym, name in CRYPTO_TICKERS:
        if sym == symbol:
            return name
    for sym, name in US_TICKERS:
        if sym == symbol:
            return name
    return None
