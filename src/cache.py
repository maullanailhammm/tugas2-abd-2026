"""
Reusable analytical caching backend.

Project: Global Earthquake Analytics Dashboard
Module: src.cache
Version: 1.1.0

Uses bounded Streamlit data caching with DuckDB
queries and Polars transformations.

Dataset and backend files must remain immutable
while this module is active.

Restart the application after controlled changes.

Only the public interfaces listed in __all__ are
intended for dashboard integration.
"""

from pathlib import Path
from datetime import date, datetime
from dataclasses import asdict, fields
from contextlib import contextmanager, nullcontext
from importlib import metadata as package_metadata
from decimal import Decimal
from threading import Lock
from copy import deepcopy

import hashlib
import json
import math
import pickle
import platform

import duckdb
import polars as pl
import streamlit as st

from . import queries as query_module
from . import utils as utils_module
from . import data_source as data_source_module
from . import runtime_config


__version__ = "1.1.0"

CACHE_IMPLEMENTATION_VERSION = __version__

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PROCESSED_DIR = (
    PROJECT_ROOT / "data" / "processed"
)

CACHE_MODULE_PATH = Path(__file__).resolve()

FACT_PARQUET_PATH = (
    PROCESSED_DIR / "earthquake_features.parquet"
)

CALENDAR_PARQUET_PATH = (
    PROCESSED_DIR / "temporal_calendar.parquet"
)

IQR_PARQUET_PATH = (
    PROCESSED_DIR / "iqr_thresholds.parquet"
)

METADATA_PATH = (
    PROCESSED_DIR / "metadata.json"
)

QUERY_MODULE_PATH = (
    PROJECT_ROOT / "src" / "queries.py"
)

UTILS_MODULE_PATH = (
    PROJECT_ROOT / "src" / "utils.py"
)

DATASET_PATHS = {

    "earthquake_events":
        FACT_PARQUET_PATH,

    "temporal_calendar":
        CALENDAR_PARQUET_PATH,

    "iqr_thresholds":
        IQR_PARQUET_PATH,
}

FINGERPRINT_DATA_PATHS = (
    *DATASET_PATHS.values(),
    METADATA_PATH,
)

FINGERPRINT_BACKEND_PATHS = (

    QUERY_MODULE_PATH,

    UTILS_MODULE_PATH,

    CACHE_MODULE_PATH,

    Path(data_source_module.__file__).resolve(),

    Path(runtime_config.__file__).resolve(),
)

QueryEngine = query_module.QueryEngine

QueryFilters = query_module.QueryFilters

DATA_SOURCE = data_source_module.resolve_data_source()

DEFAULT_FILTERS = query_module.DEFAULT_FILTERS

DEFAULT_EXCLUDE_SENTINEL = (
    query_module.DEFAULT_EXCLUDE_SENTINEL
)

RUNTIME_PROFILE = runtime_config.resolve_profile()

DUCKDB_MEMORY_LIMIT = RUNTIME_PROFILE.memory_limit
DUCKDB_THREADS = RUNTIME_PROFILE.threads
QUERY_GATE = Lock()

__all__ = [

    "get_cached_metadata",

    "get_cached_kpi_temporal",

    "get_cached_distribution_quality",

    "get_cached_spatial",

    "get_cached_explorer",

    "get_uncached_group",

    "get_uncached_csv_export",

    "get_cache_info",

    "clear_cache",
]


# ====================================================================
# Cache Configuration
# ====================================================================

CACHE_POLICIES = {'metadata_options': {'enabled': True, 'ttl': 3600, 'max_entries': 8}, 'kpi_temporal': {'enabled': True, 'ttl': 900, 'max_entries': 32}, 'distribution_quality': {'enabled': True, 'ttl': 900, 'max_entries': 32}, 'spatial': {'enabled': True, 'ttl': 600, 'max_entries': 16}, 'explorer': {'enabled': True, 'ttl': 300, 'max_entries': 32}, 'csv_export': {'enabled': False, 'ttl': None, 'max_entries': None}, 'full_fact_dataset': {'enabled': False, 'ttl': None, 'max_entries': None}}


CACHE_POLICIES = runtime_config.apply_cache_capacity(CACHE_POLICIES, RUNTIME_PROFILE)

CACHE_KEY_SCHEMA_VERSION = '1.0.0'


CACHE_RESULT_MAX_BYTES = RUNTIME_PROFILE.max_payload_bytes


