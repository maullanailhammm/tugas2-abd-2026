
"""
Global Earthquake Analytics Dashboard

Phase 3.3 - 3.8
Version 0.8.0
"""

from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

import streamlit as st


# ============================================================
# Application Configuration
# ============================================================

st.set_page_config(
    page_title="Global Earthquake Analytics Dashboard",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded",
)

ROOT = Path(__file__).resolve().parent

PROCESSED = ROOT / "data" / "processed"

APP_VERSION = "1.0.0-dev"

WINDOWS = (3, 6, 12)

SCOPES = (
    "Earthquake",
    "Other Events",
    "All Events",
)

SECTIONS = (
    "Temporal Analysis",
    "Distribution & Quality",
    "Spatial Analysis",
    "Data Explorer",
    "Advanced Analytics",
)

REQUIRED = (
    "earthquake_features.parquet",
    "temporal_calendar.parquet",
    "iqr_thresholds.parquet",
    "metadata.json",
)

SOURCE = (
    "https://huggingface.co/datasets/"
    "mnemoraorg/usgs-global-earthquake-catalog"
)


# ============================================================
# Session State Management
# ============================================================

def reset_filters():

    for key in list(st.session_state):

        if key.startswith(("gf_", "ex_")):

            del st.session_state[key]


def reset_explorer():

    st.session_state["ex_page"] = 1

    st.session_state.pop(
        "ex_export",
        None,
    )


def as_date(value):

    return (
        value.date()
        if isinstance(value, datetime)
        else value
    )


# ============================================================
# Phase 3.3 - Sidebar and Global Filtering
# ============================================================

