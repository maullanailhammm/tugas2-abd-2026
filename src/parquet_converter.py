"""
Reusable Parquet converter for the Global Earthquake
Analytics Dashboard.

Input:
    Raw USGS CSV directory or cleaned Polars LazyFrame.

Output:
    earthquake_features.parquet
    temporal_calendar.parquet
    iqr_thresholds.parquet
    metadata.json
"""

from __future__ import annotations

from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

import hashlib
import json
import platform

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

from . import data_cleaning as cleaning_module
from . import feature_engineering as feature_module


# ============================================================
# 1. Storage Configuration
# ============================================================

FACT_FILENAME = "earthquake_features.parquet"

CALENDAR_FILENAME = "temporal_calendar.parquet"

IQR_FILENAME = "iqr_thresholds.parquet"

METADATA_FILENAME = "metadata.json"

PARQUET_FILENAMES = [
    FACT_FILENAME,
    CALENDAR_FILENAME,
    IQR_FILENAME
]

OUTPUT_FILENAMES = [
    *PARQUET_FILENAMES,
    METADATA_FILENAME
]

METADATA_VERSION = "1.0.0"

DEFAULT_PARQUET_CONFIG = {
    "compression": "zstd",
    "compression_level": 3,
    "row_group_size": 100_000,
    "statistics": True,
    "maintain_order": True
}

CALENDAR_COLUMNS = [
    "Period",
    "File Present",
    "Boundary Period",
    "All Events",
    "Earthquake Records",
    "Other Event Records",
    "Average Earthquake Magnitude",
    "Maximum Earthquake Magnitude",
    "Average Earthquake Depth",
    "Event Record Present",
    "Earthquake Record Present",
    "Period Status",
    "Comparison Eligible",
    "Comparison Count"
]

IQR_REFERENCE_COLUMNS = [
    "Scope",
    "Attribute",
    "Q1",
    "Q3",
    "IQR",
    "Lower Bound",
    "Upper Bound",
    "Finite",
    "Unknown"
]


class ParquetConversionError(ValueError):
    """Raised when conversion validation fails."""


def require(condition, message):

    if not condition:
        raise ParquetConversionError(message)


# ============================================================
# 2. Validate Storage Configuration
# ============================================================

def resolve_parquet_config(config=None):

    resolved = {
        **DEFAULT_PARQUET_CONFIG,
        **(config or {})
    }

    require(
        set(resolved)
        == set(DEFAULT_PARQUET_CONFIG),

        "Unexpected Parquet configuration keys."
    )

    codec = resolved["compression"]

    require(
        codec in {
            "zstd",
            "snappy",
            "uncompressed"
        },

        "Unsupported compression method."
    )

    require(
        isinstance(
            resolved["row_group_size"],
            int
        )
        and resolved["row_group_size"] > 0,

        "Invalid row group size."
    )

    require(
        resolved["statistics"] is True,

        "Parquet statistics must be enabled."
    )

    require(
        resolved["maintain_order"] is True,

        "Record order preservation must be enabled."
    )

    if codec == "zstd":

        level = resolved["compression_level"]

        require(
            isinstance(level, int)
            and 1 <= level <= 22,

            "Invalid Zstandard compression level."
        )

    else:

        resolved["compression_level"] = None

    return resolved


# ============================================================
# 3. Raw Dataset Manifest
# ============================================================

def discover_csv_files(directory):

    directory = Path(directory).resolve()

    if not directory.is_dir():

        raise FileNotFoundError(
            f"Raw directory not found: {directory}"
        )

    files = sorted(
        directory.glob("*.csv")
    )

    if not files:

        raise FileNotFoundError(
            "No CSV files found."
        )

    return files