CACHE_GROUP_ROW_LIMITS = {'metadata_options': 1000, 'kpi_temporal': 298, 'distribution_quality': 5000, 'spatial': 16200, 'explorer': 500}


CACHE_GROUP_DEFAULTS = {'metadata_options': {}, 'kpi_temporal': {'exclude_sentinel': DEFAULT_EXCLUDE_SENTINEL, 'windows': (3, 6, 12)}, 'distribution_quality': {'exclude_sentinel': DEFAULT_EXCLUDE_SENTINEL, 'limit': 5000}, 'spatial': {'exclude_sentinel': DEFAULT_EXCLUDE_SENTINEL, 'top_n': 10, 'limit': 5000}, 'explorer': {'search': None, 'page': 1, 'page_size': 100, 'sort_by': 'time', 'sort_direction': 'desc'}}


FILTER_FIELDS = tuple((field.name for field in fields(QueryFilters)))


CATEGORY_FILTER_FIELDS = ('region_labels', 'event_types', 'magnitude_types')


DATE_FILTER_FIELDS = ('start_date', 'end_date')


NUMERIC_FILTER_FIELDS = ('min_magnitude', 'max_magnitude', 'min_depth', 'max_depth')


EXPECTED_FILTER_FIELDS = ('event_scope', *DATE_FILTER_FIELDS, *CATEGORY_FILTER_FIELDS, *NUMERIC_FILTER_FIELDS)


# ========================================================
# Production Cache State
# ========================================================

if set(FILTER_FIELDS) != set(EXPECTED_FILTER_FIELDS):

    raise RuntimeError(
        "QueryFilters schema changed."
    )

CACHE_MISS_COUNTS = {

    group: 0

    for group in CACHE_GROUP_ROW_LIMITS
}

CACHE_GROUPS = {}

CACHE_COUNTER_LOCK = Lock()


# ====================================================================
# Canonical Filter Serialization
# ====================================================================

