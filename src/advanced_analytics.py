"""Calendar-aware one-step-ahead forecasting of catalog earthquake counts.

Only the small monthly calendar is loaded. Missing and boundary months are
never imputed. The model does not forecast individual earthquakes or hazards.
"""
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from numbers import Integral

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

LAG_WINDOWS = (1, 2, 3, 6, 12)
ROLLING_WINDOWS = (3, 6, 12)
FEATURE_COLUMNS = (
    *(f"lag_{n}" for n in LAG_WINDOWS),
    *(f"rolling_mean_{n}" for n in ROLLING_WINDOWS),
    "month_sin", "month_cos",
)
TRAIN_END = date(2022, 12, 31)
TEST_START = date(2023, 1, 1)
TEST_END = date(2025, 9, 30)
RIDGE_ALPHA = 1.0
MODEL_NAMES = ("Naive (lag 1)", "Seasonal naive (lag 12)", "Ridge Regression")


@dataclass(frozen=True)
class ModelDataset:
    periods: tuple[date, ...]
    X: np.ndarray
    y: np.ndarray


@dataclass(frozen=True)
class DatasetSplit:
    train: ModelDataset
    test: ModelDataset


def month_index(value):
    if type(value) is not date or value.day != 1:
        raise ValueError("Calendar periods must be native dates on the first day of a month.")
    return value.year * 12 + value.month


def prepare_features(periods, counts, eligible):
    """Return samples having an eligible target and 12 consecutive eligible lags.

    Inputs must describe the full, ordered monthly calendar, including gaps.
    Counts for ineligible months are deliberately ignored.
    """
    periods, counts, eligible = tuple(periods), tuple(counts), tuple(eligible)
    if not periods or not len(periods) == len(counts) == len(eligible):
        raise ValueError("Calendar inputs must be nonempty and have equal lengths.")
    indices = [month_index(p) for p in periods]
    if any(b - a != 1 for a, b in zip(indices, indices[1:])):
        raise ValueError("Calendar must be ordered, unique and consecutive.")
    target = np.full(len(periods), np.nan, dtype=np.float64)
    for i, (count, flag) in enumerate(zip(counts, eligible)):
        if not isinstance(flag, (bool, np.bool_)):
            raise ValueError("Eligibility must be a non-null Boolean.")
        if flag:
            if isinstance(count, (bool, np.bool_)) or not isinstance(count, Integral) or count < 0:
                raise ValueError("Eligible counts must be nonnegative integers.")
            target[i] = count
    rows, selected, targets = [], [], []
    for i in range(12, len(periods)):
        history = target[i - 12:i]
        if not np.isfinite(target[i]) or not np.isfinite(history).all():
            continue
        angle = 2 * np.pi * (periods[i].month - 1) / 12
        rows.append([*(target[i - n] for n in LAG_WINDOWS),
                     *(history[-n:].mean() for n in ROLLING_WINDOWS),
                     np.sin(angle), np.cos(angle)])
        selected.append(periods[i])
        targets.append(target[i])
    return ModelDataset(tuple(selected), np.asarray(rows, dtype=np.float64).reshape(-1, len(FEATURE_COLUMNS)),
                        np.asarray(targets, dtype=np.float64))


def read_calendar(path):
    """Read only five columns from the small processed calendar using Polars."""
    import polars as pl
    frame = pl.read_parquet(Path(path), columns=["Period", "File Present", "Boundary Period", "Comparison Eligible", "Earthquake Records"]).sort("Period")
    for row in frame.iter_rows(named=True):
        flags = (row["File Present"], row["Boundary Period"], row["Comparison Eligible"])
        if not all(type(flag) is bool for flag in flags):
            raise ValueError("Missing or invalid calendar coverage flag.")
        present, boundary, eligible = flags
        if eligible and (not present or boundary):
            raise ValueError("Comparison-eligible period cannot be missing or a boundary.")
    return prepare_features(frame["Period"].to_list(), frame["Earthquake Records"].to_list(), frame["Comparison Eligible"].to_list())


def split_dataset(dataset, train_end=TRAIN_END, test_start=TEST_START, test_end=TEST_END):
    """Split by target date; preserve chronology and never shuffle."""
    if not all(type(d) is date for d in (train_end, test_start, test_end)) or not train_end < test_start <= test_end:
        raise ValueError("Invalid chronological split boundaries.")
    if dataset.X.shape != (len(dataset.periods), len(FEATURE_COLUMNS)) or dataset.y.shape != (len(dataset.periods),):
        raise ValueError("Invalid model dataset dimensions.")
    if not np.isfinite(dataset.X).all() or not np.isfinite(dataset.y).all() or (dataset.y < 0).any():
        raise ValueError("Model dataset must contain finite features and nonnegative targets.")
    indices = [month_index(p) for p in dataset.periods]
    if any(a >= b for a, b in zip(indices, indices[1:])):
        raise ValueError("Model periods must be unique and chronological.")
    def select(mask):
        idx = np.flatnonzero(mask)
        return ModelDataset(tuple(dataset.periods[i] for i in idx), dataset.X[idx].copy(), dataset.y[idx].copy())
    train = select([p <= train_end for p in dataset.periods])
    test = select([test_start <= p <= test_end for p in dataset.periods])
    if min(len(train.periods), len(test.periods)) < 2:
        raise ValueError("At least two samples in each split are required.")
    return DatasetSplit(train, test)


def make_ridge_model():
    """Fixed, predeclared alpha; preprocessing is fitted only on training data."""
    return make_pipeline(StandardScaler(), Ridge(alpha=RIDGE_ALPHA))


def fit_predict(split):
    """Fit once on train; test features may use observed previous test months."""
    model = make_ridge_model()
    model.fit(split.train.X, split.train.y)
    predictions = {
        MODEL_NAMES[0]: split.test.X[:, FEATURE_COLUMNS.index("lag_1")].copy(),
        MODEL_NAMES[1]: split.test.X[:, FEATURE_COLUMNS.index("lag_12")].copy(),
        MODEL_NAMES[2]: np.maximum(model.predict(split.test.X), 0.0),
    }
    return model, predictions


def evaluate_predictions(actual, predictions):
    """Evaluate each model on exactly the same held-out months."""
    actual = np.asarray(actual, dtype=np.float64)
    if actual.ndim != 1 or actual.size < 2 or not np.isfinite(actual).all() or (actual < 0).any():
        raise ValueError("Invalid actual count vector.")
    results = []
    for name, values in predictions.items():
        values = np.asarray(values, dtype=np.float64)
        if values.shape != actual.shape or not np.isfinite(values).all() or (values < 0).any():
            raise ValueError(f"Invalid predictions for {name}.")
        results.append({"model": name, "samples": int(actual.size),
                        "mae": float(mean_absolute_error(actual, values)),
                        "rmse": float(np.sqrt(mean_squared_error(actual, values))),
                        "r2": float(r2_score(actual, values)) if np.ptp(actual) > 0 else None})
    return results
