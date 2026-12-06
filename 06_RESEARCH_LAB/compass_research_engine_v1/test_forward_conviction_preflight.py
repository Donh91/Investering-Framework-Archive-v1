import copy
import unittest
from datetime import timedelta
from forward_conviction_preflight import (FAMILIES, SEMANTICS, WINDOWS, conviction,
                                          compare_challenger, utc)


def target(window="1_3d"):
    cutoff = utc("2026-12-01T00:00:00Z")
    start, end = WINDOWS[window]
    fmt = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    return dict(asset="BTC", quote="USDT", venue="SYNTHETIC", reference_price=100,
                reference_at=fmt(cutoff), cutoff_at=fmt(cutoff), window=window,
                window_start=fmt(cutoff+timedelta(days=start)), window_end=fmt(cutoff+timedelta(days=end)),
                semantics=SEMANTICS)


def rows(t, scores):
    return [dict(family=family, target=copy.deepcopy(t), kind="FORWARD_VIEW",
                 observed_at=t["reference_at"], declared_known_at=t["cutoff_at"],
                 source_sha256=f"{i+1:064x}", upstream_families=[f"source_{i}"], score=score)
            for i, (family, score) in enumerate(zip(FAMILIES, scores))]


def b1(t, p=.8):
    return dict(target=copy.deepcopy(t), formula_version="B1", semantics=SEMANTICS,
                applied=True, has_directional_view=True, p_up=p, source_sha256="a"*64,
                issued_at=t["cutoff_at"], declared_known_at=t["cutoff_at"])


class ForwardConvictionTest(unittest.TestCase):
    def test_scale_and_symmetry(self):
        t = target()
        for s, expected in [(-1, 1), (-.6, 20), (-.2, 40), (0, 50), (.2, 60), (.6, 80), (1, 99)]:
            with self.subTest(s=s):
                result = conviction(t, rows(t, [s]*5))
                self.assertEqual(result["bull"], expected)
                self.assertEqual(result["bull"]+result["bear"], 100)
                self.assertEqual(result["bull"], conviction(t, rows(t, [-s]*5))["bear"])
                self.assertIsNone(result["probability"])
                self.assertFalse(result["scientific_admission"])

    def test_missing_is_not_neutral(self):
        t = target()
        for scores in [[], [0]*4, [0, 0, None, 0, 0]]:
            self.assertIsNone(conviction(t, rows(t, scores))["bull"])
        conflict = conviction(t, rows(t, [-1, 1, 0, 0, 0]))
        neutral = conviction(t, rows(t, [0]*5))
        self.assertEqual(conflict["bull"], 50)
        self.assertEqual(neutral["bull"], 50)
        self.assertEqual(conflict["evidence_relationship"], "CONFLICTING")
        self.assertEqual(neutral["evidence_relationship"], "ALL_NEUTRAL")
        self.assertEqual(conflict["directional_coherence"], 0)
        self.assertIsNone(neutral["directional_coherence"])
        self.assertEqual(conflict["gross_strength"], .4)

    def test_horizons_do_not_leak(self):
        for w in WINDOWS:
            t = target(w)
            self.assertEqual(conviction(t, rows(t, [.25]*5))["bull"], 62.5)
        with self.assertRaises(ValueError):
            conviction(target("14_20d"), rows(target("5_7d"), [1]*5))

    def test_malformed_and_duplicate_views(self):
        t = target()
        for field, value in [("kind", "NOWCAST"), ("score", True), ("score", float("nan")),
                             ("score", 1.1), ("source_sha256", "0"*63),
                             ("declared_known_at", "2026-12-01T00:00:01Z"),
                             ("observed_at", "2026-12-01T00:00:01Z"),
                             ("family", FAMILIES[1]), ("source_sha256", f"{2:064x}"),
                             ("upstream_families", ["source_1"]),
                             ("upstream_families", ["source_0", "source_0"])]:
            with self.subTest(field=field, value=value):
                r = rows(t, [1]*5)
                r[0][field] = value
                with self.assertRaises(ValueError):
                    conviction(t, r)

    def test_exact_target(self):
        t = target()
        for field, value in [("quote", "USD"), ("venue", "OTHER"), ("reference_price", 101),
                             ("window_end", "2026-12-04T01:00:00Z")]:
            with self.subTest(field=field):
                r = rows(t, [1]*5)
                r[0]["target"][field] = value
                with self.assertRaises(ValueError):
                    conviction(t, r)

    def test_challenger_comparison(self):
        t = target()
        views = rows(t, [.6]*5)
        c = conviction(t, views)
        for p, label in [(.8, "AGREE"), (.2, "DISAGREE"), (.5, "NEUTRAL_OR_DIFFERENT")]:
            self.assertEqual(compare_challenger(t, views, b1(t, p))["relationship"], label)
        self.assertFalse(compare_challenger(t, views, b1(t))["production_authority"])
        self.assertIsNone(c["probability"])
        for field, value in [("applied", False), ("has_directional_view", False), ("applied", 1),
                             ("formula_version", "B2"), ("semantics", "NOWCAST")]:
            b = b1(t)
            b[field] = value
            self.assertEqual(compare_challenger(t, views, b)["status"], "UNAVAILABLE")
        self.assertEqual(compare_challenger(t, views, b1(target("14_20d")))["status"], "UNAVAILABLE")
        self.assertEqual(compare_challenger(t, views, None)["status"], "UNAVAILABLE")
        self.assertEqual(compare_challenger(t, [], b1(t))["status"], "UNAVAILABLE")
        for p in (True, -0.01, 1.01, float("nan")):
            with self.assertRaises(ValueError):
                compare_challenger(t, views, b1(t, p))
        with self.assertRaises(ValueError):
            compare_challenger(t, views, {**b1(t), "source_sha256": "bad"})
        self.assertEqual(compare_challenger(t, rows(t, [0]*5), b1(t, .5))["relationship"], "AGREE")
        for field in ("issued_at", "declared_known_at"):
            with self.assertRaises(ValueError):
                compare_challenger(t, views, {**b1(t), field: "2026-12-01T00:00:01Z"})

    def test_target_clock_and_unknown_window(self):
        t = target()
        for field, value in [("window", "2_3w"), ("reference_at", "2026-12-01T00:00:01Z"),
                             ("cutoff_at", "2026-12-01T00:00:01Z"), ("reference_price", True),
                             ("semantics", "PATH_RETURN"), ("venue", "BINANCE")]:
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    conviction({**t, field: value}, [])


if __name__ == "__main__":
    unittest.main()