def sidebar(
    metadata,
    QueryFilters,
    validate_filters,
):

    state = st.session_state

    if "gf_active" not in state:

        state["gf_active"] = (
            QueryFilters(),
            True,
        )

    bounds = metadata["filter_bounds"].row(
        0,
        named=True,
    )

    lo = as_date(bounds["minimum_date"])

    hi = as_date(bounds["maximum_date"])

    with st.sidebar:

        st.title("🌍 Earthquake Analytics")

        st.caption("GLOBAL SEISMIC CATALOG · UTC")

        st.header("Analysis Filters")

        st.caption(
            "Edit draft filters, then Apply. "
            "Empty categories mean unrestricted."
        )

        # ----------------------------------------------------
        # Global Filter Form
        # ----------------------------------------------------

        with st.form("global_filter_form"):

            scope = st.selectbox(
                "Event Scope",
                SCOPES,
                key="gf_scope",
            )

            # Date Filter

            dates = st.checkbox(
                "Restrict date range",
                key="gf_dates",
            )

            start = st.date_input(
                "Start date",
                value=lo,
                min_value=lo,
                max_value=hi,
                key="gf_start",
            )

            end = st.date_input(
                "End date",
                value=hi,
                min_value=lo,
                max_value=hi,
                key="gf_end",
            )

            # Magnitude Filter

            mag = st.checkbox(
                "Restrict magnitude",
                key="gf_mag",
            )

            min_mag = st.number_input(
                "Minimum magnitude",
                value=float(
                    bounds["minimum_magnitude"]
                ),
                step=0.01,
                format="%.2f",
                key="gf_min_mag",
            )

            max_mag = st.number_input(
                "Maximum magnitude",
                value=float(
                    bounds["maximum_magnitude"]
                ),
                step=0.01,
                format="%.2f",
                key="gf_max_mag",
            )

            # Depth Filter

            depth = st.checkbox(
                "Restrict depth",
                key="gf_depth",
            )

            min_depth = st.number_input(
                "Minimum depth (km)",
                value=float(
                    bounds["minimum_depth"]
                ),
                step=0.1,
                format="%.2f",
                key="gf_min_depth",
            )

            max_depth = st.number_input(
                "Maximum depth (km)",
                value=float(
                    bounds["maximum_depth"]
                ),
                step=0.1,
                format="%.2f",
                key="gf_max_depth",
            )

            # Categorical Filters

            regions = st.multiselect(
                "Region labels",
                metadata["region_options"][
                    "region_label"
                ].to_list(),
                key="gf_regions",
            )

            types = st.multiselect(
                "Event types",
                metadata["event_type_options"][
                    "event_type"
                ].to_list(),
                key="gf_types",
            )

            mag_types = st.multiselect(
                "Magnitude types",
                metadata["magnitude_type_options"][
                    "magnitude_type"
                ].to_list(),
                key="gf_mag_types",
            )

            # Measurement Policy

            sentinel = st.checkbox(
                "Exclude magnitude sentinel candidates",
                value=True,
                key="gf_sentinel",
                help=(
                    "Affects applicable measurement statistics, "
                    "not event counts or raw explorer/export."
                ),
            )

            submit = st.form_submit_button(
                "Apply filters",
                type="primary",
                width="stretch",
            )

        # ----------------------------------------------------
        # Filter Validation and Application
        # ----------------------------------------------------

        if submit:

            try:

                candidate = QueryFilters(
                    event_scope=scope,

                    start_date=(
                        start if dates else None
                    ),

                    end_date=(
                        end if dates else None
                    ),

                    min_magnitude=(
                        min_mag if mag else None
                    ),

                    max_magnitude=(
                        max_mag if mag else None
                    ),

                    min_depth=(
                        min_depth if depth else None
                    ),

                    max_depth=(
                        max_depth if depth else None
                    ),

                    region_labels=(
                        tuple(sorted(set(regions)))
                        or None
                    ),

                    event_types=(
                        tuple(sorted(set(types)))
                        or None
                    ),

                    magnitude_types=(
                        tuple(sorted(set(mag_types)))
                        or None
                    ),
                )

                validate_filters(candidate)

                if (
                    candidate,
                    sentinel,
                ) != state["gf_active"]:

                    state["gf_active"] = (
                        candidate,
                        sentinel,
                    )

                    reset_explorer()

                st.success("Filters applied.")

            except (TypeError, ValueError) as exc:

                st.error(
                    f"{exc} "
                    "Previous applied filters retained."
                )

        st.button(
            "Reset global filters",
            on_click=reset_filters,
            width="stretch",
        )

        # ----------------------------------------------------
        # Applied Filter Summary
        # ----------------------------------------------------

        active, exclude = state["gf_active"]

        st.caption("Applied filters")

        st.write(active.event_scope)

        st.caption(
            f"Dates: {active.start_date or 'All'} "
            f"– {active.end_date or 'All'}"
        )

        for label, low, high in (
            (
                "Magnitude",
                active.min_magnitude,
                active.max_magnitude,
            ),
            (
                "Depth (km)",
                active.min_depth,
                active.max_depth,
            ),
        ):

            st.caption(
                f"{label}: "
                f"{low if low is not None else 'All'} "
                f"– "
                f"{high if high is not None else 'All'}"
            )

        for label, values in (
            ("Regions", active.region_labels),
            ("Event types", active.event_types),
            ("Magnitude types", active.magnitude_types),
        ):

            st.caption(
                f"{label}: "
                f"{len(values) if values else 'All'}"
            )

        st.caption(
            f"Sentinel exclusion: {exclude}"
        )

        # ----------------------------------------------------
        # Conflicting Event Scope Warning
        # ----------------------------------------------------

        if active.event_types and (

            (
                active.event_scope == "Earthquake"

                and "earthquake"
                not in active.event_types
            )

            or

            (
                active.event_scope == "Other Events"

                and set(active.event_types)
                == {"earthquake"}
            )
        ):

            st.warning(
                "Event scope and selected event types "
                "conflict; no matching events expected."
            )

        # ----------------------------------------------------
        # Dataset Overview
        # ----------------------------------------------------

        st.divider()

        st.subheader("Dataset Overview")

        st.caption(
            f"{lo:%Y-%m-%d} – {hi:%Y-%m-%d}"
        )

        st.write(
            "Region labels:",
            metadata["region_options"].height,
        )

        st.write(
            "Event types:",
            metadata["event_type_options"].height,
        )

        st.write(
            "Magnitude types:",
            metadata["magnitude_type_options"].height,
        )

        st.markdown(
            f"[Original dataset source]({SOURCE})"
        )

        st.caption(
            f"Development v{APP_VERSION} · "
            "Not an earthquake prediction "
            "or hazard assessment tool."
        )

    return state["gf_active"]


