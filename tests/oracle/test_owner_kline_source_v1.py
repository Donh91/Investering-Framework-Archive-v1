"""Offline tests: ORACLE #722 R2, the production KlineSource over the owner transport.

owner_kline_source_v1.OwnerKlineSource calls the legacy settlement owner's own
fetch_bytes, which runs for real here; only urllib's urlopen underneath it is an
in-memory fake that answers the exact owner klines URL with SYNTHETIC bytes.
Socket connect and DNS lookups are tripwired. Candidate CP039 (#2479/7539773920),
adapted: the allowlist is built from verified due bindings, the receipt time is a
sample of the run's AcquisitionClock, and every allowance is spent before its one
fetch. Passing here is not production evidence.
"""
from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
from datetime import timedelta
from unittest import mock

from scripts.learning import forecast_settlement_price_owner as owner
from scripts.learning import strategic_compass_outcomes as scm
from scripts.oracle import owner_kline_source_v1 as oks
from scripts.oracle import settlement_producer_v1 as sp
from tests.oracle import synthetic_chain_v1 as syn

ROOT = syn.ROOT
SOURCE = ROOT / "scripts/oracle/owner_kline_source_v1.py"
CLOSES = {"BTCUSDT": "125.5", "ETHUSDT": "10.75"}


def kline_bytes(url: str, *, shift_ms: int = 0) -> bytes:
    """SYNTHETIC body of the public klines endpoint for the exact owner request URL."""
    params = dict(urllib.parse.parse_qsl(url.partition("?")[2], strict_parsing=True))
    opened = int(params["startTime"]) + shift_ms
    close = CLOSES[params["symbol"]]
    return json.dumps([[opened, close, close, close, close, "1.0", opened + 59_999, "1.0", 1, "0.5", "0.5", "0"]]).encode()


class FakeResponse:
    def __init__(self, raw: bytes):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *args):
        return self.raw


class FakeUrlopen:
    """Stands in for urllib.request.urlopen under owner.fetch_bytes. Records each request."""

    def __init__(self, answers: dict, events: list):
        self.answers = answers
        self.events = events
        self.requests: list[tuple] = []

    def __call__(self, request, timeout=None):
        self.requests.append((request.get_method(), request.full_url, dict(request.header_items()),
                              request.data, timeout))
        self.events.append("fetch")
        answer = self.answers.get(request.full_url)
        if answer is None:
            raise urllib.error.URLError("no synthetic route")
        if isinstance(answer, BaseException):
            raise answer
        return FakeResponse(answer)