def build_csv_manifest(files):

    records = []

    for file in files:

        period = datetime.strptime(
            file.stem,
            "%Y%m%d"
        ).date()

        require(
            period.day == 1

            and period.strftime("%Y%m%d")
            == file.stem,

            f"Invalid CSV filename: {file.name}"
        )

        records.append({
            "File Name": file.name,
            "Period": period,
            "Size Bytes": file.stat().st_size
        })

    require(
        bool(records),

        "CSV manifest cannot be empty."
    )

    manifest = (
        pl.DataFrame(records)
        .sort("Period")
    )

    require(
        manifest["Period"].n_unique()
        == manifest.height,

        "Duplicate CSV periods detected."
    )

    return manifest


# ============================================================
# 4. File Integrity Functions
# ============================================================

def calculate_file_sha256(file_path):

    file_path = Path(file_path)

    sha256 = hashlib.sha256()

    with file_path.open("rb") as file:

        while chunk := file.read(1024 * 1024):

            sha256.update(chunk)

    return sha256.hexdigest()


def calculate_dataset_signature(files):

    dataset_hash = hashlib.sha256()

    for file in sorted(
        files,
        key=lambda item: item.name
    ):

        dataset_hash.update(
            file.name.encode("utf-8")
        )

        dataset_hash.update(b"\0")

        dataset_hash.update(
            bytes.fromhex(
                calculate_file_sha256(file)
            )
        )

    return dataset_hash.hexdigest()


# ============================================================
# 5. Dataset Profile
# ============================================================

def build_dataset_profile(
    lazy_frame,
    columns
):

    return (

        lazy_frame

        .select([

            pl.len()
            .alias("Total Records"),

            pl.col("id")
            .n_unique()
            .alias("Unique IDs"),

            cleaning_module
            .missing_id_expression()
            .sum()
            .alias("Missing IDs"),

            (
                pl.len()
                - pl.col("id").n_unique()
            )
            .alias("Duplicate Excess"),

            pl.struct(columns)
            .hash(seed=42)
            .sum()
            .alias("Fingerprint A"),

            pl.struct(columns)
            .hash(seed=2026)
            .sum()
            .alias("Fingerprint B"),

            *[
                pl.col(column)
                .null_count()
                .alias(f"{column}__null")

                for column in columns
            ]
        ])

        .collect()
        .row(0, named=True)
    )


def serialize_profile(profile):

    return {
        key: (
            str(value)
            if key.startswith("Fingerprint")
            else value
        )

        for key, value in profile.items()
    }


def serialize_schema(schema):

    return [
        {
            "name": column,
            "dtype": str(dtype)
        }

        for column, dtype in schema.items()
    ]


# ============================================================
# 6. Monthly Event Aggregation
# ============================================================

def build_monthly_summary(lazy_frame):

    earthquake_mask = (
        pl.col("type") == "earthquake"
    ).fill_null(False)

    return (

        lazy_frame

        .filter(
            pl.col("year_month").is_not_null()
        )

        .group_by("year_month")

        .agg([

            pl.len()
            .alias("All Events"),

            earthquake_mask
            .sum()
            .alias("Earthquake Records"),

            (~earthquake_mask)
            .sum()
            .alias("Other Event Records"),

            pl.col("mag")
            .filter(
                earthquake_mask
                & pl.col("mag").is_finite()
            )
            .mean()
            .alias("Average Earthquake Magnitude"),

            pl.col("mag")
            .filter(
                earthquake_mask
                & pl.col("mag").is_finite()
            )
            .max()
            .alias("Maximum Earthquake Magnitude"),

            pl.col("depth")
            .filter(
                earthquake_mask
                & pl.col("depth").is_finite()
            )
            .mean()
            .alias("Average Earthquake Depth")
        ])

        .rename({
            "year_month": "Period"
        })

        .sort("Period")
        .collect()
    )


# ============================================================
# 7. Temporal Calendar Construction
# ============================================================