# ============================================================
# Common Rendering Helpers
# ============================================================

def plot(fig, key):

    st.plotly_chart(
        fig,
        width="stretch",
        key=key,
        config={
            "displaylogo": False,
        },
    )


def table(frame):

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
    )


# ============================================================
# Catalog Coverage
# ============================================================

def coverage(c):

    with st.container(border=True):

        st.subheader("Catalog Coverage")

        columns = st.columns(4)

        metrics = [
            (
                "Calendar Months",
                "calendar_months",
            ),
            (
                "Observed Months",
                "observed_months",
            ),
            (
                "Missing Months",
                "missing_months",
            ),
            (
                "Eligible Months",
                "eligible_months",
            ),
        ]

        for column, (label, key) in zip(
            columns,
            metrics,
        ):

            column.metric(
                label,
                f"{c[key]:,}",
            )

        if c["calendar_months"]:

            ratio = (
                c["observed_months"]
                / c["calendar_months"]
            )

            st.progress(
                ratio,
                text=(
                    "Observed calendar coverage: "
                    f"{ratio:.2%}"
                ),
            )

        st.caption(
            f"{c['coverage_status']} · "
            f"Boundary months: {c['boundary_months']} · "
            f"Partial selected months: "
            f"{c['partial_selected_months']}"
        )

        if c["missing_months"] or c["outside_calendar"]:

            st.warning(
                "Missing or unavailable calendar periods "
                "do not represent zero events."
            )


# ============================================================
# Phase 3.5 - Temporal Analysis
# ============================================================

def temporal_view(result, views):

    st.header("Temporal Analysis")

    coverage(
        result["kpi"]["coverage"]
    )

    monthly = result["monthly"]

    yearly = result["yearly"]

    if not result["kpi"]["coverage"]["has_observed_data"]:

        st.info(
            "No observed source data in this period. "
            "Counts and comparisons are unavailable."
        )

    else:

        monthly_rows = monthly.to_dicts()

        yearly_rows = yearly.to_dicts()

        left, right = st.columns(2)

        with left:

            plot(
                views.temporal_monthly(
                    monthly_rows
                ),
                "monthly",
            )

        with right:

            plot(
                views.temporal_yearly(
                    yearly_rows
                ),
                "yearly",
            )

        st.caption(
            "Yellow markers/bars indicate limited "
            "or partial coverage. Annual totals "
            "with incomplete coverage are not "
            "directly comparable."
        )

        left, right = st.columns(2)

        with left:

            plot(
                views.temporal_growth(
                    monthly_rows
                ),
                "growth",
            )

        with right:

            plot(
                views.temporal_moving(
                    monthly_rows,
                    WINDOWS,
                ),
                "moving",
            )

        st.caption(
            "Growth and moving averages use "
            "backend eligibility rules; unavailable "
            "values remain gaps."
        )

    with st.expander("Temporal data preview"):

        table(monthly)

        table(yearly)


# ============================================================
# Phase 3.6 - Distribution and Data Quality
# ============================================================