def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def sha256_text(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def canonical_number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('Expected finite int or float, not bool.')
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def normalize_filters(filters=None):
    if filters is None:
        filters = DEFAULT_FILTERS
    if not isinstance(filters, QueryFilters):
        raise TypeError('filters must be QueryFilters or None.')
    query_module.validate_filters(filters)
    values = asdict(filters)
    for name in CATEGORY_FILTER_FIELDS:
        value = values[name]
        if value is not None:
            if type(value) is not tuple or not value or (not all((isinstance(item, str) for item in value))):
                raise ValueError(f'Invalid category selection: {name}')
            values[name] = tuple(sorted(set(value)))
    for name in DATE_FILTER_FIELDS:
        if values[name] is not None and type(values[name]) is not date:
            raise ValueError(f'Expected date, not datetime: {name}')
    for name in NUMERIC_FILTER_FIELDS:
        if values[name] is not None:
            values[name] = canonical_number(values[name])
    normalized = QueryFilters(**values)
    query_module.validate_filters(normalized)
    return normalized


def serialize_filters(filters=None):
    values = asdict(normalize_filters(filters))
    for name in DATE_FILTER_FIELDS:
        if values[name] is not None:
            values[name] = values[name].isoformat()
    return canonical_json(values)


def deserialize_filters(payload):
    values = json.loads(payload)
    if not isinstance(values, dict) or set(values) != set(FILTER_FIELDS):
        raise ValueError('Invalid serialized filter schema.')
    for name in DATE_FILTER_FIELDS:
        value = values[name]
        if value is not None:
            if type(value) is not str:
                raise ValueError(f'Expected ISO date string: {name}')
            values[name] = date.fromisoformat(value)
            if values[name].isoformat() != value:
                raise ValueError(f'Noncanonical ISO date: {name}')
    for name in CATEGORY_FILTER_FIELDS:
        value = values[name]
        if value is not None:
            if type(value) is not list:
                raise ValueError(f'Expected category list: {name}')
            values[name] = tuple(value)
    result = normalize_filters(QueryFilters(**values))
    if serialize_filters(result) != payload:
        raise ValueError('Filter payload must be canonical JSON.')
    return result


# ====================================================================
# Dataset and Backend Fingerprints
# ====================================================================

def calculate_file_sha256(path):
    checksum = hashlib.sha256()
    with Path(path).open('rb') as file:
        while (chunk := file.read(1024 * 1024)):
            checksum.update(chunk)
    return checksum.hexdigest()


def file_stat_token(path):
    stat = Path(path).stat()
    return (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_dev, stat.st_ino)


def hash_file_group(paths, root):
    root = Path(root).resolve()
    paths = tuple((Path(path).resolve() for path in paths))
    if not paths or len(set(paths)) != len(paths):
        raise ValueError('File group must be nonempty and unique.')
    before = {path: file_stat_token(path) for path in paths}
    manifest = {path.relative_to(root).as_posix(): calculate_file_sha256(path) for path in paths}
    after = {path: file_stat_token(path) for path in paths}
    if before != after:
        raise RuntimeError('Files changed while building fingerprint. Refresh after writes finish.')
    return manifest


def runtime_identity():
    packages = ('duckdb', 'polars', 'pyarrow', 'streamlit', 'numpy')
    return {'python': platform.python_version(), **{name: package_metadata.version(name) for name in packages}, 'runtime_profile': RUNTIME_PROFILE.diagnostics()}


def fingerprint_from_manifests(data_manifest, backend_manifest, runtime):
    dataset_fingerprint = sha256_text(canonical_json(data_manifest))
    backend_fingerprint = sha256_text(canonical_json({'files': backend_manifest, 'runtime': runtime}))
    combined_fingerprint = sha256_text(canonical_json({'dataset': dataset_fingerprint, 'backend': backend_fingerprint}))
    return {'dataset': dataset_fingerprint, 'backend': backend_fingerprint, 'combined': combined_fingerprint}


def build_fingerprint_snapshot(data_paths, backend_paths, root, runtime):
    all_paths = tuple(data_paths) + tuple(backend_paths)
    before = {Path(path): file_stat_token(path) for path in all_paths}
    data_manifest = hash_file_group(data_paths, root)
    backend_manifest = hash_file_group(backend_paths, root)
    after = {Path(path): file_stat_token(path) for path in all_paths}
    if before != after:
        raise RuntimeError('Dataset/backend changed during snapshot.')
    fingerprints = fingerprint_from_manifests(data_manifest, backend_manifest, runtime)
    return {'data_manifest': data_manifest, 'backend_manifest': backend_manifest, 'runtime': dict(runtime), 'fingerprints': fingerprints, 'stat_tokens': {str(Path(path).resolve()): token for path, token in before.items()}}


def snapshot_stats_unchanged(snapshot):
    if "stat_tokens" not in snapshot:
        return (
            snapshot.get("source_identity")
            == DATA_SOURCE.identity()
        )

    try:
        return all((file_stat_token(path) == token for path, token in snapshot['stat_tokens'].items()))
    except OSError:
        return False


# ========================================================
# Initialize Dataset and Backend Identity
# ========================================================

def initialize_cache_snapshot():

    if Path(query_module.__file__).resolve() != (
        QUERY_MODULE_PATH.resolve()
    ):

        raise RuntimeError(
            "Unexpected query module path."
        )

    if Path(utils_module.__file__).resolve() != (
        UTILS_MODULE_PATH.resolve()
    ):

        raise RuntimeError(
            "Unexpected transformation module path."
        )

    if DATA_SOURCE.is_remote:
        metadata_bytes = DATA_SOURCE.read_small_artifact_bytes(
            "metadata.json"
        )

        try:
            metadata = json.loads(metadata_bytes)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                "Pinned dataset metadata is not valid JSON."
            ) from exc

        data_manifest = {
            "source": DATA_SOURCE.identity(),
            "metadata.json": hashlib.sha256(
                metadata_bytes
            ).hexdigest(),
        }

        for filename in (
            path.name for path in DATASET_PATHS.values()
        ):
            expected_file = metadata.get(
                "files",
                {},
            ).get(filename)
            if not isinstance(expected_file, dict):
                raise RuntimeError(
                    f"Pinned dataset metadata is missing {filename}."
                )

            expected_hash = expected_file.get("sha256")
            expected_size = expected_file.get("size_bytes")
            if (
                not isinstance(expected_hash, str)
                or len(expected_hash) != 64
                or any(
                    character not in "0123456789abcdef"
                    for character in expected_hash.lower()
                )
                or type(expected_size) is not int
                or expected_size <= 0
            ):
                raise RuntimeError(
                    f"Invalid metadata entry for {filename}."
                )

            data_manifest[
                DATA_SOURCE.artifact_uri(filename)
            ] = expected_hash.lower()

        backend_manifest = hash_file_group(
            FINGERPRINT_BACKEND_PATHS,
            PROJECT_ROOT,
        )
        runtime = runtime_identity()
        fingerprints = fingerprint_from_manifests(
            data_manifest,
            backend_manifest,
            runtime,
        )
        snapshot = {
            "data_manifest": data_manifest,
            "backend_manifest": backend_manifest,
            "runtime": runtime,
            "fingerprints": fingerprints,
            "source_identity": DATA_SOURCE.identity(),
        }
    else:
        snapshot = build_fingerprint_snapshot(
            FINGERPRINT_DATA_PATHS,
            FINGERPRINT_BACKEND_PATHS,
            PROJECT_ROOT,
            runtime_identity(),
        )

        metadata_bytes = METADATA_PATH.read_bytes()
        metadata = json.loads(metadata_bytes)

    if metadata.get("metadata_version") != "1.0.0":

        raise RuntimeError(
            "Unsupported processed metadata version."
        )

    if not DATA_SOURCE.is_remote:
        for path in DATASET_PATHS.values():
            relative_name = path.relative_to(
                PROJECT_ROOT
            ).as_posix()
            actual_hash = snapshot["data_manifest"][
                relative_name
            ]
            expected_file = metadata["files"][path.name]

            if actual_hash != expected_file["sha256"]:
                raise RuntimeError(
                    f"Dataset hash mismatch: {path.name}"
                )

            actual_size = snapshot["stat_tokens"][
                str(path.resolve())
            ][0]
            if actual_size != expected_file["size_bytes"]:
                raise RuntimeError(
                    f"Dataset size mismatch: {path.name}"
                )

    if not snapshot_stats_unchanged(snapshot):

        raise RuntimeError(
            "Files changed during cache initialization."
        )

    return snapshot


