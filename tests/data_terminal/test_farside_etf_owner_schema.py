from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from datetime import date
from unittest import mock

from scripts.data_terminal import farside_etf_owner as owner


ETH10 = ["ETHA", "ETHB", "FETH", "ETHW", "TETH", "ETHV", "QETH", "EZET", "ETHE", "ETH"]
ETH11 = ETH10[:8] + ["MSSE"] + ETH10[8:]
BTC12 = ["IBIT", "FBTC", "BITB", "ARKB", "BTCO", "EZBC", "BRRR", "HODL", "BTCW", "MSBT", "GBTC", "BTC"]
BTC12_TBIT = BTC12[:3] + ["TBIT"] + BTC12[4:]
TODAY = date(2026, 9, 23)


def row(cells, tag="td"):
    return "<tr>" + "".join(f"<{tag}>{cell}</{tag}>" for cell in cells) + "</tr>"


def values_for(tickers):
    vals = ["0.0"] * len(tickers)
    vals[0] = "10.0"
    vals[-1] = "2.0"
    return vals


def new_layout(tickers, *, total_label="Total", data=None):
    data = data or values_for(tickers)
    total = sum(float(v) for v in data if v not in {"-", ""})
    return (
        "<table><thead>"
        + row(["", *tickers, total_label], "th")
        + row(["Fee", *["0.25%"] * len(tickers), ""], "th")
        + "</thead><tbody>"
        + row(["18 Sep 2026", *data, str(total)])
        + "</tbody></table>"
    )


def old_two_row(tickers, data=None):
    data = data or values_for(tickers)
    total = sum(float(v) for v in data if v not in {"-", ""})
    issuers = ["Issuer"] * len(tickers)
    return (
        "<table>"
        + row(["", *issuers, "Total"], "th")
        + row(["", *tickers, ""])
        + row(["18 Sep 2026", *data, str(total)])
        + "</table>"
    )


def direct_layout(tickers):
    data = values_for(tickers)
    total = sum(float(v) for v in data)
    return "<table>" + row(["Date", *tickers, "Total"], "th") + row(["18 Sep 2026", *data, str(total)]) + "</table>"