def distribution_view(
    cache,
    filters,
    exclude,
    views,
):

    st.header("Distribution & Data Quality")

    limit = st.select_slider(
        "Scatter sample limit",
        options=[500, 1000, 2500, 5000],
        value=1000,
        key="dist_sample",
    )

    with st.spinner(
        "Loading bounded distribution results…"
    ):

        result = cache.get_cached_distribution_quality(
            filters,
            exclude_sentinel=exclude,
            limit=limit,
        )

    total = result["quality_source"][
        "total_events"
    ].item()

    st.caption(
        f"Filtered records: {total:,} · "
        "Histograms and boxplots use all eligible "
        "measurements, not the scatter sample."
    )

    if not total:

        st.info(
            "No matching records. "
            "Adjust the global filters."
        )

        return

    # --------------------------------------------------------
    # Magnitude and Depth Distribution
    # --------------------------------------------------------

    for prefix, label in (
        ("magnitude", "Magnitude"),
        ("depth", "Depth (km)"),
    ):

        st.subheader(label)

        left, right = st.columns(2)

        hist = result[f"{prefix}_histogram"]

        cat = result[f"{prefix}_categories"]

        with left:

            if hist.height:

                plot(
                    views.histogram(
                        hist.to_dicts(),
                        label,
                    ),
                    prefix + "_hist",
                )

            else:

                st.info(
                    "No eligible measurements."
                )

        with right:

            plot(
                views.categories(
                    cat.to_dicts(),
                    f"{label} categories "
                    "(all filtered records)",
                ),
                prefix + "_cat",
            )

        # ----------------------------------------------------
        # Population Boxplot
        # ----------------------------------------------------

        row = result[
            f"{prefix}_boxplot"
        ].row(
            0,
            named=True,
        )

        if row["measurement_count"]:

            plot(
                views.boxplot(
                    row,
                    label,
                ),
                prefix + "_box",
            )

            st.caption(
                f"Measurements: "
                f"{row['measurement_count']:,} · "
                f"Filtered-population boxplot outliers: "
                f"{row['boxplot_outlier_records']:,}. "
                "Whiskers are computed by the backend; "
                "individual outlier points are not plotted."
            )

    with st.expander(
        "Distribution Insights",
        expanded=True,
    ):

        for prefix, label in (
            ("magnitude", "Magnitude"),
            ("depth", "Depth"),
        ):

            summary = result[
                f"{prefix}_boxplot"
            ].row(
                0,
                named=True,
            )

            if summary["measurement_count"]:

                unit = " km" if prefix == "depth" else ""

                st.markdown(
                    f"**{label} distribution**"
                )

                st.write(
                    f"The median {label.lower()} is "
                    f"{summary['median']:.2f}{unit}, "
                    f"with the middle 50% of measurements "
                    f"between {summary['q1']:.2f}{unit} "
                    f"and {summary['q3']:.2f}{unit}. "
                    f"These statistics represent "
                    f"{summary['measurement_count']:,} "
                    "eligible measurements."
                )

            else:

                st.info(
                    f"No eligible {label.lower()} "
                    "measurements for this selection."
                )

    # --------------------------------------------------------
    # Magnitude-Depth Relationship
    # --------------------------------------------------------

    sample = result[
        "magnitude_depth_sample"
    ]

    if sample.height:

        plot(
            views.magnitude_depth(
                sample.to_dicts()
            ),
            "mag_depth",
        )

    else:

        st.info(
            "No eligible magnitude-depth pairs."
        )

    st.caption(
        f"Bounded sample: {sample.height:,} records; "
        "not a census."
    )

    # --------------------------------------------------------
    # Data Quality Indicators
    # --------------------------------------------------------

    st.subheader(
        "Data Quality & Reference Outliers"
    )

    plot(
        views.quality(
            result["quality_summary"].to_dicts()
        ),
        "quality",
    )

    st.caption(
        "Quality indicators can overlap. "
        "Their percentages must not be summed."
    )

    # --------------------------------------------------------
    # Reference Outlier Analysis
    # --------------------------------------------------------

    plot(
        views.reference_outliers(
            result["reference_outliers"].to_dicts()
        ),
        "reference_outliers",
    )

    st.caption(
        "Reference outlier status uses fixed "
        "scope-specific Phase 2 thresholds, "
        "not the filtered-population boxplot fences. "
        "All Events retains the original "
        "scope-specific references."
    )

    with st.expander(
        "Reference IQR thresholds & quality summary"
    ):

        table(result["iqr_reference"])

        table(result["quality_summary"])


# ============================================================
# Phase 3.7 - Spatial Analysis
# ============================================================

