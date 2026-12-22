"""Shared regression references and test utilities."""

from pathlib import Path
from datetime import date
from dataclasses import replace

import csv
import io
import math
import hashlib

import polars as pl

from src import queries, utils, cache

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"

DATASET_PATHS = {
    "earthquake_events":
        PROCESSED_DIR / "earthquake_features.parquet",

    "temporal_calendar":
        PROCESSED_DIR / "temporal_calendar.parquet",

    "iqr_thresholds":
        PROCESSED_DIR / "iqr_thresholds.parquet",
}

QueryEngine = queries.QueryEngine
QueryFilters = queries.QueryFilters
DEFAULT_FILTERS = queries.DEFAULT_FILTERS

FILTERS_2020 = QueryFilters(
    event_scope="Earthquake",
    start_date=date(2020, 1, 1),
    end_date=date(2020, 12, 31),
)

SHALLOW_M4_2020 = replace(
    FILTERS_2020,
    min_magnitude=4,
    min_depth=0,
    max_depth=70,
)

UNKNOWN_REGION = "__abd_nonexistent_region_test__"
EMPTY_SEARCH = "__abd_no_matching_record_test__"

GETTERS = {
    "metadata_options":
        cache.get_cached_metadata,

    "kpi_temporal":
        cache.get_cached_kpi_temporal,

    "distribution_quality":
        cache.get_cached_distribution_quality,

    "spatial":
        cache.get_cached_spatial,

    "explorer":
        cache.get_cached_explorer,
}


def open_engine():

    return QueryEngine.from_parquet(
        PROCESSED_DIR,
        memory_limit=cache.DUCKDB_MEMORY_LIMIT,
        threads=cache.DUCKDB_THREADS,
    )


def file_sha256(path):

    digest = hashlib.sha256()

    with Path(path).open("rb") as file:

        while chunk := file.read(1024 * 1024):

            digest.update(chunk)

    return digest.hexdigest()


def independent_population(
    start_date=None,
    end_date=None,
    shallow=False,
):

    frame = pl.scan_parquet(
        DATASET_PATHS["earthquake_events"]
    ).filter(
        pl.col("type") == "earthquake"
    )

    if start_date is not None:

        frame = frame.filter(
            pl.col("event_date") >= start_date
        )

    if end_date is not None:

        frame = frame.filter(
            pl.col("event_date") <= end_date
        )

    if shallow:

        frame = frame.filter(
            pl.col("mag").is_finite()
            & (pl.col("mag") >= 4)
            & pl.col("depth").is_finite()
            & (pl.col("depth") >= 0)
            & (pl.col("depth") <= 70)
        )

    return frame.select(
        pl.len()
    ).collect().item()


def numbers_equal(a, b):

    if a is None or b is None:
        return a is None and b is None

    if a == b:
        return True

    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)

    return math.isclose(
        a,
        b,
        rel_tol=1e-9,
        abs_tol=1e-9,
    )


def equivalent(a, b):

    if type(a) is not type(b):
        return False

    if isinstance(a, pl.DataFrame):

        if a.shape != b.shape or a.schema != b.schema:
            return False

        for column, dtype in a.schema.items():

            if dtype in (pl.Float32, pl.Float64):

                if not all(
                    numbers_equal(left, right)
                    for left, right in zip(
                        a[column].to_list(),
                        b[column].to_list(),
                    )
                ):
                    return False

            elif not a[column].equals(b[column]):
                return False

        return True

    if isinstance(a, dict):

        return a.keys() == b.keys() and all(
            equivalent(a[key], b[key])
            for key in a
        )

    if isinstance(a, (tuple, list)):

        return len(a) == len(b) and all(
            equivalent(left, right)
            for left, right in zip(a, b)
        )

    if isinstance(a, float):
        return numbers_equal(a, b)

    return a == b


def miss_counts():

    return cache.get_cache_info()["miss_counts"]


def parse_csv_bytes(payload):

    reader = csv.DictReader(
        io.StringIO(
            payload.decode("utf-8-sig"),
            newline="",
        )
    )

    return tuple(reader.fieldnames or ()), list(reader)