class FarsideOwnerSchemaBindingTests(unittest.TestCase):
    def test_accepts_current_eth_msse_schema_by_name(self):
        rows, headers, mode = owner.parse_table(new_layout(ETH11), "ETH", TODAY)
        self.assertEqual(headers[1:-1], ETH11)
        self.assertEqual(mode, "SOURCE_TICKER_HEADER:FARSIDE_ETH_v2_11F_MSSE")
        decorated = owner.decorate(rows[0], headers, mode)
        self.assertEqual(decorated["fund_headers"], ETH11)
        self.assertTrue(decorated["total_parity"])

    def test_preserves_legacy_eth_two_row_schema(self):
        rows, headers, mode = owner.parse_table(old_two_row(ETH10), "ETH", TODAY)
        self.assertEqual(headers[1:-1], ETH10)
        self.assertEqual(mode, "SOURCE_TWO_ROW_TICKER_HEADER")
        self.assertTrue(owner.decorate(rows[0], headers, mode)["total_parity"])

    def test_preserves_btc_direct_schema(self):
        rows, headers, mode = owner.parse_table(direct_layout(BTC12), "BTC", TODAY)
        self.assertEqual(headers[1:-1], BTC12)
        self.assertEqual(mode, "DIRECT_DATE_TOTAL")
        self.assertTrue(owner.decorate(rows[0], headers, mode)["total_parity"])

    def test_accepts_exact_btc_tbit_source_revision(self):
        for html in (direct_layout(BTC12_TBIT), new_layout(BTC12_TBIT)):
            with self.subTest(html=html[:100]):
                rows, headers, mode = owner.parse_table(html, "BTC", TODAY)
                self.assertEqual(headers[1:-1], BTC12_TBIT)
                item = owner.decorate(rows[0], headers, mode)
                self.assertEqual(item["fund_headers"], BTC12_TBIT)
                self.assertEqual(item["fund_values"], [10.0] + [0.0] * 10 + [2.0])
                self.assertTrue(item["total_parity"])
        self.assertEqual(owner.registered_schema("BTC", BTC12_TBIT)["schema_id"],
                         "FARSIDE_BTC_v2_12F_TBIT")

    def test_accepts_both_ticker_vintages_without_rewriting_source_headers(self):
        for tickers in (BTC12, BTC12_TBIT):
            rows, headers, mode = owner.parse_table(direct_layout(tickers), "BTC", TODAY)
            self.assertEqual(owner.decorate(rows[0], headers, mode)["fund_headers"], tickers)

    def test_rejects_unregistered_btc_tbit_substitutions(self):
        wrong = BTC12_TBIT[:3] + ["XBIT"] + BTC12_TBIT[4:]
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SCHEMA_REVISION"):
            owner.parse_table(direct_layout(wrong), "BTC", TODAY)

    def test_rejects_reordered_btc_tbit_schema(self):
        wrong = BTC12_TBIT[:3] + [BTC12_TBIT[4], BTC12_TBIT[3]] + BTC12_TBIT[5:]
        with self.assertRaisesRegex(ValueError, "REORDERED"):
            owner.parse_table(direct_layout(wrong), "BTC", TODAY)

    def test_rejects_duplicate_btc_tbit_schema(self):
        wrong = BTC12_TBIT[:4] + ["TBIT"] + BTC12_TBIT[5:]
        with self.assertRaisesRegex(ValueError, "DUPLICATE_TICKER"):
            owner.parse_table(direct_layout(wrong), "BTC", TODAY)

    def test_rejects_btc_schema_in_eth_lane(self):
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SCHEMA_REVISION"):
            owner.parse_table(direct_layout(BTC12_TBIT), "ETH", TODAY)

    def test_rejects_same_width_unknown_ticker(self):
        bad = [("MSSX" if ticker == "MSSE" else ticker) for ticker in ETH11]
        with self.assertRaisesRegex(ValueError, "UNKNOWN_SCHEMA_REVISION"):
            owner.parse_table(new_layout(bad), "ETH", TODAY)

    def test_rejects_reordered_known_tickers_even_when_total_still_matches(self):
        bad = list(ETH11)
        i, j = bad.index("ETHE"), bad.index("ETH")
        bad[i], bad[j] = bad[j], bad[i]
        with self.assertRaisesRegex(ValueError, "REORDERED"):
            owner.parse_table(new_layout(bad), "ETH", TODAY)

    def test_rejects_duplicate_ticker(self):
        bad = [("ETHE" if ticker == "ETH" else ticker) for ticker in ETH11]
        with self.assertRaisesRegex(ValueError, "DUPLICATE_TICKER"):
            owner.parse_table(new_layout(bad), "ETH", TODAY)

    def test_rejects_headerless_exact_width_rows(self):
        data = values_for(ETH11)
        total = sum(float(v) for v in data)
        html = "<table>" + row(["18 Sep 2026", *data, str(total)]) + "</table>"
        with self.assertRaisesRegex(ValueError, "HEADER_NOT_FOUND"):
            owner.parse_table(html, "ETH", TODAY)

    def test_rejects_missing_total_label(self):
        with self.assertRaisesRegex(ValueError, "HEADER_NOT_FOUND"):
            owner.parse_table(new_layout(ETH11, total_label="Tot"), "ETH", TODAY)

    def test_short_data_row_fails_during_decoration(self):
        html = new_layout(ETH11)
        rows, headers, mode = owner.parse_table(html, "ETH", TODAY)
        broken = dict(rows[0])
        broken["values"] = broken["values"][:-1]
        broken["raw_cells"] = broken["raw_cells"][:-1]
        with self.assertRaisesRegex(ValueError, "COLUMN_COUNT_DRIFT"):
            owner.decorate(broken, headers, mode)