def build_temporal_calendar(
    lazy_frame,
    file_manifest
):

    monthly_summary = (
        build_monthly_summary(
            lazy_frame
        )
    )

    file_months = set(
        file_manifest["Period"].to_list()
    )

    record_months = set(
        monthly_summary["Period"].to_list()
    )

    available_periods = (
        file_months | record_months
    )

    require(
        bool(available_periods),

        "No temporal periods found."
    )

    calendar_start = min(
        available_periods
    )

    calendar_end = max(
        available_periods
    )

    calendar_periods = pl.date_range(
        calendar_start,
        calendar_end,
        interval="1mo",
        eager=True
    )

    calendar_base = pl.DataFrame({

        "Period":
            calendar_periods,

        "File Present": [
            period in file_months
            for period in calendar_periods
        ],

        "Boundary Period": [
            period == calendar_start
            or period == calendar_end

            for period in calendar_periods
        ]
    })

    calendar = (

        calendar_base

        .join(
            monthly_summary,
            on="Period",
            how="left",
            validate="1:1"
        )

        .with_columns([

            (
                pl.col("All Events") > 0
            )
            .fill_null(False)
            .alias("Event Record Present"),

            (
                pl.col("Earthquake Records") > 0
            )
            .fill_null(False)
            .alias("Earthquake Record Present")
        ])

        .with_columns([

            pl.when(
                ~pl.col("File Present")
                & ~pl.col("Event Record Present")
            )
            .then(
                pl.lit("Missing File and Records")
            )

            .when(
                ~pl.col("File Present")
                & pl.col("Event Record Present")
            )
            .then(
                pl.lit(
                    "Records Without Matching File Period"
                )
            )

            .when(
                ~pl.col("Event Record Present")
            )
            .then(
                pl.lit(
                    "File Present Without Records"
                )
            )

            .when(
                ~pl.col("Earthquake Record Present")
            )
            .then(
                pl.lit("No Earthquake Records")
            )

            .when(
                pl.col("Boundary Period")
            )
            .then(
                pl.lit("Boundary Period")
            )

            .otherwise(
                pl.lit("Available")
            )
            .alias("Period Status"),

            (
                pl.col("File Present")

                & pl.col(
                    "Earthquake Record Present"
                )

                & ~pl.col("Boundary Period")
            )
            .alias("Comparison Eligible")
        ])

        .with_columns(

            pl.when(
                pl.col("Comparison Eligible")
            )

            .then(
                pl.col("Earthquake Records")
                .cast(pl.Int64)
            )

            .otherwise(
                pl.lit(
                    None,
                    dtype=pl.Int64
                )
            )

            .alias("Comparison Count")
        )

        .select(CALENDAR_COLUMNS)
        .sort("Period")
    )

    return calendar


# ============================================================
# 8. Parquet File Metadata
# ============================================================

def build_file_metadata(file_path):

    file_path = Path(file_path)

    footer = pq.read_metadata(
        file_path
    )

    schema = (
        pl.scan_parquet(file_path)
        .collect_schema()
    )

    codecs = sorted({

        footer
        .row_group(group)
        .column(column)
        .compression

        for group in range(
            footer.num_row_groups
        )

        for column in range(
            footer.num_columns
        )
    })

    return {
        "filename": file_path.name,
        "size_bytes": file_path.stat().st_size,
        "sha256": calculate_file_sha256(file_path),
        "records": footer.num_rows,
        "columns": len(schema),
        "row_groups": footer.num_row_groups,
        "compression": codecs,
        "schema": serialize_schema(schema)
    }


# ============================================================
# 9. Validated Parquet Writer
# ============================================================

def write_parquet(
    lazy_frame,
    output_path,
    expected_schema,
    expected_rows,
    config
):

    output_path = Path(output_path)

    require(
        isinstance(
            lazy_frame,
            pl.LazyFrame
        ),

        "Parquet writer requires a LazyFrame."
    )

    require(
        list(lazy_frame.collect_schema().items())
        == list(expected_schema.items()),

        "Input schema does not match."
    )

    lazy_frame.sink_parquet(
        output_path,
        **config
    )

    restored = pl.scan_parquet(
        output_path
    )

    footer = pq.read_metadata(
        output_path
    )

    require(
        footer.num_rows == expected_rows,

        "Parquet row count mismatch."
    )

    require(
        footer.num_columns
        == len(expected_schema),

        "Parquet column count mismatch."
    )

    require(
        list(restored.collect_schema().items())
        == list(expected_schema.items()),

        "Parquet schema mismatch."
    )

    metadata = build_file_metadata(
        output_path
    )

    require(
        metadata["compression"]
        == [config["compression"].upper()],

        "Parquet compression mismatch."
    )

    return restored