def spatial_view(
    cache,
    filters,
    exclude,
    views,
):

    st.header("Spatial Analysis")

    left, right = st.columns(2)

    top = left.selectbox(
        "Top region labels",
        [5, 10, 20, 50],
        index=1,
        key="map_top",
    )

    limit = right.select_slider(
        "Point sample limit",
        [500, 1000, 2500, 5000],
        value=1000,
        key="map_limit",
    )

    mode = st.radio(
        "Grid view",
        [
            "Geographic map",
            "Coordinate plot (offline fallback)",
        ],
        horizontal=True,
        key="map_mode",
    )

    with st.spinner(
        "Loading bounded spatial results…"
    ):

        result = cache.get_cached_spatial(
            filters,
            exclude_sentinel=exclude,
            top_n=top,
            limit=limit,
        )

    grid = result["spatial_grid"]

    points = result["spatial_points"]

    regions = result["top_regions"]

    st.caption(
        f"Occupied cells: {grid.height:,} · "
        f"Valid-coordinate records in grid: "
        f"{int(grid['records'].sum() or 0):,} · "
        f"Sample points: {points.height:,}"
    )

    # --------------------------------------------------------
    # Geographic Grid Visualization
    # --------------------------------------------------------

    if grid.height:

        plot(
            views.spatial_grid(
                grid.to_dicts(),
                mode == "Geographic map",
            ),
            "grid",
        )

    else:

        st.info(
            "No matching records with valid coordinates."
        )

    st.caption(
        "Grid markers show counts within 2° × 2° cells, "
        "not events per km² or hazard. "
        "Geographic basemap rendering may require "
        "browser access to Plotly geographic assets; "
        "the coordinate plot uses no basemap."
    )

    # --------------------------------------------------------
    # Top Region Analysis
    # --------------------------------------------------------

    if regions.height:

        plot(
            views.top_regions(
                regions.to_dicts()
            ),
            "top_regions",
        )

    else:

        st.info(
            "No matching region records."
        )

    st.caption(
        "Region labels are derived from catalog "
        "place text, not verified country boundaries."
    )

    # --------------------------------------------------------
    # Event Coordinate Sample
    # --------------------------------------------------------

    if points.height:

        plot(
            views.spatial_points(
                points.to_dicts()
            ),
            "point_sample",
        )

    st.caption(
        "Bounded event-coordinate sample, "
        "not station locations. Sentinel candidates "
        "remain in raw counts."
    )

    # --------------------------------------------------------
    # Spatial Analytical Insights
    # --------------------------------------------------------

    with st.expander(
        "Spatial Insights",
        expanded=True,
    ):

        if regions.height:

            leading_region = regions.row(
                0,
                named=True,
            )

            st.markdown(
                "**Regional concentration**"
            )

            st.write(
                f"{leading_region['region_display']} "
                "has the highest recorded count "
                "among the returned region labels, with "
                f"{leading_region['records']:,} records "
                f"({leading_region['percentage']:.2f}% "
                "of the filtered population). "
                "This does not establish regional "
                "seismic risk."
            )

        if grid.height:

            valid_records = int(
                grid["records"].sum() or 0
            )

            busiest = grid.sort(
                "records",
                descending=True,
            ).row(
                0,
                named=True,
            )

            if valid_records > 0:

                share = (
                    busiest["records"]
                    / valid_records
                    * 100
                )

                st.markdown(
                    "**Geographic concentration**"
                )

                st.write(
                    "The most populated returned "
                    "2° × 2° grid cell is centered at "
                    f"latitude {busiest['latitude_center']:.1f}° "
                    f"and longitude {busiest['longitude_center']:.1f}°, "
                    f"containing {busiest['records']:,} records "
                    f"({share:.2f}% of records represented "
                    "in the grid). These are recorded "
                    "event counts, not hazard estimates "
                    "or area-normalized density."
                )

        if not regions.height and not grid.height:

            st.info(
                "No spatial observations "
                "available for this selection."
            )

    with st.expander(
        "Spatial summary tables"
    ):

        table(regions)

        table(grid.head(100))