class OwnerSourceCase(syn.ChainCase):
    def setUp(self):
        super().setUp()
        self.c = self.chain()
        self.cohort = self.c.cohort()
        self.cutoff = syn.at(self.c.run_fx["producer_step"][0])       # after the 14d targets, before 21d
        self.ms = timedelta(milliseconds=1)
        self.btc = self.binding_for("BTC", 14)
        self.eth = self.binding_for("ETH", 14)
        self.ethbtc = self.binding_for("ETHBTC", 14)
        self.events: list[str] = []
        self.clock_reads = 0

    def binding_for(self, asset, days):
        return scm.oracle_settlement_binding(self.cohort, self.cohort["targets"][asset][str(days)])

    def url(self, binding, symbol):
        return owner.binance_request(symbol, owner.parse_dt(binding["target_at_utc"]))[0]

    def clock(self, *values):
        """The run's AcquisitionClock; each read returns the next value (cutoff + offset)."""
        values = iter([self.cutoff + v if isinstance(v, timedelta) else v for v in values])

        def read():
            self.events.append("clock")
            self.clock_reads += 1
            value = next(values)
            if isinstance(value, BaseException):
                raise value
            return value
        return sp.AcquisitionClock(self.cutoff, read)

    def transport(self, answers=None):
        urls = {self.url(b, s) for b in (self.btc, self.eth, self.ethbtc) for s in sp.LEGS[b["asset"]]}
        fake = FakeUrlopen(answers if answers is not None else {u: kline_bytes(u) for u in urls}, self.events)
        patcher = mock.patch.object(owner.urllib.request, "urlopen", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def source(self, *bindings, clock=None):
        return oks.OwnerKlineSource(list(bindings), cutoff=self.cutoff, clock=clock or self.clock(self.ms))


class TransportTests(OwnerSourceCase):
    def test_exact_get_through_the_owner_transport_then_the_clock(self):
        fake = self.transport()
        url = self.url(self.btc, "BTCUSDT")
        response = self.source(self.btc).get(url)
        self.assertIsInstance(response, sp.KlineResponse)
        self.assertEqual(response, sp.KlineResponse(url, kline_bytes(url), self.cutoff + self.ms))
        (method, full_url, headers, data, timeout), = fake.requests
        self.assertEqual((method, full_url, data, timeout), ("GET", url, None, 20.0))
        self.assertTrue(full_url.startswith(owner.BINANCE_BASE + "?"))
        self.assertEqual(headers, {"User-agent": "Investering-Forecast-Settlement/1.0", "Accept": "application/json"})
        self.assertEqual(self.events, ["fetch", "clock"])           # the receipt time is sampled after the bytes

    def test_allowlist_is_exactly_the_due_legs_and_refuses_before_any_fetch(self):
        fake = self.transport()
        source = self.source(self.btc, self.ethbtc)
        btc_url, eth_url = self.url(self.ethbtc, "BTCUSDT"), self.url(self.ethbtc, "ETHUSDT")
        self.assertEqual(source.allowed_urls, frozenset({btc_url, eth_url}))
        direct = owner.binance_request("ETHBTC", owner.parse_dt(self.ethbtc["target_at_utc"]))[0]
        refused = [
            direct,                                                        # the direct ETHBTC instrument
            btc_url.replace("limit=1", "limit=2"),                         # modified query
            btc_url.replace("interval=1m", "interval=5m"),
            btc_url + "&x=1",
            btc_url.replace("https://", "http://"),
            self.url(self.binding_for("BTC", 21), "BTCUSDT"),               # another (not due) target
            None, b"bytes", 7,
        ]
        for candidate in refused:
            with self.subTest(url=candidate):
                self.assertCode("ORACLE_PRODUCER_REQUEST_MISMATCH", lambda: source.get(candidate))
        self.assertEqual((fake.requests, self.clock_reads), ([], 0))

    def test_one_fetch_per_due_leg_and_never_a_second_try(self):
        fake = self.transport()
        url = self.url(self.btc, "BTCUSDT")
        single = self.source(self.btc, clock=self.clock(self.ms, 2 * self.ms))
        single.get(url)
        self.assertCode("ORACLE_PRODUCER_REQUEST_REPEATED", lambda: single.get(url))
        self.assertEqual((len(fake.requests), single.fetches), (1, 1))
        # BTC 14d and ETHBTC 14d share the BTCUSDT minute: two allowances, still never a third.
        shared = self.source(self.btc, self.ethbtc, clock=self.clock(self.ms, 2 * self.ms, 3 * self.ms))
        shared.get(url)
        shared.get(url)
        self.assertCode("ORACLE_PRODUCER_REQUEST_REPEATED", lambda: shared.get(url))
        self.assertEqual((len(fake.requests), shared.fetches), (3, 2))

    def test_network_failure_is_typed_after_one_call_with_no_retry_and_no_clock(self):
        url = self.url(self.btc, "BTCUSDT")
        failures = {
            "http_429": urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(b"slow down")),
            "http_451": urllib.error.HTTPError(url, 451, "Unavailable", {}, io.BytesIO(b"")),
            "url_error": urllib.error.URLError("unreachable"),
            "timeout": TimeoutError("timed out"),
            "os_error": OSError("reset"),
            "empty_body": b"",
        }
        for name, answer in failures.items():
            with self.subTest(failure=name):
                self.events.clear()
                self.clock_reads = 0
                with mock.patch.object(owner.urllib.request, "urlopen", FakeUrlopen({url: answer}, self.events)) as fake:
                    source = self.source(self.btc)
                    self.assertCode("ORACLE_PRODUCER_SOURCE_UNAVAILABLE", lambda: source.get(url))
                    self.assertCode("ORACLE_PRODUCER_REQUEST_REPEATED", lambda: source.get(url))
                    self.assertEqual((len(fake.requests), self.clock_reads, source.fetches), (1, 0, 1))

    def test_raw_bytes_are_bounded_by_the_adapter_itself(self):
        url = self.url(self.btc, "BTCUSDT")
        self.transport({url: b"x" * (sp.RAW_LIMIT + 1)})
        self.assertCode("ORACLE_PRODUCER_RAW_INVALID", lambda: self.source(self.btc).get(url))
        self.transport({url: b"x" * sp.RAW_LIMIT})
        self.assertEqual(len(self.source(self.btc).get(url).raw), sp.RAW_LIMIT)

    def test_clock_refusals_are_typed(self):
        url = self.url(self.btc, "BTCUSDT")
        self.transport()
        naive = (self.cutoff + self.ms).replace(tzinfo=None)
        for name, value in (("naive", naive), ("before_cutoff", -self.ms), ("raises", RuntimeError("clock"))):
            with self.subTest(clock=name):
                source = self.source(self.btc, clock=self.clock(value))
                self.assertCode("ORACLE_PRODUCER_RETRIEVAL_CLOCK_INVALID", lambda: source.get(url))
        for clock in (None, object(), lambda: self.cutoff):
            with self.subTest(clock=clock):
                self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID",
                                lambda: oks.OwnerKlineSource([self.btc], cutoff=self.cutoff, clock=clock))
        self.assertCode("ORACLE_PRODUCER_ARGUMENT_INVALID", lambda: oks.OwnerKlineSource(
            [self.btc], cutoff=self.cutoff.replace(tzinfo=None), clock=self.clock(self.ms)))

    def test_construction_refusals_fetch_nothing(self):
        fake = self.transport()
        not_due = self.binding_for("BTC", 21)
        cases = {
            "ORACLE_PRODUCER_NOT_DUE": [[self.btc, not_due]],
            "ORACLE_PRODUCER_BINDING_SCHEMA_INVALID": [[{**self.btc, "extra": 1}], [{}]],
            "ORACLE_PRODUCER_BINDING_INVALID": [[{**self.btc, "asset": "ETH", "quote": "USDT"}]],
            "ORACLE_PRODUCER_DUPLICATE_TARGET": [[self.btc, dict(self.btc)]],
            "ORACLE_PRODUCER_ARGUMENT_INVALID": ["not-a-list", self.btc, None, [None]],
            "ORACLE_PRODUCER_TOO_MANY_TARGETS": [[self.btc] * (sp.MAX_TARGETS + 1)],
        }
        for code, inputs in cases.items():
            for index, bindings in enumerate(inputs):
                with self.subTest(code=code, case=index):
                    self.assertCode(code, lambda: oks.OwnerKlineSource(bindings, cutoff=self.cutoff,
                                                                       clock=self.clock(self.ms)))
        early = owner.parse_dt(self.btc["target_at_utc"]) - self.ms
        self.assertCode("ORACLE_PRODUCER_NOT_DUE", lambda: oks.OwnerKlineSource(
            [self.btc], cutoff=early, clock=sp.AcquisitionClock(early, lambda: early)))
        real = owner.binance_request
        with mock.patch.object(owner, "binance_request",
                               side_effect=lambda s, t: (real(s, t)[0], real(s, t)[1] - timedelta(minutes=1))):
            self.assertCode("ORACLE_PRODUCER_TARGET_NOT_MINUTE_ALIGNED", lambda: self.source(self.btc))
        self.assertEqual((fake.requests, self.clock_reads), ([], 0))
        self.assertEqual(oks.OwnerKlineSource([], cutoff=self.cutoff, clock=self.clock()).allowed_urls, frozenset())


