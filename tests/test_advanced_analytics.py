"""Dataset-independent tests; no existing Phase 2 test is modified."""
import unittest
from datetime import date

import numpy as np
from src import advanced_analytics as aa


def fixture():
    periods = [date(2018 + i // 12, i % 12 + 1, 1) for i in range(96)]
    counts = [1000 + i * 7 + 20 * (i % 12) for i in range(96)]
    eligible = [i not in (0, 20, 21, 95) for i in range(96)]
    return periods, counts, eligible


class TestAdvancedAnalytics(unittest.TestCase):
    def test_features_match_independent_history(self):
        periods, counts, eligible = fixture()
        data = aa.prepare_features(periods, counts, eligible)
        expected = [i for i in range(12, len(periods)) if all(eligible[i-12:i+1])]
        self.assertEqual(data.periods, tuple(periods[i] for i in expected))
        for row, i in enumerate(expected):
            self.assertEqual(data.y[row], counts[i])
            np.testing.assert_allclose(data.X[row, :5], [counts[i-n] for n in (1,2,3,6,12)])
            np.testing.assert_allclose(data.X[row, 5:8], [sum(counts[i-n:i])/n for n in (3,6,12)])
            self.assertAlmostEqual(float(np.sum(data.X[row, 8:] ** 2)), 1.0)

    def test_missing_and_boundary_not_zero(self):
        periods, counts, eligible = fixture()
        data = aa.prepare_features(periods, counts, eligible)
        self.assertNotIn(periods[21], data.periods)
        self.assertNotIn(periods[33], data.periods)
        self.assertIn(periods[34], data.periods)
        self.assertNotIn(periods[-1], data.periods)
        counts[40] = 0
        changed = aa.prepare_features(periods, counts, eligible)
        self.assertEqual(changed.y[changed.periods.index(periods[40])], 0)

    def test_reject_invalid_calendar(self):
        periods, counts, eligible = fixture()
        with self.assertRaises(ValueError):
            aa.prepare_features(periods[1:], counts, eligible)
        with self.assertRaises(ValueError):
            aa.prepare_features(periods[:3]+periods[4:], counts[:3]+counts[4:], eligible[:3]+eligible[4:])
        with self.assertRaises(ValueError):
            aa.prepare_features(periods, [-1] * len(counts), eligible)

    def test_features_have_no_current_or_future_target(self):
        periods, counts, eligible = fixture()
        original = aa.prepare_features(periods, counts, eligible)
        i = 70
        modified = counts.copy()
        modified[i:] = [x + 10000 for x in modified[i:]]
        other = aa.prepare_features(periods, modified, eligible)
        k = original.periods.index(periods[i])
        np.testing.assert_array_equal(original.X[:k+1], other.X[:k+1])
        self.assertNotEqual(original.y[k], other.y[k])

    def test_split_chronology(self):
        data = aa.prepare_features(*fixture())
        split = aa.split_dataset(data)
        self.assertLess(max(split.train.periods), min(split.test.periods))
        self.assertEqual(min(split.test.periods), aa.TEST_START)
        self.assertEqual(max(split.test.periods), date(2025,9,1))
        with self.assertRaises(ValueError):
            aa.split_dataset(data, aa.TEST_START, aa.TEST_START, aa.TEST_END)

    def test_train_only_scaling_and_baselines(self):
        split = aa.split_dataset(aa.prepare_features(*fixture()))
        model, predictions = aa.fit_predict(split)
        np.testing.assert_allclose(model.named_steps['standardscaler'].mean_, split.train.X.mean(axis=0))
        np.testing.assert_array_equal(predictions[aa.MODEL_NAMES[0]], split.test.X[:, 0])
        np.testing.assert_array_equal(predictions[aa.MODEL_NAMES[1]], split.test.X[:, 4])
        for values in predictions.values():
            self.assertEqual(values.shape, split.test.y.shape)
            self.assertTrue(np.isfinite(values).all())
            self.assertTrue((values >= 0).all())

    def test_fit_unchanged_when_test_targets_change(self):
        split = aa.split_dataset(aa.prepare_features(*fixture()))
        model, _ = aa.fit_predict(split)
        alternate = aa.DatasetSplit(split.train, aa.ModelDataset(split.test.periods, split.test.X + 1000, split.test.y + 1000))
        other, _ = aa.fit_predict(alternate)
        np.testing.assert_allclose(model.named_steps['ridge'].coef_, other.named_steps['ridge'].coef_)
        np.testing.assert_allclose(model.named_steps['standardscaler'].mean_, other.named_steps['standardscaler'].mean_)

    def test_metrics_known_values(self):
        metrics = aa.evaluate_predictions([1, 2, 3], {'perfect': [1, 2, 3], 'off': [2, 2, 2]})
        self.assertEqual(metrics[0]['mae'], 0)
        self.assertEqual(metrics[0]['rmse'], 0)
        self.assertEqual(metrics[0]['r2'], 1)
        self.assertAlmostEqual(metrics[1]['mae'], 2/3)
        self.assertAlmostEqual(metrics[1]['rmse'], np.sqrt(2/3))
        self.assertAlmostEqual(metrics[1]['r2'], 0)
        self.assertIsNone(aa.evaluate_predictions([3,3], {'constant':[3,3]})[0]['r2'])
        with self.assertRaises(ValueError):
            aa.evaluate_predictions([1,2,3], {'invalid':[1,2]})


if __name__ == '__main__':
    unittest.main()