# ============================================================
# 10. Temporal Coverage Metadata
# ============================================================

def build_coverage_metadata(calendar):

    return {
        "start_period":
            calendar["Period"].min().isoformat(),

        "end_period":
            calendar["Period"].max().isoformat(),

        "calendar_months":
            calendar.height,

        "available_file_months":
            int(calendar["File Present"].sum()),

        "available_event_months":
            int(calendar["Event Record Present"].sum()),

        "available_earthquake_months":
            int(calendar["Earthquake Record Present"].sum()),

        "missing_file_months":
            calendar.filter(
                ~pl.col("File Present")
            ).height,

        "boundary_months":
            int(calendar["Boundary Period"].sum()),

        "comparison_eligible_months":
            int(calendar["Comparison Eligible"].sum()),

        "missing_periods": [
            period.isoformat()

            for period in calendar.filter(
                ~pl.col("Event Record Present")
            )["Period"].to_list()
        ]
    }


# ============================================================
# 11. Build Storage Metadata
# ============================================================

def build_metadata(
    output_directory,
    csv_files,
    source_signature,
    config,
    fact_profile,
    original_profile,
    calendar,
    iqr_thresholds,
    fact_df
):

    files = {

        filename:
            build_file_metadata(
                output_directory / filename
            )

        for filename in PARQUET_FILENAMES
    }

    raw_bytes = sum(
        file.stat().st_size
        for file in csv_files
    )

    processed_bytes = sum(
        information["size_bytes"]

        for information
        in files.values()
    )

    require(
        raw_bytes > 0,

        "Raw dataset size must be positive."
    )

    earthquake_mask = (
        pl.col("type") == "earthquake"
    ).fill_null(False)

    event_summary = (

        fact_df.select([

            earthquake_mask
            .sum()
            .alias("Earthquake"),

            (~earthquake_mask)
            .sum()
            .alias("Other Events"),

            pl.col("time")
            .min()
            .alias("Earliest"),

            pl.col("time")
            .max()
            .alias("Latest"),

            pl.col("any_outlier")
            .sum()
            .alias("Any Outlier")
        ])

        .collect()
        .row(0, named=True)
    )

    original_columns = (
        feature_module.EXPECTED_COLUMNS
    )

    additional_columns = (
        feature_module.ADDITIONAL_FEATURE_COLUMNS
    )

    return {

        "metadata_version":
            METADATA_VERSION,

        "project":
            "Global Earthquake Analytics Dashboard",

        "dataset":
            "USGS Global Earthquake Catalog",

        "created_at_utc":
            datetime.now(timezone.utc).isoformat(),

        "environment": {
            "python": platform.python_version(),
            "polars": pl.__version__,
            "pyarrow": pa.__version__
        },

        "source": {
            "format": "csv",

            "raw_files":
                len(csv_files),

            "raw_size_bytes":
                raw_bytes,

            "raw_sha256":
                source_signature,

            "signature_method":
                "SHA-256 of sorted filenames and file SHA-256 digests"
        },

        "dataset_summary": {

            "records":
                fact_profile["Total Records"],

            "original_columns":
                len(original_columns),

            "additional_features":
                len(additional_columns),

            "final_columns":
                len(feature_module.FINAL_FEATURE_COLUMNS),

            "earthquake_records":
                event_summary["Earthquake"],

            "other_event_records":
                event_summary["Other Events"],

            "original_missing_cells":
                sum(
                    fact_profile[f"{column}__null"]

                    for column in original_columns
                ),

            "additional_missing_cells":
                sum(
                    fact_profile[f"{column}__null"]

                    for column in additional_columns
                )
        },

        "fact_profile":
            serialize_profile(fact_profile),

        "original_profile":
            serialize_profile(original_profile),

        "storage_config":
            dict(config),

        "storage_summary": {
            "processed_files":
                len(files),

            "processed_size_bytes":
                processed_bytes,

            "reduction_percent":
                (
                    1 - processed_bytes
                    / raw_bytes
                ) * 100,

            "raw_to_processed_ratio":
                raw_bytes / processed_bytes
        },

        "temporal_coverage":
            build_coverage_metadata(calendar),

        "event_time_range": {
            "earliest":
                event_summary["Earliest"].isoformat(),

            "latest":
                event_summary["Latest"].isoformat(),

            "timezone": "UTC"
        },

        "iqr_reference": {
            "method": "IQR",
            "interpolation": "linear",
            "multiplier": 1.5,

            "reference_rows":
                iqr_thresholds.height,

            "record_scope_policy":
                "scope-specific",

            "scope_specific_any_outlier":
                int(event_summary["Any Outlier"]),

            "recalculate_on_dashboard_filter":
                False
        },

        "files":
            files,

        "validation": {
            "method":
                "Reusable converter profile and reference verification",

            "fact_profile_roundtrip":
                True,

            "original_profile_preserved":
                True,

            "reference_roundtrip":
                True,

            "raw_dataset_unchanged":
                True
        }
    }