class SettlementCompletenessTests(unittest.TestCase):
    @staticmethod
    def table(tickers, rows):
        return "<table>" + row(["Date", *tickers, "Total"], "th") + "".join(row(r) for r in rows) + "</table>"

    @staticmethod
    def full(day, tickers):
        return [day, *values_for(tickers), "12.0"]

    def decorate(self, cells, tickers=BTC12_TBIT, asset="BTC"):
        records, headers, mode = owner.parse_table(self.table(tickers, [cells]), asset, TODAY)
        self.assertEqual(len(records), 1)
        return owner.decorate(records[0], headers, mode)

    def test_partial_without_earlier_numeric_is_not_structural(self):
        for tickers, asset in ((BTC12_TBIT, "BTC"), (BTC12, "BTC"), (ETH11, "ETH")):
            with self.subTest(asset=asset, tickers=tickers):
                held = self.decorate(["22 Sep 2026", "-", *["0.0"] * (len(tickers)-1), "0.0"], tickers, asset)
                self.assertIs(held["total_parity"], True)
                self.assertIs(held["session_final"], False)
                self.assertIs(held["unknown_cells_fully_accounted_by_reported_total"], False)
                self.assertEqual(held["incomplete_reason"], "PROVISIONAL_UNKNOWN_FUND_CELLS")

    def test_missing_total_cannot_be_final(self):
        item = self.decorate(["22 Sep 2026", *["0.0"] * 12, "-"])
        self.assertIsNone(item["reported_total"])
        self.assertIsNone(item["total_parity"])
        self.assertIs(item["session_final"], False)
        self.assertEqual(item["incomplete_reason"], "PROVISIONAL_REPORTED_TOTAL_MISSING")

    def test_overflow_never_passes_parity_or_enters_json(self):
        for cells in (
            ["22 Sep 2026", *["0.0"] * 12, "9" * 400],
            ["22 Sep 2026", *["0.0"] * 11, "9" * 400, "0.0"],
            ["22 Sep 2026", *["1" + "0" * 308] * 12, "0.0"],
            ["22 Sep 2026", *["0.0"] * 12, "1" + "0" * 308 + "B"],
        ):
            with self.subTest(total=cells[-1][:15]):
                item = self.decorate(cells)
                self.assertIs(item["session_final"], False)
                json.dumps(item, allow_nan=False)

    def test_all_dash_is_pending_with_zero_or_missing_reported_total(self):
        for total in ("0.0", "-", "12.5"):
            item = self.decorate(["22 Sep 2026", *["-"] * 12, total])
            self.assertIs(item["session_final"], False)
            self.assertEqual(item["incomplete_reason"], "PENDING_ALL_DASH")
            self.assertTrue(all(x is None for x in item["fund_values"]))

    def test_genuine_zero_and_normal_tolerance_remain_final(self):
        for total in ("0.0", "0.19"):
            item = self.decorate(["22 Sep 2026", *["0.0"] * 12, total])
            self.assertIs(item["session_final"], True)
            self.assertEqual(item["unknown_fund_cell_count"], 0)
        self.assertIs(self.decorate(["22 Sep 2026", *["0.0"] * 12, "0.21"])["session_final"], False)

    def run_cli(self, btc_rows, eth_rows, history_limit=10):
        # Exercise the actual CLI and receipt-writing path with only synthetic
        # input/output bytes; no filesystem or network dependency.
        data = {"fixture/btc.html": self.table(BTC12_TBIT, btc_rows).encode(),
                "fixture/eth.html": self.table(ETH11, eth_rows).encode()}

        class MemoryPath:
            def __init__(self, path):
                self.path = str(path)
            def __truediv__(self, path):
                return MemoryPath(self.path + "/" + path)
            def mkdir(self, **kwargs):
                pass
            def read_bytes(self):
                return data[self.path]
            def write_bytes(self, content):
                data[self.path] = content
            def write_text(self, content):
                self.write_bytes(content.encode())

        argv = ["owner", "--fixture-dir", "fixture", "--output-dir", "out",
                "--now-utc", "2026-09-23T06:05:00Z", "--history-limit", str(history_limit)]
        with mock.patch.object(owner, "Path", MemoryPath), mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            try:
                owner.main()
            except SystemExit as exc:
                self.assertEqual(exc.code, 2)
        return json.loads(data["out/owner_snapshot.json"]), json.loads(data["out/receipt.json"])

    def test_cli_partial_and_all_dash_never_replace_last_complete(self):
        for partial in (
            ["22 Sep 2026", "-", *["0.0"] * 11, "0.0"],
            ["22 Sep 2026", *["-"] * 12, "0.0"],
            ["22 Sep 2026", *["0.0"] * 12, "-"],
            ["22 Sep 2026", *["0.0"] * 12, "9"*400],
        ):
            with self.subTest(total=partial[-1][:15]):
                snap, receipt = self.run_cli([self.full("18 Sep 2026", BTC12_TBIT), partial],
                                             [self.full("18 Sep 2026", ETH11)])
                self.assertEqual(snap["status"], "PASS")
                self.assertEqual(receipt["row_count"], 2)
                self.assertEqual([x["date"] for x in snap["history_rows"]["BTC"]], ["2026-09-18"])
                self.assertEqual([x["date"] for x in snap["provisional_rows"]["BTC"]], ["2026-09-22"])
                self.assertIs(snap["provisional_rows"]["BTC"][0]["session_final"], False)
                self.assertEqual(next(x for x in snap["rows"] if x["asset"] == "BTC")["date"], "2026-09-18")

    def test_cli_no_in_window_complete_fails_without_reaching_back(self):
        partial = ["22 Sep 2026", "-", *["0.0"] * 11, "0.0"]
        snap, receipt = self.run_cli([self.full("18 Sep 2026", BTC12_TBIT), partial],
                                     [self.full("22 Sep 2026", ETH11)], history_limit=1)
        self.assertEqual(snap["status"], "DEGRADED")
        self.assertEqual(snap["history_rows"]["BTC"], [])
        self.assertEqual(snap["provisional_rows"]["BTC"][0]["date"], "2026-09-22")
        self.assertEqual(receipt["row_count"], 1)

    def test_cli_parity_failure_still_degrades_even_when_prior_complete(self):
        bad = ["22 Sep 2026", "-", *["0.0"] * 11, "12.0"]
        snap, receipt = self.run_cli([self.full("18 Sep 2026", BTC12_TBIT), bad],
                                     [self.full("18 Sep 2026", ETH11)])
        self.assertEqual(snap["status"], "DEGRADED")
        self.assertIs(receipt["parity_failed"], True)

    def test_cli_in_window_bad_parity_cannot_hide_behind_later_complete(self):
        bad = ["21 Sep 2026", *["0.0"] * 12, "12.0"]
        btc = [self.full("18 Sep 2026", BTC12_TBIT), bad, self.full("22 Sep 2026", BTC12_TBIT)]
        eth = [self.full(day, ETH11) for day in ("18 Sep 2026", "21 Sep 2026", "22 Sep 2026")]
        snap, receipt = self.run_cli(btc, eth)
        self.assertEqual(snap["status"], "DEGRADED")
        self.assertIs(receipt["parity_failed"], True)
        self.assertEqual([x["date"] for x in snap["history_rows"]["BTC"]], ["2026-09-18", "2026-09-22"])
        self.assertEqual([x["date"] for x in snap["provisional_rows"]["BTC"]], ["2026-09-21"])
        # Exactly the configured raw window: an older bad row is not newly
        # materialized, nor allowed to poison the current bounded receipt.
        bounded, bounded_receipt = self.run_cli(btc, eth, history_limit=1)
        self.assertEqual(bounded["status"], "PASS")
        self.assertIs(bounded_receipt["parity_failed"], False)
        self.assertEqual([x["date"] for x in bounded["history_rows"]["BTC"]], ["2026-09-22"])

    def test_cli_later_complete_zero_is_eligible_without_backdating(self):
        snap, _ = self.run_cli([self.full("18 Sep 2026", BTC12_TBIT),
                               ["22 Sep 2026", *["0.0"] * 12, "0.0"]],
                               [self.full("22 Sep 2026", ETH11)])
        self.assertEqual(snap["provisional_rows"]["BTC"], [])
        self.assertEqual(snap["history_rows"]["BTC"][-1]["date"], "2026-09-22")
        self.assertTrue(snap["history_rows"]["BTC"][-1]["session_final"])


if __name__ == "__main__":
    unittest.main()
