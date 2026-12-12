"""Curses TUI application for devinvest."""

import curses
import os
import time
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo

from .api import FinanceClient
from .chart import format_price, render_braille_chart
from .models import TIMEFRAMES, ChartData, QuoteData, SearchResult

TIMEFRAME_LABELS = [tf[0] for tf in TIMEFRAMES]


def is_market_open(symbol: str = "^BVSP", now: Optional[datetime] = None) -> bool:
    """Return True if the relevant market is open (BRT / America/Sao_Paulo)."""
    try:
        tz = ZoneInfo("America/Sao_Paulo")
    except Exception:
        tz = timezone(timedelta(hours=-3))
    dt = now.astimezone(tz) if now else datetime.now(tz)
    if dt.weekday() >= 5:  # Saturday / Sunday
        return False
    hm = dt.hour * 60 + dt.minute
    if symbol == "USDBRL=X":
        return True
    if symbol == "^BVSP" or symbol.endswith(".SA"):
        return 10 * 60 <= hm <= 18 * 60
    # US stocks / indices (covers 09:30-16:00 ET including DST)
    return 10 * 60 + 30 <= hm <= 18 * 60 + 5


def _safe_addstr(
    win: "curses.window", y: int, x: int, text: str, attr: int = 0
) -> None:
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x >= w:
        return
    if x < 0:
        text = text[-x:]
        x = 0
    max_len = w - x
    if max_len <= 0:
        return
    try:
        win.addnstr(y, x, text, max_len, attr)
    except curses.error:
        pass


def _draw_box(
    win: "curses.window", y: int, x: int, h: int, w: int, title: str = "", attr: int = 0
) -> None:
    if h < 2 or w < 4:
        return
    _safe_addstr(win, y, x, "┌" + "─" * (w - 2) + "┐", attr)
    for row in range(y + 1, y + h - 1):
        _safe_addstr(win, row, x, "│", attr)
        _safe_addstr(win, row, x + w - 1, "│", attr)
    _safe_addstr(win, y + h - 1, x, "└" + "─" * (w - 2) + "┘", attr)
    if title:
        t = f" {title} "
        _safe_addstr(win, y, x + 2, t[: max(0, w - 4)], attr | curses.A_BOLD)