ACTIVE_CACHE_SNAPSHOT = (
    initialize_cache_snapshot()
)

ACTIVE_CACHE_FINGERPRINT = (

    ACTIVE_CACHE_SNAPSHOT[
        "fingerprints"
    ]["combined"]
)


# ====================================================================
# Canonical Cache Keys
# ====================================================================

def normalize_query_option(value):
    if value is None or type(value) in (str, bool):
        return value
    if type(value) in (int, float):
        return canonical_number(value)
    if type(value) in (tuple, list):
        return [normalize_query_option(item) for item in value]
    if type(value) is dict:
        if not all((type(key) is str for key in value)):
            raise ValueError('Option keys must be strings.')
        return {key: normalize_query_option(item) for key, item in value.items()}
    raise TypeError('Unsupported option type. Use explicit JSON-compatible values.')


def build_cache_key(operation, filters=None, *, fingerprint, options):
    if type(operation) is not str or not operation or operation != operation.strip():
        raise ValueError('Expected nonempty canonical operation name.')
    if type(fingerprint) is not str or len(fingerprint) != 64 or any((character not in '0123456789abcdef' for character in fingerprint)):
        raise ValueError('Expected SHA-256 fingerprint.')
    if type(options) is not dict:
        raise TypeError('Supply explicit options dict, even if empty.')
    payload = {'schema_version': CACHE_KEY_SCHEMA_VERSION, 'operation': operation, 'fingerprint': fingerprint, 'filters': json.loads(serialize_filters(filters)), 'options': normalize_query_option(options)}
    return canonical_json(payload)


def parse_cache_key(key):
    value = json.loads(key)
    expected_fields = {'schema_version', 'operation', 'fingerprint', 'filters', 'options'}
    if not isinstance(value, dict) or set(value) != expected_fields or value['schema_version'] != CACHE_KEY_SCHEMA_VERSION:
        raise ValueError('Unsupported key schema.')
    filters = deserialize_filters(canonical_json(value['filters']))
    rebuilt = build_cache_key(value['operation'], filters, fingerprint=value['fingerprint'], options=value['options'])
    if rebuilt != key:
        raise ValueError('Noncanonical cache key.')
    return {**value, 'filters': filters}


def cache_key_digest(key):
    return sha256_text(key)


# ====================================================================
# DuckDB Resource Management
# ====================================================================

def open_query_engine():
    return QueryEngine.from_data_source(
        DATA_SOURCE,
        memory_limit=DUCKDB_MEMORY_LIMIT,
        threads=DUCKDB_THREADS,
    )