# ============================================================
# 12. Verify Existing Parquet Bundle
# ============================================================

def verify_bundle(output_directory):

    output_directory = Path(
        output_directory
    )

    metadata_path = (
        output_directory
        / METADATA_FILENAME
    )

    if not metadata_path.is_file():

        raise FileNotFoundError(
            "metadata.json not found."
        )

    metadata = json.loads(
        metadata_path.read_text(
            encoding="utf-8"
        )
    )

    require(
        metadata["metadata_version"]
        == METADATA_VERSION,

        "Unsupported metadata version."
    )

    require(
        set(metadata["files"])
        == set(PARQUET_FILENAMES),

        "Unexpected Parquet file inventory."
    )

    for filename in PARQUET_FILENAMES:

        file_path = (
            output_directory / filename
        )

        require(
            file_path.is_file(),

            f"Missing output file: {filename}"
        )

        expected = metadata["files"][filename]

        require(
            file_path.stat().st_size
            == expected["size_bytes"],

            f"File size mismatch: {filename}"
        )

        require(
            calculate_file_sha256(file_path)
            == expected["sha256"],

            f"File SHA-256 mismatch: {filename}"
        )

        actual = build_file_metadata(
            file_path
        )

        require(
            actual == expected,

            f"Physical metadata mismatch: {filename}"
        )

    fact_df = pl.scan_parquet(
        output_directory / FACT_FILENAME
    )

    feature_module.validate_feature_schema(
        fact_df
    )

    calendar = pl.read_parquet(
        output_directory / CALENDAR_FILENAME
    )

    iqr = pl.read_parquet(
        output_directory / IQR_FILENAME
    )

    require(
        calendar.columns == CALENDAR_COLUMNS,

        "Calendar column contract mismatch."
    )

    require(
        iqr.columns == IQR_REFERENCE_COLUMNS,

        "IQR column contract mismatch."
    )

    feature_module.build_iqr_threshold_lookup(
        iqr
    )

    require(
        metadata["temporal_coverage"]
        == build_coverage_metadata(calendar),

        "Calendar coverage metadata mismatch."
    )

    require(
        metadata["dataset_summary"]["records"]
        == metadata["files"][FACT_FILENAME]["records"],

        "Fact record metadata mismatch."
    )

    require(
        metadata["dataset_summary"]["final_columns"]
        == len(feature_module.FINAL_FEATURE_COLUMNS),

        "Fact column metadata mismatch."
    )

    require(
        metadata["storage_summary"][
            "processed_size_bytes"
        ] == sum(

            information["size_bytes"]

            for information
            in metadata["files"].values()
        ),

        "Processed storage metadata mismatch."
    )

    return metadata


# ============================================================
# 13. Convert Cleaned Dataset
# ============================================================

