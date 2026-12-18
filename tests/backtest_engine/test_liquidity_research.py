from __future__ import annotations

import math
import unittest
from unittest.mock import patch

from backtest_engine import liquidity_research as research

from backtest_engine.liquidity_research import (
    ResearchContractViolation,
    benjamini_hochberg_adjust,
    block_permutation_family_max,
    first_differences,
    holm_adjust,
    lagged_correlation,
    pearson_correlation,
    purged_expanding_walk_forward,
    rolling_beta,
    scan_lags,
    validate_dag,
)


class LiquidityResearchStatisticsTests(unittest.TestCase):
    def test_shared_trend_can_create_high_level_correlation_without_change_correlation(self) -> None:
        x = [float(index) + math.sin(index) for index in range(1, 200)]
        y = [3.0 * index + math.cos(index * 1.7) * 20.0 for index in range(1, 200)]
        self.assertGreater(pearson_correlation(x, y), 0.97)
        self.assertLess(abs(pearson_correlation(first_differences(x), first_differences(y))), 0.20)

    def test_true_positive_lag_is_recovered(self) -> None:
        predictor = [math.sin(index / 7.0) + 0.2 * math.sin(index / 2.0) for index in range(300)]
        outcome = [0.0, 0.0, 0.0] + predictor[:-3]
        results = scan_lags(predictor, outcome, range(0, 9))
        best = max(results, key=lambda row: abs(row.correlation))
        self.assertEqual(best.lag, 3)
        self.assertGreater(best.correlation, 0.99)

    def test_lag_counts_only_finite_pairs(self) -> None:
        nan = math.nan
        same_clock = lagged_correlation(
            [1, 2, nan, 4, 5, 6, 7], [20, nan, 90, 80, 100, nan, 140], 0
        )
        self.assertEqual(same_clock.sample_size, 4)
        self.assertAlmostEqual(same_clock.correlation, 1.0)

        positive_lag = lagged_correlation(
            [1, nan, 3, 4, 5, 6], [99, 2, 99, 6, nan, 10], 1
        )
        self.assertEqual(positive_lag.sample_size, 3)
        self.assertAlmostEqual(positive_lag.correlation, 1.0)

    def test_paired_bootstrap_uses_same_draw_on_the_aligned_lag(self) -> None:
        x = [2, 9, 4, 0, 8, 7, 5]
        y = [99, 88, 5, 4, 3, 7, 2]
        with patch.object(research, "moving_block_bootstrap_indices", return_value=[(2, 3, 0, 1, 1)]) as sampler:
            (result,) = research.lag_grid_block_bootstrap(x, y, [2], block_length=2, replications=1, seed=17)
        sampler.assert_called_once_with(5, 2, 1, 17)
        self.assertEqual(result.observed.sample_size, 5)
        self.assertAlmostEqual(result.observed.correlation, -0.7635135135135135)
        self.assertAlmostEqual(result.resampled_correlations[0], -0.6615485214539891)
        self.assertEqual((result.block_length, result.seed), (2, 17))

    def test_paired_bootstrap_preserves_positive_pairing(self) -> None:
        x = [2, 10, 7, 5, 1, 9, 4, 6, 8]
        y = [99, 88] + [4 * v - 7 for v in x[:-2]]
        (result,) = research.lag_grid_block_bootstrap(x, y, [2], block_length=3, replications=24, seed=17)
        self.assertEqual(len(result.resampled_correlations), 24)
        self.assertAlmostEqual(result.observed.correlation, 1.0)
        self.assertTrue(all(math.isclose(v, 1.0, rel_tol=1e-12) for v in result.resampled_correlations))

    def test_paired_bootstrap_draws_change_with_seed_not_grid_order(self) -> None:
        x = [2, 10, 7, 5, 1, 9, 4, 6, 8]
        y = [5, 9, 4, 8, 1, 10, 3, 2, 6]
        def run(lags, seed=17):
            return research.lag_grid_block_bootstrap(x, y, lags, block_length=3, replications=32, seed=seed)
        forward = run([1, 2])
        self.assertEqual(forward, run([2, 1]))
        self.assertEqual(forward[1], run([2])[0])
        self.assertNotEqual(forward[1].resampled_correlations, run([2], seed=18)[0].resampled_correlations)
        self.assertGreater(len(set(forward[1].resampled_correlations)), 1)
        for actual, baseline in zip(forward, scan_lags(x, y, [1, 2])):
            self.assertEqual(actual.observed.lag, baseline.lag)
            self.assertEqual(actual.observed.sample_size, baseline.sample_size)
            self.assertAlmostEqual(actual.observed.correlation, baseline.correlation, places=14)

    def test_paired_bootstrap_rejects_bad_grid_or_configuration_before_sampling(self) -> None:
        x = list(range(9))
        y = x[::-1]
        bad = [
            ([], {}), ([1, 1], {}), ([-1], {}), ([1.5], {}), (["1"], {}), ([False], {}),
            ([7], {}), ([1], {"block_length": 1}), ([5], {"block_length": 4}),
            ([1], {"block_length": True}), ([1], {"replications": 0}), ([1], {"replications": True}),
            ([1], {"seed": True}), ([1], {"seed": None}),
        ]
        for lags, extras in bad:
            with self.subTest(lags=lags, extras=extras), patch.object(research, "moving_block_bootstrap_indices") as sampler:
                kwargs = {"block_length": 2, "replications": 4, "seed": 17, **extras}
                with self.assertRaises(ResearchContractViolation):
                    research.lag_grid_block_bootstrap(x, y, lags, **kwargs)
                sampler.assert_not_called()

    def test_paired_bootstrap_refuses_gaps_and_numeric_coercions(self) -> None:
        x = [1, 2, 3, 4, 5, 6]
        y = [6, 1, 5, 2, 4, 3]
        kwargs = dict(block_length=2, replications=4, seed=17)
        for malformed in (math.nan, math.inf, -math.inf, "3", None, True, 10**400):
            changed = y.copy()
            changed[0] = malformed  # Even a sample excluded by this lag may not hide a gap in the input grid.
            with self.subTest(malformed=type(malformed).__name__), self.assertRaises(ResearchContractViolation):
                research.lag_grid_block_bootstrap(x, changed, [2], **kwargs)
        with self.assertRaises(ResearchContractViolation):
            research.lag_grid_block_bootstrap(x, y[:-1], [1], **kwargs)

    def test_paired_bootstrap_does_not_replace_a_degenerate_draw(self) -> None:
        x = [0.1, 0.1, 2.0]
        y = [1, 2, 3]
        with patch.object(research, "moving_block_bootstrap_indices", return_value=[(0, 1, 0)]) as sampler:
            with self.assertRaisesRegex(ResearchContractViolation, "zero-variance"):
                research.lag_grid_block_bootstrap(x, y, [0], block_length=2, replications=1, seed=17)
        sampler.assert_called_once_with(3, 2, 1, 17)
        with self.assertRaisesRegex(ResearchContractViolation, "zero-variance"):
            research.lag_grid_block_bootstrap([0.1] * 5, [1, 2, 3, 4, 5], [0],
                                              block_length=2, replications=1, seed=17)

    def test_paired_bootstrap_rescales_large_and_tiny_finite_values(self) -> None:
        x = [2, 10, 7, 5, 1, 9, 4, 6, 8]
        y = [5, 9, 4, 8, 1, 10, 3, 2, 6]
        kwargs = dict(block_length=3, replications=24, seed=17)
        (baseline,) = research.lag_grid_block_bootstrap(x, y, [2], **kwargs)
        (scaled,) = research.lag_grid_block_bootstrap(
            [v * 1e200 for v in x], [v * 1e-200 for v in y], [2], **kwargs)
        self.assertAlmostEqual(baseline.observed.correlation, scaled.observed.correlation, places=14)
        for original, scaled_draw in zip(baseline.resampled_correlations, scaled.resampled_correlations):
            self.assertAlmostEqual(original, scaled_draw, places=14)

    def test_paired_bootstrap_resolves_exact_units_at_large_offset(self) -> None:
        x = [2**53 - offset for offset in (4, 3, 2, 1)]
        y = [0, 1, 2, 3]
        (row,) = research.lag_grid_block_bootstrap(x, y, [0], block_length=2, replications=16, seed=17)
        self.assertAlmostEqual(row.observed.correlation, 1.0, places=14)
        self.assertTrue(all(math.isclose(draw, 1.0, rel_tol=1e-14) for draw in row.resampled_correlations))

    def test_paired_bootstrap_never_rounds_nonrepresentable_integer_input(self) -> None:
        with self.assertRaisesRegex(ResearchContractViolation, "exactly representable"):
            research.lag_grid_block_bootstrap([1, 2, 3, 2**53 + 1], [1, 2, 3, 4], [0],
                                              block_length=2, replications=4, seed=17)

    def test_negative_lag_is_rejected(self) -> None:
        with self.assertRaises(ResearchContractViolation):
            lagged_correlation([1, 2, 3, 4], [1, 2, 3, 4], -1)

    def test_multiple_testing_adjustments_are_bounded_and_ordered(self) -> None:
        p_values = [0.001, 0.01, 0.04, 0.20]
        holm = holm_adjust(p_values)
        bh = benjamini_hochberg_adjust(p_values)
        self.assertTrue(all(0.0 <= value <= 1.0 for value in holm + bh))
        self.assertGreaterEqual(holm[0], p_values[0])
        self.assertGreaterEqual(bh[0], p_values[0])

    def test_adjustment_rejects_nonfinite_and_out_of_range_pvalues(self) -> None:
        for adjust in (holm_adjust, benjamini_hochberg_adjust):
            for invalid in (-0.01, 1.01, math.nan, math.inf, -math.inf):
                for position in range(3):
                    values = [0.1, 0.2]
                    values.insert(position, invalid)
                    with self.subTest(adjust=adjust.__name__, invalid=invalid, position=position):
                        with self.assertRaises(ResearchContractViolation):
                            adjust(values)

    def test_adjustment_preserves_valid_boundary_values(self) -> None:
        for adjust in (holm_adjust, benjamini_hochberg_adjust):
            self.assertEqual(adjust([]), [])
            self.assertEqual(adjust([0.0, 1.0]), [0.0, 1.0])
            self.assertEqual(adjust([0.2, 0.2]), [0.4, 0.4] if adjust is holm_adjust else [0.2, 0.2])

    def test_adjustment_distinguishes_boolean_from_numeric_endpoints(self) -> None:
        for adjust in (holm_adjust, benjamini_hochberg_adjust):
            for value in (False, True):
                for position in range(3):
                    values = [0.1, 0.2]
                    values.insert(position, value)
                    with self.subTest(adjust=adjust.__name__, value=value, position=position):
                        with self.assertRaises(ResearchContractViolation):
                            adjust(values)
            self.assertEqual(adjust([0, 0.25, 1]), adjust([0.0, 0.25, 1.0]))

    def test_block_permutation_is_deterministic(self) -> None:
        x = [math.sin(index / 5.0) for index in range(100)]
        y = [math.cos(index / 8.0) for index in range(100)]
        a = block_permutation_family_max(x, y, [0, 1, 2, 3], block_size=8, permutations=20, seed=20260728)
        b = block_permutation_family_max(x, y, [0, 1, 2, 3], block_size=8, permutations=20, seed=20260728)
        self.assertEqual(a, b)

    def test_walk_forward_respects_purge_embargo_and_holdout(self) -> None:
        splits = purged_expanding_walk_forward(
            120, min_train=40, test_size=10, purge=3, embargo=2, final_holdout=20
        )
        for split in splits:
            self.assertGreaterEqual(split.test_start - split.train_end_exclusive, 3)
            self.assertLessEqual(split.test_end_exclusive, 100)
        self.assertGreaterEqual(splits[1].train_end_exclusive - splits[0].test_end_exclusive, 2)

    def test_rolling_beta_recovers_linear_exposure(self) -> None:
        x = [float(index) for index in range(30)]
        y = [2.5 * value + 7.0 for value in x]
        beta = rolling_beta(x, y, 10)
        self.assertAlmostEqual(beta[-1], 2.5, places=12)

    def test_dag_cycle_is_rejected(self) -> None:
        with self.assertRaises(ResearchContractViolation):
            validate_dag(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])
        self.assertEqual(validate_dag(["a", "b", "c"], [("a", "b"), ("b", "c")]), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