class DevInvestApp:
    """Main terminal UI controller."""

    def __init__(
        self, stdscr: "curses.window", client: Optional[FinanceClient] = None
    ) -> None:
        self.stdscr = stdscr
        self.client = client or FinanceClient()

        self.active_symbol: str = "^BVSP"
        self.active_timeframe: str = "1D"
        self.chart_data: Optional[ChartData] = None
        self.gainers: List[QuoteData] = []
        self.losers: List[QuoteData] = []
        self.us_quotes: List[QuoteData] = []

        self.status_msg: str = "Carregando Ibovespa e ações B3..."
        self.error_msg: str = ""
        self.auto_refresh_seconds: int = 300
        self._last_auto_refresh: float = time.time()
        self._last_update_str: str = ""

        # Selection in bottom Altas/Quedas panels
        self.mover_pane: int = 0  # 0 = gainers, 1 = losers
        self.mover_idx: int = 0

        # Modal state
        self.modal_open: bool = False
        self.modal_mode: str = "search"  # "search" | "us"
        self.search_query: str = ""
        self.search_results: List[SearchResult] = self.client.default_search_items()
        self.modal_idx: int = 0
        self._remote_searched_query: str = ""

    def run(self) -> None:
        self._init_curses()
        self._load_initial_data()

        while True:
            if (
                not self.modal_open
                and (time.time() - self._last_auto_refresh) >= self.auto_refresh_seconds
            ):
                self._auto_refresh_if_open()

            self._render()
            ch = self.stdscr.getch()
            if ch == -1:
                continue

            if self.modal_open:
                should_quit = self._handle_modal_key(ch)
            else:
                should_quit = self._handle_main_key(ch)

            if should_quit:
                break

    def _auto_refresh_if_open(self) -> None:
        self._last_auto_refresh = time.time()
        if not is_market_open(self.active_symbol):
            return
        self.client.clear_cache()
        self._fetch_active_chart()
        self._fetch_movers()
        self._last_update_str = datetime.now().strftime("%H:%M:%S")
        self.status_msg = f"Cotação atualizada automaticamente ({self._last_update_str}) — próxima em 5 min."

    def _init_curses(self) -> None:
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        try:
            curses.set_escdelay(25)
        except Exception:
            pass
        self.stdscr.keypad(True)
        self.stdscr.timeout(1000)
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_RED, -1)
        curses.init_pair(4, curses.COLOR_YELLOW, -1)
        curses.init_pair(5, curses.COLOR_BLACK, curses.COLOR_CYAN)
        curses.init_pair(6, curses.COLOR_WHITE, curses.COLOR_BLUE)

    def _load_initial_data(self) -> None:
        self.status_msg = "Carregando Ibovespa (^BVSP) e Maiores Altas/Quedas..."
        self._render()
        self._fetch_active_chart()
        self._fetch_movers()
        self._last_auto_refresh = time.time()
        self._last_update_str = datetime.now().strftime("%H:%M:%S")
        self.status_msg = (
            "Pronto. Pressione ESC para pesquisar ações, Dólar ou Bolsa EUA."
        )

    def _fetch_active_chart(self) -> None:
        self.error_msg = ""
        try:
            self.chart_data = self.client.fetch_chart(
                self.active_symbol, self.active_timeframe
            )
        except Exception as exc:
            self.error_msg = f"Erro ao carregar {self.active_symbol}: {exc}"

    def _fetch_movers(self) -> None:
        try:
            self.gainers, self.losers = self.client.fetch_b3_movers(limit=6)
        except Exception as exc:
            if not self.error_msg:
                self.error_msg = f"Erro ao carregar altas/quedas: {exc}"

    def _fetch_us_highlights(self) -> None:
        self.status_msg = "Carregando Bolsa Americana (EUA)..."
        self._render()
        try:
            self.us_quotes = self.client.fetch_us_highlights()
            self.status_msg = "Bolsa Americana carregada."
        except Exception as exc:
            self.error_msg = f"Erro ao carregar EUA: {exc}"

    def _switch_asset(self, symbol: str) -> None:
        self.active_symbol = symbol
        self.status_msg = f"Carregando {symbol} ({self.active_timeframe})..."
        self._render()
        self._fetch_active_chart()
        self.status_msg = f"Exibindo {symbol} ({self.active_timeframe})"

    def _switch_timeframe(self, tf: str) -> None:
        if tf == self.active_timeframe:
            return
        self.active_timeframe = tf
        self.status_msg = f"Carregando {self.active_symbol} ({tf})..."
        self._render()
        self._fetch_active_chart()
        self.status_msg = f"Exibindo {self.active_symbol} ({tf})"

    def _open_modal(self, mode: str = "search") -> None:
        self.modal_open = True
        self.modal_mode = mode
        self.modal_idx = 0
        if mode == "search":
            self.search_query = ""
            self._remote_searched_query = ""
            self.search_results = self.client.search_symbols(
                self.search_query, remote=False
            )
        elif mode == "us" and not self.us_quotes:
            self._fetch_us_highlights()

    def _handle_main_key(self, ch: int) -> bool:
        if ch == curses.KEY_RESIZE:
            try:
                curses.update_lines_cols()
            except Exception:
                pass
            self.stdscr.clear()
            return False

        # Plain ESC opens search modal
        if ch == 27:
            self.stdscr.nodelay(True)
            next_ch = self.stdscr.getch()
            self.stdscr.nodelay(False)
            self.stdscr.timeout(1000)
            if next_ch == -1:
                self._open_modal("search")
            return False

        if ch in (ord("q"), ord("Q")):
            return True

        if ch == ord("/"):
            self._open_modal("search")
            return False

        if ch in (ord("r"), ord("R")):
            self.client.clear_cache()
            self._load_initial_data()
            return False

        if ch in (ord("h"), ord("H"), curses.KEY_HOME):
            self._switch_asset("^BVSP")
            return False

        if ch in (ord("d"), ord("D")):
            self._switch_asset("USDBRL=X")
            return False

        # Timeframes 1..6 -> 1D, 5D, 1M, 6M, 1A, 5A
        if ord("1") <= ch <= ord("6"):
            idx = ch - ord("1")
            self._switch_timeframe(TIMEFRAME_LABELS[idx])
            return False

        if ch == curses.KEY_LEFT:
            cur = TIMEFRAME_LABELS.index(self.active_timeframe)
            self._switch_timeframe(TIMEFRAME_LABELS[(cur - 1) % len(TIMEFRAME_LABELS)])
            return False

        if ch == curses.KEY_RIGHT:
            cur = TIMEFRAME_LABELS.index(self.active_timeframe)
            self._switch_timeframe(TIMEFRAME_LABELS[(cur + 1) % len(TIMEFRAME_LABELS)])
            return False

        # Navigate Altas / Quedas
        if ch == 9:  # Tab
            self.mover_pane = 1 - self.mover_pane
            self.mover_idx = 0
            return False

        active_list = self.gainers if self.mover_pane == 0 else self.losers
        if ch == curses.KEY_UP and active_list:
            self.mover_idx = (self.mover_idx - 1) % len(active_list)
            return False
        if ch == curses.KEY_DOWN and active_list:
            self.mover_idx = (self.mover_idx + 1) % len(active_list)
            return False
        if ch in (10, 13, curses.KEY_ENTER) and active_list:
            idx = min(self.mover_idx, len(active_list) - 1)
            self._switch_asset(active_list[idx].symbol)
            return False

        return False

    def _handle_modal_key(self, ch: int) -> bool:
        if ch == curses.KEY_RESIZE:
            try:
                curses.update_lines_cols()
            except Exception:
                pass
            self.stdscr.clear()
            return False

        if ch == 27:  # ESC
            self.stdscr.nodelay(True)
            next_ch = self.stdscr.getch()
            self.stdscr.nodelay(False)
            self.stdscr.timeout(1000)
            if next_ch == -1:
                self.modal_open = False
                return False
            # ALT+<key> inside modal toggles or stays open cleanly
            return False

        if ch == curses.KEY_F1:
            self.modal_mode = "search"
            self.modal_idx = 0
            return False
        if ch == curses.KEY_F2:
            self.modal_open = False
            self._switch_asset("USDBRL=X")
            return False
        if ch == curses.KEY_F3:
            self.modal_mode = "us"
            self.modal_idx = 0
            if not self.us_quotes:
                self._fetch_us_highlights()
            return False
        if ch == curses.KEY_F4:
            self.modal_open = False
            self._switch_asset("^BVSP")
            return False
        if ch == 9:  # Tab switches between Search and US Market
            if self.modal_mode == "search":
                self.modal_mode = "us"
                self.modal_idx = 0
                if not self.us_quotes:
                    self._fetch_us_highlights()
            else:
                self.modal_mode = "search"
                self.modal_idx = 0
            return False

        if self.modal_mode == "us":
            if ch == curses.KEY_UP and self.us_quotes:
                self.modal_idx = (self.modal_idx - 1) % len(self.us_quotes)
            elif ch == curses.KEY_DOWN and self.us_quotes:
                self.modal_idx = (self.modal_idx + 1) % len(self.us_quotes)
            elif ch in (10, 13, curses.KEY_ENTER) and self.us_quotes:
                sym = self.us_quotes[self.modal_idx].symbol
                self.modal_open = False
                self._switch_asset(sym)
            return False

        # Search mode
        if ch == curses.KEY_UP and self.search_results:
            self.modal_idx = (self.modal_idx - 1) % len(self.search_results)
            return False
        if ch == curses.KEY_DOWN and self.search_results:
            self.modal_idx = (self.modal_idx + 1) % len(self.search_results)
            return False

        if ch in (10, 13, curses.KEY_ENTER):
            q = self.search_query.strip()
            if self.search_results:
                idx = min(self.modal_idx, len(self.search_results) - 1)
                sym = self.search_results[idx].symbol
                self.modal_open = False
                self._switch_asset(sym)
                return False

            if q and self._remote_searched_query != q.upper():
                self.status_msg = f"Buscando '{q}' no Yahoo Finance..."
                self._render()
                self.search_results = self.client.search_symbols(q, remote=True)
                self._remote_searched_query = q.upper()
                self.modal_idx = 0
                if len(self.search_results) == 1:
                    sym = self.search_results[0].symbol
                    self.modal_open = False
                    self._switch_asset(sym)
                return False

            if q:
                self.modal_open = False
                self._switch_asset(q.upper())
            return False

        if ch in (curses.KEY_BACKSPACE, 127, 8):
            if self.search_query:
                self.search_query = self.search_query[:-1]
                self.search_results = self.client.search_symbols(
                    self.search_query, remote=False
                )
                self.modal_idx = 0
                self._remote_searched_query = ""
            return False

        if 32 <= ch <= 126:
            self.search_query += chr(ch)
            self.search_results = self.client.search_symbols(
                self.search_query, remote=False
            )
            self.modal_idx = 0
            self._remote_searched_query = ""
            return False

        return False

    def _render(self) -> None:
        self.stdscr.erase()
        h, w = self.stdscr.getmaxyx()
        if h < 18 or w < 56:
            _safe_addstr(
                self.stdscr,
                0,
                0,
                f"devinvest: aumente o terminal (atual {w}x{h}, mínimo 56x18).",
                curses.color_pair(4) | curses.A_BOLD,
            )
            self.stdscr.refresh()
            return

        # 1. Header
        header = (
            f" devinvest │ Ativo: {self.active_symbol} │ "
            f"Período: {self.active_timeframe} "
        )
        _safe_addstr(
            self.stdscr, 0, 0, header.ljust(w - 1), curses.color_pair(5) | curses.A_BOLD
        )

        # 2. Summary Box (adaptive height for narrow terminals)
        summary_h = 5 if w >= 88 else 6
        self._render_summary(1, 0, summary_h, w)

        # 3. Exact vertical split for Chart + Bottom Movers
        footer_h = 2
        avail = max(8, h - 1 - summary_h - footer_h)
        movers_h = min(8, max(4, avail // 3))
        chart_y = 1 + summary_h
        chart_h = max(4, avail - movers_h)
        self._render_chart_panel(chart_y, 0, chart_h, w)

        # 4. Movers (Maiores Altas & Maiores Quedas)
        movers_y = chart_y + chart_h
        half_w = w // 2
        self._render_movers_panel(
            movers_y,
            0,
            movers_h,
            half_w,
            "▲ Maiores Altas (B3)",
            self.gainers,
            is_gainer=True,
            focused=(self.mover_pane == 0),
        )
        self._render_movers_panel(
            movers_y,
            half_w,
            movers_h,
            w - half_w,
            "▼ Maiores Quedas (B3)",
            self.losers,
            is_gainer=False,
            focused=(self.mover_pane == 1),
        )

        # 5. Status & Footer
        status_y = h - 2
        if self.error_msg:
            _safe_addstr(
                self.stdscr,
                status_y,
                1,
                self.error_msg,
                curses.color_pair(3) | curses.A_BOLD,
            )
        else:
            _safe_addstr(
                self.stdscr, status_y, 1, self.status_msg, curses.color_pair(4)
            )

        footer = " [ESC] Buscar/Dólar/EUA │ [1-6 / ←→] 1D..5A │ [H] Ibovespa │ [D] Dólar │ [R] Atualizar │ [Q] Sair"
        _safe_addstr(self.stdscr, h - 1, 0, footer.ljust(w - 1), curses.color_pair(5))

        if self.modal_open:
            self._render_modal(h, w)

        self.stdscr.refresh()

    def _render_summary(self, y: int, x: int, h: int, w: int) -> None:
        q = self.chart_data.quote if self.chart_data else None
        title = f"{q.name} ({q.symbol})" if q else self.active_symbol
        _draw_box(self.stdscr, y, x, h, w, title=title, attr=curses.color_pair(1))

        if not q:
            _safe_addstr(
                self.stdscr, y + 2, x + 2, "Carregando cotação...", curses.color_pair(4)
            )
            return

        color = curses.color_pair(2) if q.change >= 0 else curses.color_pair(3)
        sign = "+" if q.change >= 0 else ""
        price_str = format_price(q.price, q.currency, q.symbol)
        if q.symbol == "^BVSP":
            chg_str = (
                f"{sign}{q.change:,.0f} pts ({sign}{q.change_percent:.2f}%)".replace(
                    ",", "."
                )
            )
        else:
            chg_str = f"{sign}{q.change:.2f} ({sign}{q.change_percent:.2f}%)"

        _safe_addstr(self.stdscr, y + 1, x + 2, f"Atual: {price_str}  ", curses.A_BOLD)
        _safe_addstr(
            self.stdscr,
            y + 1,
            x + 2 + len(f"Atual: {price_str}  "),
            chg_str,
            color | curses.A_BOLD,
        )

        open_s = (
            format_price(q.open_price, q.currency, q.symbol)
            if q.open_price is not None
            else "--"
        )
        close_s = (
            format_price(q.close_price, q.currency, q.symbol)
            if q.close_price is not None
            else "--"
        )
        prev_s = (
            format_price(q.prev_close, q.currency, q.symbol)
            if q.prev_close is not None
            else "--"
        )
        low_s = format_price(q.low, q.currency, q.symbol) if q.low is not None else "--"
        high_s = (
            format_price(q.high, q.currency, q.symbol) if q.high is not None else "--"
        )

        inner_w = max(0, w - 4)
        line2 = f"Abertura: {open_s}   Fechamento: {close_s}   Fech. Ant.: {prev_s}"
        line3 = f"Mínima: {low_s}   Máxima: {high_s}   Bolsa: {q.exchange or '-'}"
        _safe_addstr(self.stdscr, y + 2, x + 2, line2[:inner_w])
        _safe_addstr(self.stdscr, y + 3, x + 2, line3[:inner_w], curses.A_DIM)

        # Timeframe pills: top-right on wide terminals, dedicated row on narrow terminals
        pills = [f" {idx}:{lbl} " for idx, lbl in enumerate(TIMEFRAME_LABELS, start=1)]
        total_pills_w = sum(len(p) for p in pills) + (len(pills) - 1)
        if w >= 88:
            pill_y = y + 1
            cur_x = w - total_pills_w - 2
        else:
            pill_y = y + 4
            cur_x = x + 2
            if total_pills_w > inner_w:
                pills = [f"{idx}:{lbl}" for idx, lbl in enumerate(TIMEFRAME_LABELS, start=1)]

        for lbl, pill in zip(TIMEFRAME_LABELS, pills):
            if cur_x + len(pill) > x + w - 1:
                break
            if lbl == self.active_timeframe:
                _safe_addstr(
                    self.stdscr,
                    pill_y,
                    cur_x,
                    pill,
                    curses.color_pair(5) | curses.A_BOLD,
                )
            else:
                _safe_addstr(self.stdscr, pill_y, cur_x, pill, curses.color_pair(1))
            cur_x += len(pill) + 1

    def _render_chart_panel(self, y: int, x: int, h: int, w: int) -> None:
        title = f"Gráfico {self.active_symbol} [{self.active_timeframe}]"
        _draw_box(self.stdscr, y, x, h, w, title=title, attr=curses.color_pair(1))

        inner_w = w - 4
        inner_h = h - 3
        if not self.chart_data or inner_h < 3:
            _safe_addstr(
                self.stdscr,
                y + 2,
                x + 2,
                "Sem dados para o gráfico.",
                curses.color_pair(4),
            )
            return

        values = self.chart_data.closes
        lines, x_axis = render_braille_chart(
            values=values,
            timestamps=self.chart_data.timestamps,
            timeframe=self.active_timeframe,
            width=inner_w,
            height=inner_h,
            symbol=self.active_symbol,
        )
        is_up = True
        if len(values) >= 2:
            is_up = values[-1] >= values[0]
        elif self.chart_data.quote.change < 0:
            is_up = False
        chart_color = curses.color_pair(2) if is_up else curses.color_pair(3)

        for idx, row_str in enumerate(lines):
            # Split Y-axis label and Braille plot so Y-axis stays neutral
            sep_pos = row_str.find("│")
            if sep_pos != -1:
                _safe_addstr(
                    self.stdscr,
                    y + 1 + idx,
                    x + 2,
                    row_str[: sep_pos + 1],
                    curses.A_DIM,
                )
                _safe_addstr(
                    self.stdscr,
                    y + 1 + idx,
                    x + 2 + sep_pos + 1,
                    row_str[sep_pos + 1 :],
                    chart_color,
                )
            else:
                _safe_addstr(self.stdscr, y + 1 + idx, x + 2, row_str, chart_color)

        if x_axis:
            _safe_addstr(self.stdscr, y + 1 + len(lines), x + 2, x_axis, curses.A_DIM)

    def _render_movers_panel(
        self,
        y: int,
        x: int,
        h: int,
        w: int,
        title: str,
        quotes: List[QuoteData],
        is_gainer: bool,
        focused: bool,
    ) -> None:
        border_attr = curses.color_pair(2 if is_gainer else 3)
        if focused:
            border_attr |= curses.A_BOLD
        _draw_box(self.stdscr, y, x, h, w, title=title, attr=border_attr)

        if not quotes:
            _safe_addstr(self.stdscr, y + 1, x + 2, "Carregando...", curses.A_DIM)
            return

        max_rows = max(0, h - 2)
        inner_w = max(0, w - 4)
        for idx, q in enumerate(quotes[:max_rows]):
            sym = q.symbol.replace(".SA", "")
            price_s = format_price(q.price, q.currency, q.symbol)
            sign = "+" if q.change_percent >= 0 else ""
            pct_s = f"{sign}{q.change_percent:.2f}%"
            if inner_w >= 34:
                line = f"{sym:<7} {price_s:>10} {pct_s:>8} {q.name}"
            else:
                line = f"{sym:<6} {price_s:>9} {pct_s:>7}"

            is_sel = focused and idx == min(self.mover_idx, len(quotes) - 1)
            if is_sel:
                attr = curses.color_pair(5) | curses.A_BOLD
            else:
                attr = curses.color_pair(2 if q.change_percent >= 0 else 3)
            clipped = line[:inner_w].ljust(inner_w)
            _safe_addstr(self.stdscr, y + 1 + idx, x + 2, clipped, attr)

    def _render_modal(self, h: int, w: int) -> None:
        mw = min(84, w - 4)
        mh = min(22, h - 3)
        my = max(1, (h - mh) // 2)
        mx = max(2, (w - mw) // 2)

        # Clear modal area
        blank = " " * mw
        for r in range(my, my + mh):
            _safe_addstr(self.stdscr, r, mx, blank, curses.A_NORMAL)

        _draw_box(
            self.stdscr,
            my,
            mx,
            mh,
            mw,
            title="Janela de Pesquisa & Mercados (ESC)",
            attr=curses.color_pair(6) | curses.A_BOLD,
        )

        # Tabs (compact labels on narrow terminals)
        m_inner_w = max(0, mw - 4)
        if mw >= 76:
            tabs = [
                ("[F1] Buscar Ação", self.modal_mode == "search"),
                ("[F2] Dólar (USD/BRL)", False),
                ("[F3] Bolsa EUA", self.modal_mode == "us"),
                ("[F4] Ibovespa", False),
            ]
        else:
            tabs = [
                ("F1:Buscar", self.modal_mode == "search"),
                ("F2:Dólar", False),
                ("F3:EUA", self.modal_mode == "us"),
                ("F4:IBOV", False),
            ]
        tx = mx + 2
        for label, active in tabs:
            pill = f" {label} "
            if tx + len(pill) > mx + mw - 1:
                break
            attr = (
                (curses.color_pair(5) | curses.A_BOLD)
                if active
                else curses.color_pair(1)
            )
            _safe_addstr(self.stdscr, my + 1, tx, pill, attr)
            tx += len(pill) + 1

        if self.modal_mode == "search":
            prompt = f"Pesquisar (ex: PETR4, MXRF11, BTC-USD, AAPL): {self.search_query}_"
            _safe_addstr(
                self.stdscr,
                my + 3,
                mx + 2,
                prompt[:m_inner_w],
                curses.color_pair(4) | curses.A_BOLD,
            )
            _safe_addstr(self.stdscr, my + 4, mx + 2, "─" * m_inner_w, curses.A_DIM)

            list_h = max(0, mh - 7)
            for idx, item in enumerate(self.search_results[:list_h]):
                sym_disp = item.symbol
                row_txt = f"{sym_disp:<12} │ {item.category:<10} │ {item.name}"
                is_sel = idx == min(self.modal_idx, len(self.search_results) - 1)
                attr = (
                    (curses.color_pair(5) | curses.A_BOLD)
                    if is_sel
                    else curses.A_NORMAL
                )
                _safe_addstr(
                    self.stdscr,
                    my + 5 + idx,
                    mx + 2,
                    row_txt[:m_inner_w].ljust(m_inner_w),
                    attr,
                )

            if not self.search_results:
                _safe_addstr(
                    self.stdscr,
                    my + 5,
                    mx + 2,
                    "Nenhum resultado local. Pressione ENTER para buscar."[:m_inner_w],
                    curses.color_pair(4),
                )
        else:
            _safe_addstr(
                self.stdscr,
                my + 3,
                mx + 2,
                "Bolsa Americana (EUA) — Índices & Principais Ações"[:m_inner_w],
                curses.color_pair(4) | curses.A_BOLD,
            )
            _safe_addstr(self.stdscr, my + 4, mx + 2, "─" * m_inner_w, curses.A_DIM)
            list_h = max(0, mh - 7)
            for idx, q in enumerate(self.us_quotes[:list_h]):
                sign = "+" if q.change_percent >= 0 else ""
                p_str = format_price(q.price, q.currency, q.symbol)
                row_txt = f"{q.symbol:<8} {p_str:>12}  {sign}{q.change_percent:>6.2f}%  {q.name}"
                is_sel = idx == min(self.modal_idx, len(self.us_quotes) - 1)
                if is_sel:
                    attr = curses.color_pair(5) | curses.A_BOLD
                else:
                    attr = curses.color_pair(2 if q.change_percent >= 0 else 3)
                _safe_addstr(
                    self.stdscr,
                    my + 5 + idx,
                    mx + 2,
                    row_txt[:m_inner_w].ljust(m_inner_w),
                    attr,
                )

        _safe_addstr(
            self.stdscr,
            my + mh - 2,
            mx + 2,
            "[↑↓] Selecionar  [ENTER] Abrir  [TAB] Busca/EUA  [ESC] Fechar"[:m_inner_w],
            curses.A_DIM,
        )


def run_app() -> None:
    curses.wrapper(lambda stdscr: DevInvestApp(stdscr).run())