BASELINE = {'available_months': 272,
 'average_magnitude': 1.71964062,
 'boundary_months': 2,
 'calendar_months': 298,
 'earthquake_2020': 191407,
 'earthquake_events': 2802491,
 'eligible_magnitude_records': 2766477,
 'eligible_months': 270,
 'explorer_total_pages': 28025,
 'fact_columns': 50,
 'iqr_references': 6,
 'ma_12m_valid': 248,
 'ma_3m_valid': 266,
 'ma_6m_valid': 260,
 'maximum_magnitude': 9.1,
 'missing_earthquake_magnitude': 35620,
 'missing_months': 26,
 'occupied_earthquake_grids': 4622,
 'other_events': 62399,
 'reference_any_outliers': 573185,
 'region_options': 731,
 'sentinel_candidates': 394,
 'shallow_m4_2020': 9251,
 'total_events': 2864890,
 'yearly_records': 25}

PHASE2_SIGNATURES = {'app.py': 'b0d67f22b46af97e08b167feed57489468684797a3ffaaf40f3b58080b35e00f',
 'data/processed/earthquake_features.parquet': '573c14ef7fde454dcf3ca2e1c380f0f8efccab9dce50d64bba9b43bb01c5a6ab',
 'data/processed/iqr_thresholds.parquet': '119648354dc7e32acfdba37551f5f5e6fbcefb7cccefe41cd7ff1f4e1fe5da69',
 'data/processed/metadata.json': 'd586cc3492a5137b0f03e274c77b933f43c8728633fcaf027b7024ee6e6d0294',
 'data/processed/temporal_calendar.parquet': '3d29316fa45548bc9cff4d13fa8c4abd607f085658da3af1434fe251e1467a9c',
 'src/cache.py': 'b0fcf35d1eee4c485c9f2e5dbd8a183242e38b6524f4395855ba634578665127',
 'src/queries.py': '8003056b5488577ccb517f71e37f50fdfb14e4467b457d03a5710b7ed05502e4',
 'src/utils.py': '357cf15309c08e0702349a1c406ab1c2f48e44e92e86ed356a537bfa1ef40b41'}

EXPECTED_DIMENSIONS = {'earthquake_events': (2864890, 50),
 'iqr_thresholds': (6, 9),
 'temporal_calendar': (298, 14)}

EXPECTED_DATASET_BYTES = {'earthquake_events': 138711941,
 'iqr_thresholds': 3465,
 'temporal_calendar': 14396}

PHASE2_FINGERPRINTS = {'backend': 'f37a84c1f4e7db371c5073572bd9a154322df6879329e6c676cff3db708220dc',
 'combined': 'a81396db7a1b00b2c88186332c4023494a27f6a2b05b84153a11b307f6406edf',
 'dataset': '61d48bad691b2807563aa53070f6fd46945b5e51a4edf82640fa66b8efa6d84b'}

EXPECTED_CACHE_POLICIES = {'csv_export': {'enabled': False, 'max_entries': None, 'ttl': None},
 'distribution_quality': {'enabled': True, 'max_entries': 32, 'ttl': 900},
 'explorer': {'enabled': True, 'max_entries': 32, 'ttl': 300},
 'full_fact_dataset': {'enabled': False, 'max_entries': None, 'ttl': None},
 'kpi_temporal': {'enabled': True, 'max_entries': 32, 'ttl': 900},
 'metadata_options': {'enabled': True, 'max_entries': 8, 'ttl': 3600},
 'spatial': {'enabled': True, 'max_entries': 16, 'ttl': 600}}

EXPECTED_KPI_VALUES = ['2,802,491', '1.72', '9.1', '-4.70%']


# Current local regression contract (backend v1.1.0).
# Phase 2 historical signatures above remain unchanged.
EXPECTED_SIGNATURES = {
    name: value for name, value in PHASE2_SIGNATURES.items()
    if name.startswith("data/processed/")
}

# Approved source content: normalize only CRLF to LF for Git portability.
EXPECTED_BACKEND_SOURCE_SHA256 = {
    'src/cache.py': 'be07cc8186988e370d4e81ef1da58999c4503566be8a9ae01600d128b9591873',
    'src/data_source.py': '15a7e81dfd9e8e955e12f228bc3514518c60ad6273d1a4466cb93c00aed9509c',
    'src/runtime_config.py': 'f14fdfdb5d9ddc78a4540e3ba3e55515d182ca273d35bf7250002809e8e395b4',
    'src/queries.py': '24b5f358d48ddfe13b57a35defacbfb2ea645cabf3e46e77dff1fdf249af5200',
    'src/utils.py': 'd208716d2e695e70d4f3d8b3ff34877ecaf57ee5792176b2e603af39bc88a64b',
}

EXPECTED_DATASET_FINGERPRINT = PHASE2_FINGERPRINTS["dataset"]