class ProducerIntegrationTests(OwnerSourceCase):
    """The adapter under the real producer: original request, transport and parser end to end."""

    def test_live_two_leg_acquisition_through_the_owner_transport_and_parser(self):
        fake = self.transport()
        ms = self.ms
        clock = self.clock(ms, 2 * ms, 3 * ms, 10 * ms, 11 * ms, 12 * ms)   # started, retrieved, upper per leg
        source = oks.OwnerKlineSource([self.ethbtc], cutoff=self.cutoff, clock=clock)
        produced = sp.produce_oracle_settlement(self.ethbtc, self.c.publication, source, as_of=self.cutoff,
                                                observation_clock=clock)
        legs = json.loads(produced.evidence_bytes)["legs"]
        for symbol, retrieved in (("BTCUSDT", 2 * ms), ("ETHUSDT", 11 * ms)):
            url = self.url(self.ethbtc, symbol)
            self.assertEqual(legs[symbol]["source_request_url"], url)
            self.assertEqual(legs[symbol]["source_retrieved_at_utc"], owner.iso(self.cutoff + retrieved))
            self.assertEqual(produced.raw_by_symbol()[symbol], kline_bytes(url))
        self.assertEqual([r[1] for r in fake.requests],
                         [self.url(self.ethbtc, "BTCUSDT"), self.url(self.ethbtc, "ETHUSDT")])
        self.assertEqual(self.events, ["clock", "fetch", "clock", "clock"] * 2)

    def test_positive_control_a_fixed_cutoff_without_the_clock_refuses_a_live_receipt(self):
        # Replay mode (no observation clock) bounds retrieval by the cutoff: a truthful live
        # receipt 1 ms after it must be refused, so the clock above is what admits live reads.
        self.transport()
        source = self.source(self.btc, clock=self.clock(self.ms))
        self.assertCode("ORACLE_PRODUCER_OBSERVATION_AFTER_AS_OF", lambda: sp.produce_oracle_settlement(
            self.btc, self.c.publication, source, as_of=self.cutoff))

    def test_wrong_candle_bytes_are_rejected_by_the_owner_parser(self):
        url = self.url(self.btc, "BTCUSDT")
        self.transport({url: kline_bytes(url, shift_ms=-60_000)})
        clock = self.clock(self.ms, 2 * self.ms, 3 * self.ms)
        source = oks.OwnerKlineSource([self.btc], cutoff=self.cutoff, clock=clock)
        self.assertCode("ORACLE_PRODUCER_SOURCE_REJECTED", lambda: sp.produce_oracle_settlement(
            self.btc, self.c.publication, source, as_of=self.cutoff, observation_clock=clock))


class BoundaryTests(OwnerSourceCase):
    def test_the_only_network_path_is_the_owner_transport(self):
        text = SOURCE.read_text()
        self.assertEqual(text.count("owner.fetch_bytes("), 1)
        for forbidden in ("urlopen", "urllib", "http.client", "requests", "socket", "subprocess", "os.system",
                          "environ", "getenv", "argparse", "sys.argv"):
            self.assertNotIn(forbidden, text)

    def test_the_producer_cli_still_refuses_and_does_not_import_the_adapter(self):
        self.assertCode("ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED", sp._production_source)
        self.assertCode("ORACLE_PRODUCER_PRODUCTION_SOURCE_NOT_WIRED", lambda: sp._production_targets(self.repo, self.cutoff))
        producer = (ROOT / "scripts/oracle/settlement_producer_v1.py").read_text()
        self.assertIsNone(re.search(r"owner_kline_source|receipt_targets|custody_readers", producer))

    def test_every_new_producer_code_is_recorded_by_the_existing_consumer(self):
        for code in ("ORACLE_PRODUCER_REQUEST_REPEATED",):
            self.assertIn(code, sp.ERROR_CODES)
            self.assertRegex(code, r"\AORACLE_PRODUCER_[A-Z_]+\Z")