def convert_cleaned_dataset(
    cleaned_df,
    raw_directory,
    output_directory,
    config=None,
    expected_raw_signature=None
):
    """
    Convert a cleaned LazyFrame into a Parquet bundle.

    The caller must supply the raw directory associated
    with the cleaned dataset.

    Existing output bundles are not overwritten.
    """

    raw_directory = Path(
        raw_directory
    ).resolve()

    output_directory = Path(
        output_directory
    ).resolve()

    require(
        raw_directory != output_directory,

        "Raw and processed directories must differ."
    )

    feature_module.validate_input_schema(
        cleaned_df
    )

    config = resolve_parquet_config(
        config
    )

    csv_files = discover_csv_files(
        raw_directory
    )

    manifest = build_csv_manifest(
        csv_files
    )

    raw_signature = (
        calculate_dataset_signature(
            csv_files
        )
    )

    if expected_raw_signature is not None:

        require(
            raw_signature
            == expected_raw_signature,

            "Raw dataset changed before conversion."
        )

    output_directory.mkdir(
        parents=True,
        exist_ok=True
    )

    for filename in OUTPUT_FILENAMES:

        if (
            output_directory / filename
        ).exists():

            raise FileExistsError(
                f"Output already exists: {filename}"
            )

    # --------------------------------------------------------
    # A. Cleaned source profile
    # --------------------------------------------------------

    original_profile = build_dataset_profile(
        cleaned_df,
        feature_module.EXPECTED_COLUMNS
    )

    total_rows = original_profile[
        "Total Records"
    ]

    require(
        total_rows > 0,

        "Cleaned dataset is empty."
    )

    require(
        original_profile["Missing IDs"] == 0,

        "Missing event IDs detected."
    )

    require(
        original_profile["Duplicate Excess"] == 0,

        "Duplicate event IDs detected."
    )

    require(
        original_profile["time__null"] == 0,

        "Missing event timestamps detected."
    )

    # --------------------------------------------------------
    # B. Feature engineering
    # --------------------------------------------------------

    iqr_thresholds = (
        feature_module.calculate_iqr_thresholds(
            cleaned_df
        )
    )

    feature_module.build_iqr_threshold_lookup(
        iqr_thresholds
    )

    featured_df = (
        feature_module.build_feature_pipeline(

            cleaned_df,

            iqr_thresholds=iqr_thresholds
        )
    )

    feature_module.validate_feature_schema(
        featured_df
    )

    source_profile = build_dataset_profile(
        featured_df,
        feature_module.FINAL_FEATURE_COLUMNS
    )

    require(
        source_profile["Total Records"]
        == total_rows,

        "Feature engineering changed row count."
    )

    # --------------------------------------------------------
    # C. Write and validate temporary bundle
    # --------------------------------------------------------

    with TemporaryDirectory(

        prefix=".parquet_bundle_",

        dir=output_directory

    ) as temporary_directory:

        staging_directory = Path(
            temporary_directory
        )

        fact_df = write_parquet(

            featured_df,

            staging_directory / FACT_FILENAME,

            feature_module.FINAL_FEATURE_SCHEMA,

            total_rows,

            config
        )

        restored_fact_profile = (
            build_dataset_profile(
                fact_df,
                feature_module.FINAL_FEATURE_COLUMNS
            )
        )

        restored_original_profile = (
            build_dataset_profile(
                fact_df,
                feature_module.EXPECTED_COLUMNS
            )
        )

        require(
            restored_fact_profile
            == source_profile,

            "Fact profile round-trip mismatch."
        )

        require(
            restored_original_profile
            == original_profile,

            "Original attributes were changed."
        )

        # ----------------------------------------------------
        # D. Calendar reference
        # ----------------------------------------------------

        temporal_calendar = (
            build_temporal_calendar(
                fact_df,
                manifest
            )
        )

        require(
            temporal_calendar["All Events"].sum()
            == total_rows,

            "Calendar event count mismatch."
        )

        calendar_df = write_parquet(

            temporal_calendar.lazy(),

            staging_directory / CALENDAR_FILENAME,

            temporal_calendar.schema,

            temporal_calendar.height,

            config
        )

        require(
            calendar_df.collect().equals(
                temporal_calendar
            ),

            "Calendar round-trip mismatch."
        )

        # ----------------------------------------------------
        # E. IQR reference
        # ----------------------------------------------------

        require(
            iqr_thresholds.columns
            == IQR_REFERENCE_COLUMNS,

            "Unexpected IQR reference columns."
        )

        iqr_df = write_parquet(

            iqr_thresholds.lazy(),

            staging_directory / IQR_FILENAME,

            iqr_thresholds.schema,

            iqr_thresholds.height,

            config
        )

        require(
            iqr_df.collect().equals(
                iqr_thresholds
            ),

            "IQR reference round-trip mismatch."
        )

        # ----------------------------------------------------
        # F. Raw dataset integrity
        # ----------------------------------------------------

        current_files = discover_csv_files(
            raw_directory
        )

        require(
            calculate_dataset_signature(
                current_files
            ) == raw_signature,

            "Raw dataset changed during conversion."
        )

        # ----------------------------------------------------
        # G. Metadata
        # ----------------------------------------------------

        metadata = build_metadata(

            staging_directory,

            csv_files,

            raw_signature,

            config,

            restored_fact_profile,

            restored_original_profile,

            temporal_calendar,

            iqr_thresholds,

            fact_df
        )

        staging_metadata_path = (
            staging_directory
            / METADATA_FILENAME
        )

        staging_metadata_path.write_text(

            json.dumps(
                metadata,
                indent=4,
                ensure_ascii=False,
                allow_nan=False
            ),

            encoding="utf-8"
        )

        require(
            verify_bundle(staging_directory)
            == metadata,

            "Staging bundle verification failed."
        )

        # ----------------------------------------------------
        # H. Publish validated bundle
        # ----------------------------------------------------

        # Metadata is published last.
        # Concurrent writers are not supported.

        for filename in OUTPUT_FILENAMES:

            if (
                output_directory / filename
            ).exists():

                raise FileExistsError(
                    f"Output already exists: {filename}"
                )

        published_paths = []

        try:

            for filename in OUTPUT_FILENAMES:

                destination = (
                    output_directory / filename
                )

                (
                    staging_directory / filename
                ).replace(destination)

                published_paths.append(
                    destination
                )

            verify_bundle(
                output_directory
            )

        except Exception:

            for path in published_paths:

                path.unlink(
                    missing_ok=True
                )

            raise

    return metadata