# ============================================================
# Phase 3.8 - Data Explorer and CSV Export
# ============================================================

def explorer_view(cache, filters):

    st.header("Data Explorer & CSV Export")

    st.caption(
        "Raw matching records: measurement sentinel "
        "policy does not remove events from "
        "the explorer or export."
    )

    state = st.session_state

    if "ex_active" not in state:

        state["ex_active"] = (
            None,
            100,
            "time",
            "desc",
        )

    if "ex_page" not in state:

        state["ex_page"] = 1

    (
        active_search,
        active_size,
        active_sort,
        active_direction,
    ) = state["ex_active"]

    # --------------------------------------------------------
    # Explorer Search and Sorting
    # --------------------------------------------------------

    with st.form("explorer_search"):

        search = st.text_input(
            "Search place, region or event ID",
            value=active_search or "",
            max_chars=200,
            key="ex_search",
        )

        columns = st.columns(3)

        page_sizes = [
            25,
            50,
            100,
            250,
            500,
        ]

        sort_options = [
            "time",
            "mag",
            "depth",
            "region_label",
            "id",
        ]

        direction_options = [
            "desc",
            "asc",
        ]

        size = columns[0].selectbox(
            "Page size",
            page_sizes,
            index=page_sizes.index(
                active_size
            ),
            key="ex_size",
        )

        sort = columns[1].selectbox(
            "Sort by",
            sort_options,
            index=sort_options.index(
                active_sort
            ),
            key="ex_sort",
        )

        direction = columns[2].selectbox(
            "Order",
            direction_options,
            index=direction_options.index(
                active_direction
            ),
            key="ex_order",
        )

        apply = st.form_submit_button(
            "Apply explorer options"
        )

    if apply:

        new = (
            search.strip() or None,
            size,
            sort,
            direction,
        )

        if new != state["ex_active"]:

            state["ex_active"] = new

            reset_explorer()

    (
        search,
        size,
        sort,
        direction,
    ) = state["ex_active"]

    st.caption(
        f"Applied search: {search or 'All'} · "
        f"{sort} {direction} · "
        f"{size} rows/page"
    )

    args = dict(
        filters=filters,
        search=search,
        sort_by=sort,
        sort_direction=direction,
    )

    # --------------------------------------------------------
    # Backend Pagination Query
    # --------------------------------------------------------

    with st.spinner(
        "Loading current page…"
    ):

        result = cache.get_cached_explorer(
            **args,
            page=state["ex_page"],
            page_size=size,
        )

    info = result["pagination"]

    if info["status"] == "out_of_range":

        state["ex_page"] = 1

        st.rerun()

    st.write(
        info["record_label"]
    )

    st.caption(
        info["page_label"]
    )

    if info["status"] == "empty":

        st.info("No matching records.")

        state.pop(
            "ex_export",
            None,
        )

        return

    # --------------------------------------------------------
    # Data Explorer Table
    # --------------------------------------------------------

    page = result["page_data"]

    display_columns = [
        "id",
        "time_display",
        "type",
        "magnitude_display",
        "magType",
        "depth_display",
        "place_display",
        "region_display",
        "outlier_display",
    ]

    table(
        page.select(display_columns)
    )

    with st.expander(
        "Raw fields on current page"
    ):

        table(page)

    # --------------------------------------------------------
    # Pagination Controls
    # --------------------------------------------------------

    def move(offset):

        state["ex_page"] += offset

    left, middle, right = st.columns(
        [1, 2, 1]
    )

    left.button(
        "Previous page",
        disabled=not info["has_previous"],
        on_click=move,
        args=(-1,),
    )

    right.button(
        "Next page",
        disabled=not info["has_next"],
        on_click=move,
        args=(1,),
    )

    with middle.form("explorer_jump"):

        target = st.number_input(
            "Jump to page",
            min_value=1,
            max_value=max(
                1,
                info["total_pages"],
            ),
            value=state["ex_page"],
            step=1,

            key=(
                f"ex_jump_{state['ex_page']}_"
                f"{info['total_pages']}"
            ),
        )

        if st.form_submit_button(
            "Go to page"
        ):

            state["ex_page"] = int(target)

            st.rerun()

    # --------------------------------------------------------
    # CSV Export Configuration
    # --------------------------------------------------------

    st.subheader(
        "Export matching records"
    )

    columns = st.columns(2)

    max_rows = columns[0].selectbox(
        "Maximum exported rows",
        [
            100,
            1000,
            5000,
            10000,
            50000,
        ],
        index=1,
        key="ex_export_limit",
    )

    mode = columns[1].radio(
        "CSV format",
        [
            "Spreadsheet-safe",
            "Raw",
        ],
        key="ex_export_mode",
    )

    st.caption(
        "Export starts at the first matching record "
        "in applied sort order; not just the current page. "
        "Spreadsheet-safe escapes formula-like text; "
        "raw preserves original fields."
    )

    token = (
        filters,
        search,
        sort,
        direction,
        max_rows,
        mode,
    )

    saved = state.get(
        "ex_export"
    )

    if saved and saved[0] != token:

        state.pop(
            "ex_export",
            None,
        )

    # --------------------------------------------------------
    # On-Demand CSV Preparation
    # --------------------------------------------------------

    if st.button(
        "Prepare CSV",
        type="primary",
    ):

        state.pop(
            "ex_export",
            None,
        )

        with st.spinner(
            "Generating bounded CSV on demand…"
        ):

            export = cache.get_uncached_csv_export(
                **args,
                max_records=max_rows,
            )

            selected = export[
                "spreadsheet_safe"
                if mode == "Spreadsheet-safe"
                else "raw"
            ]

            state["ex_export"] = (
                token,
                selected["data"],
                selected["filename"],
                selected["mime"],
                export["message"],
            )

    # --------------------------------------------------------
    # CSV Download
    # --------------------------------------------------------

    saved = state.get(
        "ex_export"
    )

    if saved:

        st.info(saved[4])

        st.download_button(
            "Download CSV",
            data=saved[1],
            file_name=saved[2],
            mime=saved[3],
            on_click="ignore",
        )

        if st.button(
            "Clear prepared export"
        ):

            state.pop(
                "ex_export",
                None,
            )

            st.rerun()


