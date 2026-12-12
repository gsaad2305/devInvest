"""Unit tests for devinvest."""

import curses
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import MagicMock, patch

from devinvest.api import FinanceClient
from devinvest.chart import format_price, render_braille_chart
from devinvest.models import QuoteData, TIMEFRAME_MAP
from devinvest.ui import DevInvestApp, is_market_open


SAMPLE_CHART_JSON = {
    "chart": {
        "result": [
            {
                "meta": {
                    "symbol": "^BVSP",
                    "currency": "BRL",
                    "exchangeName": "SAO",
                    "fullExchangeName": "São Paulo",
                    "regularMarketPrice": 165174.38,
                    "chartPreviousClose": 165567.0,
                    "regularMarketOpen": 165500.0,
                    "regularMarketDayHigh": 166000.0,
                    "regularMarketDayLow": 164800.0,
                    "regularMarketTime": 1700000000,
                },
                "timestamp": [1700000000, 1700000300, 1700000600, 1700000900],
                "indicators": {
                    "quote": [
                        {
                            "open": [165500.0, 165300.0, 165100.0, 165200.0],
                            "close": [165300.0, 165100.0, 165200.0, 165174.38],
                            "high": [165600.0, 165400.0, 165300.0, 165350.0],
                            "low": [165200.0, 165000.0, 165050.0, 165100.0],
                        }
                    ]
                },
            }
        ],
        "error": None,
    }
}