@contextmanager
def managed_query_engine():
    if not snapshot_stats_unchanged(ACTIVE_CACHE_SNAPSHOT):
        raise RuntimeError('Cache snapshot changed. Verify and refresh before querying.')
    with (QUERY_GATE if RUNTIME_PROFILE.serialize_queries else nullcontext()):
        if not snapshot_stats_unchanged(ACTIVE_CACHE_SNAPSHOT):
            raise RuntimeError('Cache snapshot changed while waiting for query.')
        with open_query_engine() as engine:
            yield engine


def execute_uncached(operation, filters=None):
    """
    Execute a bounded analytical operation using an
    independent DuckDB connection.

    This function does not implement result caching.
    """
    if not callable(operation):
        raise TypeError('operation must be callable.')
    normalized = normalize_filters(filters)
    with managed_query_engine() as engine:
        result = operation(engine, normalized)
        if isinstance(result, (QueryEngine, pl.LazyFrame, duckdb.DuckDBPyRelation, duckdb.DuckDBPyConnection)):
            raise TypeError('Return materialized bounded data, not a live resource.')
    return result


# ====================================================================
# Cache Validation and Execution
# ====================================================================

def validate_cache_integer(value, name, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{name} must be an integer between {minimum} and {maximum}.')
    return value


def validate_group_options(group, options):
    if group not in CACHE_GROUP_DEFAULTS:
        raise ValueError(f'Unsupported cache group: {group}')
    if type(options) is not dict:
        raise TypeError('Query options must be a dictionary.')
    defaults = CACHE_GROUP_DEFAULTS[group]
    unknown = set(options) - set(defaults)
    if unknown:
        raise ValueError(f'Unsupported options: {sorted(unknown)}')
    effective = {**defaults, **options}
    if 'exclude_sentinel' in effective:
        if type(effective['exclude_sentinel']) is not bool:
            raise TypeError('exclude_sentinel must be boolean.')
    if group == 'kpi_temporal':
        windows = effective['windows']
        utils_module.validate_moving_average_windows(windows)
        effective['windows'] = list(windows)
    if group in ('distribution_quality', 'spatial'):
        validate_cache_integer(effective['limit'], 'Sample limit', 1, 5000)
    if group == 'spatial':
        validate_cache_integer(effective['top_n'], 'Top N', 1, 100)
    if group == 'explorer':
        validate_cache_integer(effective['page'], 'Page', 1, 10000000)
        validate_cache_integer(effective['page_size'], 'Page size', 1, 500)
        search = effective['search']
        if search is not None:
            if type(search) is not str:
                raise TypeError('Search must be a string or None.')
            search = search.strip()
            if len(search) > 200:
                raise ValueError('Search exceeds 200 characters.')
            effective['search'] = search or None
        query_module.build_explorer_order(sort_by=effective['sort_by'], sort_direction=effective['sort_direction'])
        effective['sort_direction'] = effective['sort_direction'].lower()
    return effective


def validate_cache_payload(value, group):
    row_limit = CACHE_GROUP_ROW_LIMITS[group]

    def inspect_value(item):
        if isinstance(item, pl.DataFrame):
            if item.height > row_limit:
                raise ValueError(f'{group}: DataFrame exceeds {row_limit:,} rows.')
            if item.estimated_size() > CACHE_RESULT_MAX_BYTES:
                raise ValueError('DataFrame exceeds cache size limit.')
            return
        if isinstance(item, dict):
            for key, child in item.items():
                if type(key) is not str:
                    raise TypeError('Result dictionary keys must be strings.')
                inspect_value(child)
            return
        if isinstance(item, (list, tuple)):
            if len(item) > row_limit:
                raise ValueError('Result sequence exceeds row limit.')
            for child in item:
                inspect_value(child)
            return
        if item is None or isinstance(item, (str, bool, int, float, Decimal, date, datetime)):
            return
        raise TypeError(f'Unsupported cached result type: {type(item).__name__}')
    inspect_value(value)
    serialized = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    if len(serialized) > CACHE_RESULT_MAX_BYTES:
        raise ValueError(f'Serialized payload exceeds {CACHE_RESULT_MAX_BYTES // 1024**2} MiB per cache entry.')
    return len(serialized)


def ensure_active_cache_snapshot():
    if not snapshot_stats_unchanged(ACTIVE_CACHE_SNAPSHOT):
        raise RuntimeError(
            "Dataset or backend files changed, including source "
            "configuration. Revalidate the source and restart "
            "the application."
        )
    if (
        ACTIVE_CACHE_SNAPSHOT.get("source_identity")
        != DATA_SOURCE.identity()
        and "source_identity" in ACTIVE_CACHE_SNAPSHOT
    ):
        raise RuntimeError(
            "Dataset source configuration changed. Restart the application."
        )
    if runtime_identity() != ACTIVE_CACHE_SNAPSHOT['runtime']:
        raise RuntimeError('Runtime identity changed. Restart the application.')


def build_group_cache_key(group, filters=None, **options):
    normalized = normalize_filters(filters)
    effective = validate_group_options(group, options)
    if group == 'metadata_options':
        if normalized != normalize_filters():
            raise ValueError('Metadata options are global and do not accept analytical filters.')
    return build_cache_key(group, normalized, fingerprint=ACTIVE_CACHE_FINGERPRINT, options={**effective, 'implementation_version': CACHE_IMPLEMENTATION_VERSION})


def run_group_query(key, group, loader):
    ensure_active_cache_snapshot()
    payload = parse_cache_key(key)
    if payload['operation'] != group:
        raise ValueError('Cache operation does not match group.')
    if payload['fingerprint'] != ACTIVE_CACHE_FINGERPRINT:
        raise RuntimeError('Cache fingerprint is no longer active.')
    options = dict(payload['options'])
    version = options.pop('implementation_version', None)
    if version != CACHE_IMPLEMENTATION_VERSION:
        raise RuntimeError('Unsupported caching implementation version.')
    effective = validate_group_options(group, options)
    expected_key = build_group_cache_key(group, payload['filters'], **effective)
    if expected_key != key:
        raise ValueError('Incomplete or noncanonical group cache key.')
    result = execute_uncached(lambda engine, filters: loader(engine, filters, **effective), payload['filters'])
    ensure_active_cache_snapshot()
    validate_cache_payload(result, group)
    return result


def get_cached_group(group, filters=None, **options):
    ensure_active_cache_snapshot()
    if group not in CACHE_GROUPS:
        raise ValueError(f'Cache group is not registered: {group}')
    key = build_group_cache_key(group, filters, **options)
    result = CACHE_GROUPS[group]['cached'](key)
    ensure_active_cache_snapshot()
    return result


# ========================================================
# Cache Miss Execution
# ========================================================

def execute_cache_miss(
    key,
    group,
    loader,
):

    with CACHE_COUNTER_LOCK:

        CACHE_MISS_COUNTS[group] += 1

    return run_group_query(

        key,

        group,

        loader,
    )


# ====================================================================
# Metadata and Temporal Caching
# ====================================================================

def load_metadata_options(engine, filters):
    return {'region_options': engine.query_region_options(), 'event_type_options': engine.query_event_type_options(), 'magnitude_type_options': engine.query_magnitude_type_options(), 'filter_bounds': engine.query_filter_bounds()}


@st.cache_data(ttl=CACHE_POLICIES['metadata_options']['ttl'], max_entries=CACHE_POLICIES['metadata_options']['max_entries'], show_spinner=False)
def cached_metadata_options(key):
    return execute_cache_miss(key, 'metadata_options', load_metadata_options)


CACHE_GROUPS['metadata_options'] = {'loader': load_metadata_options, 'cached': cached_metadata_options}


def get_cached_metadata():
    return get_cached_group('metadata_options')


def load_kpi_temporal(engine, filters, exclude_sentinel, windows):
    dashboard_source = engine.query_dashboard_kpi(filters=filters, exclude_sentinel=exclude_sentinel)
    monthly_source = engine.query_window_trends(filters=filters, exclude_sentinel=exclude_sentinel)
    yearly_source = engine.query_yearly_trend(filters=filters, exclude_sentinel=exclude_sentinel)
    monthly = utils_module.prepare_monthly_temporal(monthly_source, windows=tuple(windows))
    yearly = utils_module.prepare_yearly_temporal(yearly_source)
    kpi = utils_module.format_dashboard_kpi(dashboard_source, monthly, filters)
    return {'kpi_source': dashboard_source, 'kpi': kpi, 'monthly': monthly, 'yearly': yearly, 'windows': list(windows)}


@st.cache_data(ttl=CACHE_POLICIES['kpi_temporal']['ttl'], max_entries=CACHE_POLICIES['kpi_temporal']['max_entries'], show_spinner=False)
def cached_kpi_temporal(key):
    return execute_cache_miss(key, 'kpi_temporal', load_kpi_temporal)


CACHE_GROUPS['kpi_temporal'] = {'loader': load_kpi_temporal, 'cached': cached_kpi_temporal}


def get_cached_kpi_temporal(filters=None, exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL, windows=(3, 6, 12)):
    return get_cached_group('kpi_temporal', filters, exclude_sentinel=exclude_sentinel, windows=windows)


# ====================================================================
# Distribution and Quality Caching
# ====================================================================

def load_distribution_quality(engine, filters, exclude_sentinel, limit):
    magnitude_histogram = utils_module.prepare_histogram(engine.query_histogram('mag', filters=filters, exclude_sentinel=exclude_sentinel))
    depth_histogram = utils_module.prepare_histogram(engine.query_histogram('depth', filters=filters, exclude_sentinel=exclude_sentinel))
    magnitude_categories = utils_module.prepare_category_distribution(engine.query_category_distribution('magnitude_category', filters=filters), 'magnitude_category')
    depth_categories = utils_module.prepare_category_distribution(engine.query_category_distribution('depth_category', filters=filters), 'depth_category')
    magnitude_boxplot = utils_module.prepare_boxplot(engine.query_boxplot_stats('mag', filters=filters, exclude_sentinel=exclude_sentinel), 'mag')
    depth_boxplot = utils_module.prepare_boxplot(engine.query_boxplot_stats('depth', filters=filters, exclude_sentinel=exclude_sentinel), 'depth')
    magnitude_depth_sample = utils_module.prepare_magnitude_depth_sample(engine.query_magnitude_depth_sample(filters=filters, limit=limit, exclude_sentinel=exclude_sentinel))
    quality_source = engine.query_quality_summary(filters=filters)
    quality_summary = utils_module.prepare_quality_summary(quality_source)
    magnitude_outliers = engine.query_category_distribution('magnitude_outlier_status', filters=filters)
    depth_outliers = engine.query_category_distribution('depth_outlier_status', filters=filters)
    reference_outliers = utils_module.prepare_reference_outliers(magnitude_outliers, depth_outliers)
    iqr_reference = utils_module.prepare_iqr_reference(engine.query_iqr_reference(event_scope=filters.event_scope))
    return {'magnitude_histogram': magnitude_histogram, 'depth_histogram': depth_histogram, 'magnitude_categories': magnitude_categories, 'depth_categories': depth_categories, 'magnitude_boxplot': magnitude_boxplot, 'depth_boxplot': depth_boxplot, 'magnitude_depth_sample': magnitude_depth_sample, 'quality_source': quality_source, 'quality_summary': quality_summary, 'reference_outliers': reference_outliers, 'iqr_reference': iqr_reference}


@st.cache_data(ttl=CACHE_POLICIES['distribution_quality']['ttl'], max_entries=CACHE_POLICIES['distribution_quality']['max_entries'], show_spinner=False)
def cached_distribution_quality(key):
    return execute_cache_miss(key, 'distribution_quality', load_distribution_quality)


CACHE_GROUPS['distribution_quality'] = {'loader': load_distribution_quality, 'cached': cached_distribution_quality}


def get_cached_distribution_quality(filters=None, exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL, limit=5000):
    return get_cached_group('distribution_quality', filters, exclude_sentinel=exclude_sentinel, limit=limit)


# ====================================================================
# Spatial Analysis Caching
# ====================================================================

def load_spatial_analysis(engine, filters, exclude_sentinel, top_n, limit):
    spatial_grid = utils_module.prepare_spatial_grid(engine.query_spatial_grid(filters=filters, exclude_sentinel=exclude_sentinel))
    top_regions = utils_module.prepare_top_regions(engine.query_top_regions(filters=filters, top_n=top_n, exclude_sentinel=exclude_sentinel))
    spatial_points = utils_module.prepare_spatial_points(engine.query_spatial_points(filters=filters, limit=limit), exclude_sentinel=exclude_sentinel)
    return {'spatial_grid': spatial_grid, 'top_regions': top_regions, 'spatial_points': spatial_points}


@st.cache_data(ttl=CACHE_POLICIES['spatial']['ttl'], max_entries=CACHE_POLICIES['spatial']['max_entries'], show_spinner=False)
def cached_spatial_analysis(key):
    return execute_cache_miss(key, 'spatial', load_spatial_analysis)


CACHE_GROUPS['spatial'] = {'loader': load_spatial_analysis, 'cached': cached_spatial_analysis}


def get_cached_spatial(filters=None, exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL, top_n=10, limit=5000):
    return get_cached_group('spatial', filters, exclude_sentinel=exclude_sentinel, top_n=top_n, limit=limit)


# ====================================================================
# Data Explorer and CSV Export
# ====================================================================

def load_data_explorer(engine, filters, search, page, page_size, sort_by, sort_direction):
    page_source = engine.query_data_page(filters=filters, search=search, page=page, page_size=page_size, sort_by=sort_by, sort_direction=sort_direction)
    page_info_source = engine.query_explorer_page_info(filters=filters, search=search, page=page, page_size=page_size)
    page_ready = utils_module.prepare_explorer_page(page_source)
    pagination_ready = utils_module.prepare_pagination_info(page_info_source)
    return {'page_data': page_ready, 'page_info': page_info_source, 'pagination': pagination_ready}


@st.cache_data(ttl=CACHE_POLICIES['explorer']['ttl'], max_entries=CACHE_POLICIES['explorer']['max_entries'], show_spinner=False)
def cached_data_explorer(key):
    return execute_cache_miss(key, 'explorer', load_data_explorer)


CACHE_GROUPS['explorer'] = {'loader': load_data_explorer, 'cached': cached_data_explorer}


def get_cached_explorer(filters=None, search=None, page=1, page_size=100, sort_by='time', sort_direction='desc'):
    return get_cached_group('explorer', filters, search=search, page=page, page_size=page_size, sort_by=sort_by, sort_direction=sort_direction)


def get_uncached_csv_export(filters=None, search=None, max_records=50000, sort_by='time', sort_direction='desc'):
    validate_cache_integer(max_records, 'Export record limit', 1, 50000)
    options = validate_group_options('explorer', {'search': search, 'sort_by': sort_by, 'sort_direction': sort_direction})
    ensure_active_cache_snapshot()
    result = execute_uncached(lambda engine, normalized_filters: utils_module.prepare_export_download(engine.query_csv_export(filters=normalized_filters, search=options['search'], max_records=max_records, sort_by=options['sort_by'], sort_direction=options['sort_direction'])), filters)
    ensure_active_cache_snapshot()
    return result


# ========================================================
# Public Cache Management API
# ========================================================

def get_uncached_group(
    group,
    filters=None,
    **options,
):
    """
    Execute a registered analytical operation
    without storing its result in Streamlit cache.
    """

    if group not in CACHE_GROUPS:

        raise ValueError(
            f"Unsupported cache group: {group}"
        )

    ensure_active_cache_snapshot()

    key = build_group_cache_key(

        group,

        filters,

        **options,
    )

    return run_group_query(

        key,

        group,

        CACHE_GROUPS[group]["loader"],
    )


def clear_cache(group=None):
    """
    Clear only this module's analytical caches.

    If group is None, clear all five groups.

    Miss counters are cumulative and are not reset.
    """

    if group is None:

        selected_groups = tuple(CACHE_GROUPS)

    else:

        if group not in CACHE_GROUPS:

            raise ValueError(
                f"Unsupported cache group: {group}"
            )

        selected_groups = (group,)

    for name in selected_groups:

        CACHE_GROUPS[name]["cached"].clear()


def get_cache_info():
    """
    Return independent cache diagnostics.

    The miss counter is process-local and counts
    execution attempts, not individual SQL statements.

    max_entries is a configured capacity, not the
    number of entries currently stored.
    """

    with CACHE_COUNTER_LOCK:

        miss_counts = dict(
            CACHE_MISS_COUNTS
        )

    return {

        "module_version":
            __version__,

        "data_source":
            DATA_SOURCE.identity(),

        "runtime_profile":
            RUNTIME_PROFILE.diagnostics(),

        "key_schema_version":
            CACHE_KEY_SCHEMA_VERSION,

        "fingerprints":

            deepcopy(
                ACTIVE_CACHE_SNAPSHOT[
                    "fingerprints"
                ]
            ),

        "runtime":

            dict(
                ACTIVE_CACHE_SNAPSHOT[
                    "runtime"
                ]
            ),

        "policies":
            deepcopy(CACHE_POLICIES),

        "active_groups":
            tuple(CACHE_GROUPS),

        "miss_counts":
            miss_counts,

        "max_payload_bytes":
            CACHE_RESULT_MAX_BYTES,

        "max_entries":

            sum(

                CACHE_POLICIES[group]["max_entries"]

                for group in CACHE_GROUPS
            ),
    }