# ============================================================
# Main Dashboard Application
# ============================================================

def main():

    # --------------------------------------------------------
    # Data Source Configuration
    # --------------------------------------------------------

    from streamlit.errors import StreamlitSecretNotFoundError
    from src.data_source import (
        DataSourceError,
        apply_streamlit_secret_settings,
        resolve_data_source,
    )

    try:
        try:
            secrets = st.secrets
        except StreamlitSecretNotFoundError:
            secrets = {}
        apply_streamlit_secret_settings(secrets)
        data_source = resolve_data_source()
    except DataSourceError as exc:
        st.error("Data source configuration failed.")
        st.exception(exc)
        st.stop()

    if not data_source.is_remote:
        missing = [
            name
            for name in REQUIRED
            if not (PROCESSED / name).is_file()
        ]

        if missing:
            st.error(
                "Missing local processed dataset files: "
                + ", ".join(missing)
            )
            st.stop()

    # --------------------------------------------------------
    # Backend Initialization
    # --------------------------------------------------------

    try:

        from src import cache

        from src import dashboard_views as views

        from src import dashboard_story as story

        from src.queries import (
            QueryFilters,
            validate_filters,
        )

        metadata = cache.get_cached_metadata()

    except Exception as exc:

        st.error(
            "Analytical backend initialization failed."
        )

        st.exception(exc)

        st.stop()

    # --------------------------------------------------------
    # Global Sidebar Filters
    # --------------------------------------------------------

    filters, exclude = sidebar(
        metadata,
        QueryFilters,
        validate_filters,
    )

    # --------------------------------------------------------
    # Dashboard Header
    # --------------------------------------------------------

    st.caption(
        "GLOBAL SEISMIC ANALYTICS · HISTORICAL CATALOG"
    )

    st.title(
        "Global Earthquake Analytics Dashboard"
    )

    st.caption(
        "USGS Global Earthquake Catalog · "
        "Historical records, not a complete census "
        "or hazard prediction."
    )

    try:

        # ----------------------------------------------------
        # Phase 3.4 - Dynamic KPI Cards
        # ----------------------------------------------------

        with st.spinner(
            "Loading overview…"
        ):

            result = cache.get_cached_kpi_temporal(
                filters,
                exclude_sentinel=exclude,
                windows=WINDOWS,
            )

        kpi = result["kpi"]

        st.subheader("Overview")

        for column, row in zip(

            st.columns(4),

            kpi["presentation"].iter_rows(
                named=True
            ),
        ):

            column.metric(
                row["Metric"],
                row["Value"],
                help=row["Note"],
                border=True,
            )

        st.caption(
            f"Period comparison: "
            f"{kpi['current_period_label']} "
            f"vs "
            f"{kpi['previous_period_label']}"
        )

        if not kpi["coverage"]["has_observed_data"]:

            st.warning(
                "No observed catalog coverage "
                "for the selected period."
            )

        elif (
            result["kpi_source"]["kpi"][
                "total_events"
            ] == 0
        ):

            st.info(
                "Observed period, but no records "
                "match these filters."
            )

        st.divider()

        # ----------------------------------------------------
        # Lazy Analytical Section Navigation
        # ----------------------------------------------------

        section = st.radio(
            "Analysis section",
            SECTIONS,
            horizontal=True,
            key="section",
            label_visibility="collapsed",
        )

        if section != "Data Explorer":

            st.session_state.pop(
                "ex_export",
                None,
            )

        if section == SECTIONS[0]:

            temporal_view(
                result,
                views,
            )

            with st.expander(
                "Analytical Insights",
                expanded=True,
            ):

                st.caption(
                    "Insights are generated from the "
                    "currently applied global filters."
                )

                for index, (title, narrative) in enumerate(

                    story.overview_insights(result),

                    start=1,
                ):

                    st.markdown(
                        f"**{index}. {title}**"
                    )

                    st.write(narrative)

        elif section == SECTIONS[1]:

            distribution_view(
                cache,
                filters,
                exclude,
                views,
            )

        elif section == SECTIONS[2]:

            spatial_view(
                cache,
                filters,
                exclude,
                views,
            )

        elif section == SECTIONS[3]:

            explorer_view(
                cache,
                filters,
            )

        elif section == SECTIONS[4]:

            story.render_model(
                ROOT,
                data_source=cache.DATA_SOURCE,
            )


        # ----------------------------------------------------
        # Backend Integration Diagnostics
        # ----------------------------------------------------

        with st.expander(
            "Backend Integration Diagnostics"
        ):

            info = cache.get_cache_info()

            st.json(
                {
                    "active_filters": {

                        key: (
                            value.isoformat()
                            if isinstance(value, date)
                            else value
                        )

                        for key, value
                        in asdict(filters).items()
                    },

                    "exclude_sentinel": exclude,

                    "coverage": kpi["coverage"],

                    "runtime_profile": (
                        info["runtime_profile"]
                    ),

                    "data_source": (
                        info["data_source"]
                    ),

                    "fingerprints": (
                        info["fingerprints"]
                    ),

                    "miss_counts": (
                        info["miss_counts"]
                    ),
                }
            )

    except Exception as exc:

        st.error(
            "Unable to render this analytical section. "
            "Check the selected filters or "
            "backend diagnostics."
        )

        st.exception(exc)

    # --------------------------------------------------------
    # Application Footer
    # --------------------------------------------------------

    st.divider()

    st.caption(
        "Analisis Big Data 2026 · "
        "DuckDB · Polars · Parquet · "
        f"Streamlit · Plotly · v{APP_VERSION}"
    )


# ============================================================
# Application Entry Point
# ============================================================

if __name__ == "__main__":

    main()