# ============================================================
# 14. Convert Raw CSV Directory
# ============================================================

def convert_csv_directory(
    raw_directory,
    output_directory,
    config=None
):
    """
    Run the complete data processing pipeline:

    CSV -> Cleaning -> Feature Engineering -> Parquet.
    """

    csv_files = discover_csv_files(
        raw_directory
    )

    source_signature = (
        calculate_dataset_signature(
            csv_files
        )
    )

    cleaned_df = (
        cleaning_module.clean_csv_directory(
            raw_directory
        )
    )

    return convert_cleaned_dataset(

        cleaned_df=cleaned_df,

        raw_directory=raw_directory,

        output_directory=output_directory,

        config=config,

        expected_raw_signature=source_signature
    )


# ============================================================
# 15. Load Validated Parquet Bundle
# ============================================================

def load_parquet_bundle(
    output_directory,
    verify=True
):
    """
    Load analytical storage as LazyFrames.
    """

    output_directory = Path(
        output_directory
    )

    if verify:

        metadata = verify_bundle(
            output_directory
        )

    else:

        metadata = json.loads(

            (
                output_directory
                / METADATA_FILENAME
            ).read_text(
                encoding="utf-8"
            )
        )

    return {

        "fact": pl.scan_parquet(
            output_directory / FACT_FILENAME
        ),

        "calendar": pl.scan_parquet(
            output_directory / CALENDAR_FILENAME
        ),

        "iqr": pl.scan_parquet(
            output_directory / IQR_FILENAME
        ),

        "metadata": metadata
    }