class TestDevInvest(unittest.TestCase):
    def test_timeframes_complete(self) -> None:
        for tf in ("1D", "5D", "1M", "6M", "1A", "5A"):
            self.assertIn(tf, TIMEFRAME_MAP)

    def test_parse_chart_response(self) -> None:
        client = FinanceClient()
        with patch.object(client, "_get_json", return_value=SAMPLE_CHART_JSON):
            chart = client.fetch_chart("^BVSP", "1D")

        self.assertEqual(chart.quote.symbol, "^BVSP")
        self.assertEqual(chart.quote.open_price, 165500.0)
        self.assertEqual(chart.quote.close_price, 165174.38)
        self.assertEqual(chart.quote.prev_close, 165567.0)
        self.assertAlmostEqual(chart.quote.price, 165174.38)
        self.assertEqual(len(chart.closes), 4)
        self.assertLess(chart.quote.change, 0)

    def test_search_petr_and_petr4(self) -> None:
        client = FinanceClient()
        res_petr = client.search_symbols("PETR", remote=False)
        syms_petr = [r.symbol for r in res_petr]
        self.assertIn("PETR4.SA", syms_petr)
        self.assertIn("PETR3.SA", syms_petr)

        res_petr4 = client.search_symbols("PETR4", remote=False)
        self.assertEqual(res_petr4[0].symbol, "PETR4.SA")

        res_dolar = client.search_symbols("Dólar", remote=False)
        self.assertEqual(res_dolar[0].symbol, "USDBRL=X")

        res_us = client.search_symbols("AAPL", remote=False)
        self.assertEqual(res_us[0].symbol, "AAPL")

    def test_braille_chart_rendering(self) -> None:
        lines, x_axis = render_braille_chart(
            values=[100.0, 102.5, 101.0, 105.0, 104.0],
            timestamps=[1700000000, 1700000300, 1700000600, 1700000900, 1700001200],
            timeframe="1D",
            width=50,
            height=8,
            symbol="PETR4.SA",
        )
        self.assertEqual(len(lines), 8)
        self.assertTrue(x_axis.strip().startswith("└"))

        # Flat line & empty edge cases
        flat_lines, _ = render_braille_chart([50.0, 50.0], [1700000000, 1700000300], "1M", 40, 6)
        self.assertEqual(len(flat_lines), 6)
        empty_lines, _ = render_braille_chart([], [], "1D", 40, 6)
        self.assertEqual(len(empty_lines), 6)

    def test_format_price(self) -> None:
        self.assertEqual(format_price(165174.0, "BRL", "^BVSP"), "165.174 pts")
        self.assertIn("R$", format_price(5.4321, "BRL", "USDBRL=X"))
        self.assertIn("$", format_price(225.5, "USD", "AAPL"))

    def test_modal_enter_opens_searched_stock_and_resize_clears(self) -> None:
        mock_stdscr = MagicMock()
        mock_stdscr.getmaxyx.return_value = (30, 100)
        client = FinanceClient()
        app = DevInvestApp(mock_stdscr, client=client)

        with patch.object(client, "_get_json", return_value=SAMPLE_CHART_JSON), patch(
            "curses.color_pair", return_value=0
        ):
            app._open_modal("search")
            for ch in "PETR4":
                app._handle_modal_key(ord(ch))
            self.assertTrue(app.modal_open)
            self.assertEqual(app.search_results[0].symbol, "PETR4.SA")

            app._handle_modal_key(10)  # Enter
            self.assertFalse(app.modal_open)
            self.assertEqual(app.active_symbol, "PETR4.SA")

        app._handle_main_key(curses.KEY_RESIZE)
        mock_stdscr.clear.assert_called()

    def test_esc_opens_and_closes_modal(self) -> None:
        mock_stdscr = MagicMock()
        mock_stdscr.getmaxyx.return_value = (30, 100)
        mock_stdscr.getch.return_value = -1
        app = DevInvestApp(mock_stdscr, client=FinanceClient())

        # F2 no longer opens the modal from main screen
        app._handle_main_key(curses.KEY_F2)
        self.assertFalse(app.modal_open)

        # ESC opens the modal from main screen
        app._handle_main_key(27)
        self.assertTrue(app.modal_open)

        # ESC closes the modal when open
        app._handle_modal_key(27)
        self.assertFalse(app.modal_open)

    def test_market_open_and_header_and_periods_fit(self) -> None:
        brt = timezone(timedelta(hours=-3))
        # Wednesday 14:00 BRT -> B3 & US & FX open
        wed_open = datetime(2026, 12, 9, 14, 0, tzinfo=brt)
        self.assertTrue(is_market_open("^BVSP", wed_open))
        self.assertTrue(is_market_open("PETR4.SA", wed_open))
        self.assertTrue(is_market_open("AAPL", wed_open))
        self.assertTrue(is_market_open("USDBRL=X", wed_open))

        # Wednesday 21:00 BRT -> B3 & US closed, FX open
        wed_night = datetime(2026, 12, 9, 21, 0, tzinfo=brt)
        self.assertFalse(is_market_open("^BVSP", wed_night))
        self.assertFalse(is_market_open("AAPL", wed_night))
        self.assertTrue(is_market_open("USDBRL=X", wed_night))

        # Saturday -> all closed
        sat = datetime(2026, 12, 12, 14, 0, tzinfo=brt)
        self.assertFalse(is_market_open("^BVSP", sat))
        self.assertFalse(is_market_open("USDBRL=X", sat))

        # Render header without RAM and full 6:5A pill in wide & normal terminal
        mock_stdscr = MagicMock()
        mock_stdscr.getmaxyx.return_value = (40, 140)
        client = FinanceClient()
        app = DevInvestApp(mock_stdscr, client=client)
        with patch.object(client, "_get_json", return_value=SAMPLE_CHART_JSON), patch(
            "curses.color_pair", return_value=0
        ):
            app._fetch_active_chart()
            app._render()

        rendered_texts = [
            call.args[2]
            for call in mock_stdscr.addnstr.call_args_list
            if len(call.args) >= 3 and isinstance(call.args[2], str)
        ]
        self.assertFalse(any("RAM:" in t for t in rendered_texts))
        self.assertFalse(any("Atualizado:" in t for t in rendered_texts))
        self.assertFalse(any("Bolsa Fechada" in t or "Bolsa Aberta" in t for t in rendered_texts))
        self.assertTrue(any("6:5A" in t for t in rendered_texts))

    def test_responsiveness_across_terminal_sizes(self) -> None:
        sample_quotes = [
            QuoteData(
                symbol=f"LONG{i}.SA",
                name="EMPRESA COM NOME MUITO LONGO PARA TESTAR CORTE NA BORDA",
                currency="BRL",
                price=27.61 + i,
                open_price=27.0,
                close_price=27.61 + i,
                prev_close=27.0,
                high=28.0,
                low=26.5,
                change=0.61,
                change_percent=2.25 - i * 0.5,
                exchange="São Paulo",
            )
            for i in range(6)
        ]

        for h, w in ((18, 56), (22, 72), (24, 80), (45, 160)):
            grid = [[" "] * w for _ in range(h)]

            def fake_addnstr(y: int, x: int, text: str, n: int, attr: int = 0) -> None:
                for idx, ch in enumerate(text[:n]):
                    if 0 <= y < h and 0 <= x + idx < w:
                        grid[y][x + idx] = ch

            mock_stdscr = MagicMock()
            mock_stdscr.getmaxyx.return_value = (h, w)
            mock_stdscr.addnstr.side_effect = fake_addnstr

            client = FinanceClient()
            app = DevInvestApp(mock_stdscr, client=client)
            app.gainers = sample_quotes
            app.losers = sample_quotes
            app.us_quotes = sample_quotes

            with patch.object(client, "_get_json", return_value=SAMPLE_CHART_JSON), patch(
                "curses.color_pair", return_value=0
            ):
                app._fetch_active_chart()
                app._render()

                rows = ["".join(r) for r in grid]
                full_text = "\n".join(rows)

                # All 6 periods must appear on every supported size
                for lbl in ("1:1D", "2:5D", "3:1M", "4:6M", "5:1A", "6:5A"):
                    self.assertIn(lbl, full_text, f"Missing {lbl} at {w}x{h}")

                # Left movers panel right border '│' must remain intact (not overwritten by text)
                half_w = w // 2
                movers_border_rows = [
                    r[half_w - 1] for r in rows[h - 5 : h - 3]
                ]
                self.assertTrue(
                    all(ch == "│" for ch in movers_border_rows),
                    f"Movers border overwritten at {w}x{h}: {movers_border_rows}",
                )

                # Modal search & US modes must also keep borders intact
                for mode in ("search", "us"):
                    app._open_modal(mode)
                    app._render()
                    mw = min(84, w - 4)
                    mh = min(22, h - 3)
                    my = max(1, (h - mh) // 2)
                    mx = max(2, (w - mw) // 2)
                    modal_rows = ["".join(grid[r]) for r in range(my + 1, my + mh - 1)]
                    self.assertTrue(
                        all(row[mx + mw - 1] == "│" for row in modal_rows),
                        f"Modal ({mode}) right border overwritten at {w}x{h}",
                    )
                    app.modal_open = False

    def test_fii_and_crypto_in_default_catalog_and_search(self) -> None:
        client = FinanceClient()
        defaults = client.default_search_items()
        default_syms = [r.symbol for r in defaults]
        default_cats = {r.symbol: r.category for r in defaults}
        self.assertIn("MXRF11.SA", default_syms)
        self.assertEqual(default_cats["MXRF11.SA"], "FII")
        self.assertIn("BTC-USD", default_syms)
        self.assertEqual(default_cats["BTC-USD"], "Cripto")

        # Pattern search for FII not in catalog (e.g. ALZR11) and with .SA suffix
        res_alzr = client.search_symbols("ALZR11", remote=False)
        self.assertEqual(res_alzr[0].symbol, "ALZR11.SA")
        self.assertEqual(res_alzr[0].category, "FII")

        res_mxrf_sa = client.search_symbols("MXRF11.SA", remote=False)
        self.assertEqual(res_mxrf_sa[0].symbol, "MXRF11.SA")
        self.assertEqual(res_mxrf_sa[0].category, "FII")

        # Crypto search local + remote quoteType=CRYPTOCURRENCY
        res_btc = client.search_symbols("BTC", remote=False)
        self.assertTrue(any(r.symbol == "BTC-USD" and r.category == "Cripto" for r in res_btc))

        fake_remote = {
            "quotes": [
                {
                    "symbol": "DOGE-USD",
                    "shortname": "Dogecoin USD",
                    "exchange": "CCC",
                    "quoteType": "CRYPTOCURRENCY",
                }
            ]
        }
        with patch.object(client, "_get_json", return_value=fake_remote):
            remote_res = client.search_symbols("DOGE", remote=True)
        self.assertTrue(
            any(r.symbol == "DOGE-USD" and r.category == "Cripto" for r in remote_res)
        )

    def test_reopening_search_modal_clears_previous_query(self) -> None:
        mock_stdscr = MagicMock()
        mock_stdscr.getmaxyx.return_value = (30, 100)
        app = DevInvestApp(mock_stdscr, client=FinanceClient())

        app._open_modal("search")
        for ch in "MXRF11":
            app._handle_modal_key(ord(ch))
        self.assertEqual(app.search_query, "MXRF11")
        app.modal_open = False

        app._open_modal("search")
        self.assertEqual(app.search_query, "")
        self.assertEqual(app._remote_searched_query, "")


if __name__ == "__main__":
    unittest.main()
