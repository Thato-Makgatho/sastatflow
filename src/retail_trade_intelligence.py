"""Retail Trade Intelligence module for SAStatFlow."""

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = (
    ROOT / "data" / "processed" / "retail_trade" / "analysis_202609"
)

VISUALISATION_DIR = (
    ROOT / "reports" / "retail_trade" / "202609" / "visualisations"
)

FILES = {
    "derived": "retail_trade_sales_derived.csv",
    "latest": "latest_sector_performance_202609.csv",
    "aggregate": "latest_aggregate_indicators_202609.csv",
    "monthly": "historical_sector_monthly_comparison.csv",
    "annual": "historical_sector_annual_growth.csv",
    "volatility": "historical_sector_growth_volatility.csv",
    "long_run": "historical_sector_long_run_ranking.csv",
    "robustness": "sector_robustness_metrics.csv",
    "covid": "covid_shock_observations.csv",
}

REQUIRED_COLUMNS = {
    "derived": [
        "reference_period",
        "series_code",
        "classification_type",
        "industry_category",
        "price_basis",
        "adjustment_status",
        "value",
        "mom_growth_pct",
        "yoy_growth_pct",
    ],
    "latest": [
        "industry_category",
        "constant_price_yoy_pct",
        "current_price_yoy_pct",
        "constant_price_mom_pct",
        "current_price_mom_pct",
        "reference_period",
        "constant_price_yoy_rank",
    ],
    "aggregate": [
        "series_code",
        "price_basis",
        "adjustment_status",
        "latest_yoy_growth_pct",
        "latest_mom_growth_pct",
        "reference_period",
    ],
    "monthly": [
        "reference_period",
        "industry_category",
        "current_price_sales_r_million",
        "constant_price_sales_r_million",
        "current_price_yoy_growth_pct",
        "constant_price_yoy_growth_pct",
    ],
    "annual": [
        "year",
        "industry_category",
        "coverage_months",
        "average_constant_price_sales_r_million",
        "constant_price_annual_growth_pct",
    ],
    "volatility": [
        "industry_category",
        "price_basis",
        "growth_type",
        "observations",
        "mean_pct",
        "median_pct",
        "sample_std_dev_pp",
    ],
    "long_run": [
        "industry_category",
        "mean_monthly_yoy_growth_pct",
        "median_monthly_yoy_growth_pct",
        "sample_std_dev_pp",
        "long_run_growth_rank",
    ],
    "robustness": [
        "industry_category",
        "full_yoy_observations",
        "mean_monthly_yoy_growth_pct",
        "median_monthly_yoy_growth_pct",
        "sample_std_dev_pp",
        "sensitivity_observations",
        "mean_excluding_april_2020_and_2021_pct",
        "median_excluding_april_2020_and_2021_pct",
        "std_dev_excluding_april_2020_and_2021_pp",
        "real_sales_cagr_2008_2025_pct",
        "sensitivity_exclusion",
        "real_sales_cagr_rank",
    ],
    "covid": [
        "industry_category",
        "reference_period",
        "previous_year_period",
        "previous_year_constant_price_sales_r_million",
        "current_constant_price_sales_r_million",
        "reported_yoy_growth_pct",
        "recalculated_yoy_from_displayed_sales_pct",
    ],
}


SHORT_NAMES = {
    "Retailers in textiles,clothing,footwear and leather goods":
        "Textiles, clothing and footwear",

    "Retailers in household furniture,appliances and equipment":
        "Household furniture and appliances",

    "Retailers in pharmaceutical and medical goods,cosmetics and toiletries":
        "Pharmaceuticals and medical goods",

    "Retailers of food, beverages and tobacco in specialised stores":
        "Food and specialised stores",

    "Retailers in hardware,paint and glass":
        "Hardware, paint and glass",

    "General dealers":
        "General dealers",

    "All other retailers":
        "All other retailers",
}


CHARTS = [
    (
        "01_long_run_constant_price_sales_index.png",
        "Long-run constant-price sales index",
    ),
    (
        "02_sector_real_sales_cagr_ranking.png",
        "Real-sales CAGR ranking, 2008–2025",
    ),
    (
        "03_latest_sector_growth_september_2026.png",
        "September 2026 sector performance",
    ),
    (
        "04_april_covid_shock_index.png",
        "April 2020 shock and April 2021 recovery",
    ),
    (
        "05_growth_volatility_sensitivity.png",
        "Growth-volatility sensitivity comparison",
    ),
]


@st.cache_data(show_spinner=False)
def load_retail_data() -> dict:
    """Load the existing analytical CSV outputs."""

    loaded = {}

    for key, filename in FILES.items():

        path = DATA_DIR / filename

        if not path.is_file():
            raise FileNotFoundError(
                f"Required analytical file was not found: {path}"
            )

        dataframe = pd.read_csv(
            path,
            encoding="utf-8-sig",
        )

        if dataframe.empty:
            raise ValueError(
                f"Analytical file is empty: {filename}"
            )

        loaded[key] = dataframe

    return loaded


def validate_retail_data(data: dict) -> list[str]:
    """Check that the analytical files have the expected schemas."""

    problems = []

    for dataset_name, required in REQUIRED_COLUMNS.items():

        dataframe = data.get(dataset_name)

        if dataframe is None:
            problems.append(
                f"Dataset missing from loader: {dataset_name}"
            )
            continue

        missing = sorted(
            set(required) - set(dataframe.columns)
        )

        if missing:
            problems.append(
                f"{dataset_name}: missing columns {missing}"
            )

    return problems


def format_pct(value) -> str:
    """Format a percentage while handling missing values."""

    if pd.isna(value):
        return "Not available"

    return f"{float(value):+.2f}%"


def format_number(value, decimals: int = 2) -> str:
    """Format a numeric value while handling missing values."""

    if pd.isna(value):
        return "Not available"

    return f"{float(value):,.{decimals}f}"


def render_overview(data: dict) -> None:

    derived = data["derived"]
    monthly = data["monthly"]
    latest = data["latest"]
    aggregate = data["aggregate"]
    robustness = data["robustness"]

    latest_period = (
        latest["reference_period"].dropna().astype(str).max()
    )

    first_period = (
        derived["reference_period"].dropna().astype(str).min()
    )

    last_period = (
        derived["reference_period"].dropna().astype(str).max()
    )

    series_count = derived["series_code"].nunique()
    sector_count = latest["industry_category"].nunique()
    monthly_count = monthly["reference_period"].nunique()

    st.subheader("Retail trade statistical overview")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Latest reporting period",
        latest_period,
    )

    col2.metric(
        "Derived observations",
        f"{len(derived):,}",
    )

    col3.metric(
        "Statistical series",
        f"{series_count:,}",
    )

    col4.metric(
        "Retail industries",
        f"{sector_count:,}",
    )

    st.caption(
        f"Derived series coverage: {first_period} to {last_period}. "
        f"Historical sector comparison: {monthly_count} monthly periods."
    )

    st.divider()

    st.markdown("**Aggregate retail trade indicator**")

    total_series = aggregate.loc[
        aggregate["series_code"].astype(str).eq("con_act")
    ].copy()

    if not total_series.empty:

        total_series = total_series.sort_values("reference_period")
        total = total_series.iloc[-1]

        a, b, c = st.columns(3)

        a.metric(
            "Total retail trade — year-on-year",
            format_pct(total["latest_yoy_growth_pct"]),
        )

        b.metric(
            "Total retail trade — month-on-month",
            format_pct(total["latest_mom_growth_pct"]),
        )

        c.metric(
            "Aggregate series period",
            str(total["reference_period"]),
        )

        st.caption(
            "Aggregate series: con_act. This is the total, "
            "constant-price, actual-values series. "
            "A month-on-month rate is shown only when supplied."
        )

    else:
        st.info(
            "The con_act aggregate series was not found in the "
            "latest aggregate indicators."
        )

    st.divider()

    st.markdown("**Long-run real-sales performance**")

    ranked = robustness.sort_values(
        "real_sales_cagr_2008_2025_pct",
        ascending=False,
    )

    if not ranked.empty:

        leader = ranked.iloc[0]
        lowest = ranked.iloc[-1]

        left, right = st.columns(2)

        left.metric(
            "Highest real-sales CAGR",
            format_pct(leader["real_sales_cagr_2008_2025_pct"]),
            help="Compound annual growth rate, 2008–2025.",
        )

        left.caption(
            SHORT_NAMES.get(
                leader["industry_category"],
                leader["industry_category"],
            )
        )

        right.metric(
            "Lowest real-sales CAGR",
            format_pct(lowest["real_sales_cagr_2008_2025_pct"]),
            help="Compound annual growth rate, 2008–2025.",
        )

        right.caption(
            SHORT_NAMES.get(
                lowest["industry_category"],
                lowest["industry_category"],
            )
        )

        display = ranked[
            [
                "real_sales_cagr_rank",
                "industry_category",
                "real_sales_cagr_2008_2025_pct",
                "2008_average_real_sales_r_million",
                "2025_average_real_sales_r_million",
            ]
        ].rename(
            columns={
                "real_sales_cagr_rank": "Rank",
                "industry_category": "Industry",
                "real_sales_cagr_2008_2025_pct": "Real-sales CAGR (%)",
                "2008_average_real_sales_r_million": "2008 average sales (R million)",
                "2025_average_real_sales_r_million": "2025 average sales (R million)",
            }
        )

        st.dataframe(
            display,
            width="stretch",
            hide_index=True,
        )

    st.info(
        "SAStatFlow is an independent portfolio prototype using "
        "Stats SA P6242.1 data. It is not connected to Stats SA "
        "internal systems and does not contain confidential survey microdata."
    )

    with st.expander("Independent validation evidence"):

        report_files = [
            (
                "Transformation validation",
                DATA_DIR / "transformation_validation_summary.txt",
            ),
            (
                "Robustness validation",
                DATA_DIR / "robustness_validation_report.txt",
            ),
        ]

        for title, path in report_files:

            st.markdown(f"**{title}**")

            if path.is_file():
                st.code(
                    path.read_text(encoding="utf-8"),
                    language="text",
                )
            else:
                st.warning(f"Validation report not found: {path.name}")


def render_sector_performance(data: dict) -> None:

    latest = data["latest"].copy()

    st.subheader("Latest retail industry performance")

    latest = latest.sort_values(
        "constant_price_yoy_rank",
        ascending=True,
    )

    display = latest[
        [
            "constant_price_yoy_rank",
            "industry_category",
            "constant_price_yoy_pct",
            "current_price_yoy_pct",
            "constant_price_mom_pct",
            "current_price_mom_pct",
        ]
    ].rename(
        columns={
            "constant_price_yoy_rank": "Real-growth rank",
            "industry_category": "Industry",
            "constant_price_yoy_pct": "Real YoY growth (%)",
            "current_price_yoy_pct": "Nominal YoY growth (%)",
            "constant_price_mom_pct": "Real MoM growth (%)",
            "current_price_mom_pct": "Nominal MoM growth (%)",
        }
    )

    st.dataframe(
        display,
        width="stretch",
        hide_index=True,
    )

    chart_data = latest[
        [
            "industry_category",
            "constant_price_yoy_pct",
            "current_price_yoy_pct",
        ]
    ].melt(
        id_vars="industry_category",
        var_name="price_basis",
        value_name="growth_pct",
    )

    chart_data["industry"] = chart_data["industry_category"].map(
        lambda name: SHORT_NAMES.get(name, name)
    )

    chart_data["price_basis"] = chart_data["price_basis"].map(
        {
            "constant_price_yoy_pct": "Constant-price growth",
            "current_price_yoy_pct": "Current-price growth",
        }
    )

    figure = px.bar(
        chart_data,
        x="growth_pct",
        y="industry",
        color="price_basis",
        barmode="group",
        orientation="h",
        title="Year-on-year sector growth: constant versus current prices",
        labels={
            "growth_pct": "Year-on-year growth (%)",
            "industry": "Industry",
            "price_basis": "Price basis",
        },
        template="plotly_white",
    )

    figure.update_layout(
        legend_title_text="",
        height=540,
    )

    figure.update_yaxes(autorange="reversed")

    st.plotly_chart(
        figure,
        width="stretch",
    )

    st.caption(
        "Constant-price growth measures volume-related sales growth. "
        "Current-price growth reflects sales at current prices. "
        "Their difference is not a direct inflation measure."
    )


def render_historical_analysis(data: dict) -> None:

    monthly = data["monthly"].copy()
    annual = data["annual"].copy()

    st.subheader("Historical monthly sector analysis")

    monthly["date"] = pd.to_datetime(
        monthly["reference_period"].astype(str) + "-01",
        errors="coerce",
    )

    industries = sorted(
        monthly["industry_category"].dropna().unique().tolist()
    )

    selected_industries = st.multiselect(
        "Select industries",
        options=industries,
        default=industries,
        format_func=lambda value: SHORT_NAMES.get(value, value),
        key="rti_historical_industries",
    )

    measure_options = {
        "Real sales — constant prices (R million)":
            "constant_price_sales_r_million",

        "Nominal sales — current prices (R million)":
            "current_price_sales_r_million",

        "Real year-on-year growth (%)":
            "constant_price_yoy_growth_pct",

        "Nominal year-on-year growth (%)":
            "current_price_yoy_growth_pct",
    }

    selected_measure = st.selectbox(
        "Historical measure",
        options=list(measure_options.keys()),
        key="rti_historical_measure",
    )

    if selected_industries:

        selected_column = measure_options[selected_measure]

        plot_data = monthly.loc[
            monthly["industry_category"].isin(selected_industries)
        ].copy()

        plot_data["industry"] = plot_data["industry_category"].map(
            lambda name: SHORT_NAMES.get(name, name)
        )

        figure = px.line(
            plot_data,
            x="date",
            y=selected_column,
            color="industry",
            title=selected_measure,
            labels={
                "date": "Reference period",
                selected_column: selected_measure,
                "industry": "Industry",
            },
            template="plotly_white",
        )

        figure.update_layout(height=560)

        st.plotly_chart(
            figure,
            width="stretch",
        )

    else:
        st.info("Select at least one industry to display the chart.")

    st.divider()

    st.subheader("Annual sector growth")

    annual["year_number"] = pd.to_numeric(
        annual["year"],
        errors="coerce",
    )

    annual["coverage_number"] = pd.to_numeric(
        annual["coverage_months"],
        errors="coerce",
    )

    annual["constant_price_annual_growth_pct"] = pd.to_numeric(
        annual["constant_price_annual_growth_pct"],
        errors="coerce",
    )

    complete_years = annual.loc[
        annual["coverage_number"].eq(12)
        & annual["constant_price_annual_growth_pct"].notna(),
        "year_number",
    ].dropna()

    available_years = sorted(
        complete_years.astype(int).unique().tolist()
    )

    if available_years:

        selected_year = st.selectbox(
            "Select a complete calendar year",
            options=available_years,
            index=len(available_years) - 1,
            key="rti_annual_year",
        )

        annual_selected = annual.loc[
            annual["year_number"].eq(selected_year)
            & annual["constant_price_annual_growth_pct"].notna()
        ].copy()

        annual_selected["industry"] = annual_selected[
            "industry_category"
        ].map(
            lambda name: SHORT_NAMES.get(name, name)
        )

        annual_selected = annual_selected.sort_values(
            "constant_price_annual_growth_pct",
            ascending=True,
        )

        figure = px.bar(
            annual_selected,
            x="constant_price_annual_growth_pct",
            y="industry",
            orientation="h",
            title=f"Real annual sales growth by industry — {selected_year}",
            labels={
                "constant_price_annual_growth_pct": "Annual growth (%)",
                "industry": "Industry",
            },
            template="plotly_white",
        )

        figure.update_layout(height=460)
        figure.update_yaxes(autorange="reversed")

        st.plotly_chart(
            figure,
            width="stretch",
        )

        st.dataframe(
            annual_selected[
                [
                    "industry_category",
                    "coverage_months",
                    "average_constant_price_sales_r_million",
                    "constant_price_annual_growth_pct",
                ]
            ].rename(
                columns={
                    "industry_category": "Industry",
                    "coverage_months": "Months covered",
                    "average_constant_price_sales_r_million":
                        "Average real sales (R million)",
                    "constant_price_annual_growth_pct":
                        "Annual real-sales growth (%)",
                }
            ),
            width="stretch",
            hide_index=True,
        )

    else:
        st.warning(
            "No complete calendar years with annual growth figures were found."
        )

    st.caption(
        "Annual growth comparisons use complete calendar years. "
        "Partial-year observations are not presented as full-year growth."
    )


def render_robustness_analysis(data: dict) -> None:

    robustness = data["robustness"].copy()

    st.subheader("Long-run growth robustness")

    ranked = robustness.sort_values(
        "real_sales_cagr_2008_2025_pct",
        ascending=False,
    )

    ranking_figure = px.bar(
        ranked,
        x="real_sales_cagr_2008_2025_pct",
        y="industry_category",
        orientation="h",
        title="Real-sales compound annual growth rate, 2008–2025",
        labels={
            "real_sales_cagr_2008_2025_pct": "CAGR (%)",
            "industry_category": "Industry",
        },
        template="plotly_white",
    )

    ranking_figure.update_layout(height=470)
    ranking_figure.update_yaxes(
        categoryorder="array",
        categoryarray=ranked["industry_category"].tolist(),
        autorange="reversed",
    )

    st.plotly_chart(
        ranking_figure,
        width="stretch",
    )

    st.caption(
        "CAGR is calculated using annual average constant-price sales "
        "in 2008 and 2025 over a 17-year interval."
    )

    st.divider()

    st.subheader("Mean, median and sensitivity comparison")

    comparison = robustness[
        [
            "industry_category",
            "mean_monthly_yoy_growth_pct",
            "median_monthly_yoy_growth_pct",
            "mean_excluding_april_2020_and_2021_pct",
        ]
    ].melt(
        id_vars="industry_category",
        var_name="statistic",
        value_name="growth_pct",
    )

    comparison["statistic"] = comparison["statistic"].map(
        {
            "mean_monthly_yoy_growth_pct": "Full-sample mean",
            "median_monthly_yoy_growth_pct": "Full-sample median",
            "mean_excluding_april_2020_and_2021_pct":
                "Mean excluding April 2020 and April 2021",
        }
    )

    comparison["industry"] = comparison["industry_category"].map(
        lambda name: SHORT_NAMES.get(name, name)
    )

    figure = px.bar(
        comparison,
        x="growth_pct",
        y="industry",
        color="statistic",
        barmode="group",
        orientation="h",
        title="Sensitivity of mean and median monthly real growth",
        labels={
            "growth_pct": "Monthly year-on-year growth (%)",
            "industry": "Industry",
            "statistic": "Statistic",
        },
        template="plotly_white",
    )

    figure.update_layout(height=570, legend_title_text="")
    figure.update_yaxes(autorange="reversed")

    st.plotly_chart(
        figure,
        width="stretch",
    )

    st.divider()

    st.subheader("Growth-volatility sensitivity")

    volatility = robustness[
        [
            "industry_category",
            "sample_std_dev_pp",
            "std_dev_excluding_april_2020_and_2021_pp",
        ]
    ].melt(
        id_vars="industry_category",
        var_name="sample",
        value_name="standard_deviation",
    )

    volatility["sample"] = volatility["sample"].map(
        {
            "sample_std_dev_pp": "Full sample",
            "std_dev_excluding_april_2020_and_2021_pp":
                "Excluding April 2020 and April 2021",
        }
    )

    volatility["industry"] = volatility["industry_category"].map(
        lambda name: SHORT_NAMES.get(name, name)
    )

    figure = px.bar(
        volatility,
        x="standard_deviation",
        y="industry",
        color="sample",
        barmode="group",
        orientation="h",
        title="Sample standard deviation of monthly year-on-year growth",
        labels={
            "standard_deviation": "Standard deviation (percentage points)",
            "industry": "Industry",
            "sample": "Sample",
        },
        template="plotly_white",
    )

    figure.update_layout(height=560, legend_title_text="")
    figure.update_yaxes(autorange="reversed")

    st.plotly_chart(
        figure,
        width="stretch",
    )

    display = ranked[
        [
            "industry_category",
            "full_yoy_observations",
            "sensitivity_observations",
            "mean_monthly_yoy_growth_pct",
            "median_monthly_yoy_growth_pct",
            "mean_excluding_april_2020_and_2021_pct",
            "sample_std_dev_pp",
            "std_dev_excluding_april_2020_and_2021_pp",
            "real_sales_cagr_2008_2025_pct",
            "real_sales_cagr_rank",
        ]
    ].rename(
        columns={
            "industry_category": "Industry",
            "full_yoy_observations": "Full observations",
            "sensitivity_observations": "Sensitivity observations",
            "mean_monthly_yoy_growth_pct": "Full mean (%)",
            "median_monthly_yoy_growth_pct": "Full median (%)",
            "mean_excluding_april_2020_and_2021_pct":
                "Sensitivity mean (%)",
            "sample_std_dev_pp": "Full standard deviation (pp)",
            "std_dev_excluding_april_2020_and_2021_pp":
                "Sensitivity standard deviation (pp)",
            "real_sales_cagr_2008_2025_pct": "Real-sales CAGR (%)",
            "real_sales_cagr_rank": "CAGR rank",
        }
    )

    st.subheader("Robustness metrics")

    st.dataframe(
        display,
        width="stretch",
        hide_index=True,
    )

    st.warning(
        "The sensitivity test excludes only April 2020 and April 2021 "
        "from the monthly year-on-year growth observations. "
        "It is a diagnostic comparison, not a formal COVID adjustment. "
        "The original observations remain in the full sample."
    )

    st.caption(
        "Full-sample count: 213 growth observations per industry. "
        "Sensitivity count: 211 observations per industry."
    )


def render_covid_analysis(data: dict) -> None:

    shocks = data["covid"].copy()

    st.subheader("April 2020 shock and April 2021 comparison")

    shocks["period_label"] = shocks["reference_period"].map(
        {
            "2020-04": "April 2020",
            "2021-04": "April 2021",
        }
    )

    shocks["industry"] = shocks["industry_category"].map(
        lambda name: SHORT_NAMES.get(name, name)
    )

    figure = px.bar(
        shocks,
        x="reported_yoy_growth_pct",
        y="industry",
        color="period_label",
        barmode="group",
        orientation="h",
        title="Observed April year-on-year growth by retail industry",
        labels={
            "reported_yoy_growth_pct": "Year-on-year growth (%)",
            "industry": "Industry",
            "period_label": "Reference period",
        },
        template="plotly_white",
    )

    figure.update_layout(height=550, legend_title_text="")
    figure.update_yaxes(autorange="reversed")

    st.plotly_chart(
        figure,
        width="stretch",
    )

    display = shocks[
        [
            "industry_category",
            "reference_period",
            "previous_year_period",
            "previous_year_constant_price_sales_r_million",
            "current_constant_price_sales_r_million",
            "reported_yoy_growth_pct",
            "recalculated_yoy_from_displayed_sales_pct",
        ]
    ].rename(
        columns={
            "industry_category": "Industry",
            "reference_period": "Reference period",
            "previous_year_period": "Comparison period",
            "previous_year_constant_price_sales_r_million":
                "Previous-year sales (R million)",
            "current_constant_price_sales_r_million":
                "Current sales (R million)",
            "reported_yoy_growth_pct": "Reported YoY growth (%)",
            "recalculated_yoy_from_displayed_sales_pct":
                "Recalculated YoY growth (%)",
        }
    )

    st.dataframe(
        display,
        width="stretch",
        hide_index=True,
    )

    st.info(
        "The April observations illustrate the exceptional decline "
        "and subsequent rebound in retail sales around the COVID-19 "
        "lockdown period. This comparison is descriptive; it is not "
        "a causal estimate of the lockdown's impact."
    )


def render_visualisations() -> None:

    st.subheader("Validated retail trade visualisations")

    columns = st.columns(2)

    for index, (filename, caption) in enumerate(CHARTS):

        path = VISUALISATION_DIR / filename

        with columns[index % 2]:

            if path.is_file():

                st.image(
                    str(path),
                    caption=caption,
                    width="stretch",
                )

            else:
                st.warning(
                    f"Visualisation file not found: {filename}"
                )


def render_data_explorer(data: dict) -> None:

    dataset_options = {
        "Derived monthly series — all observations": "derived",
        "Latest sector performance": "latest",
        "Latest aggregate indicators": "aggregate",
        "Historical monthly sector comparison": "monthly",
        "Historical annual sector growth": "annual",
        "Historical growth volatility": "volatility",
        "Historical long-run sector ranking": "long_run",
        "Robustness metrics": "robustness",
        "April COVID-period observations": "covid",
    }

    st.subheader("Analytical data explorer")

    selected_label = st.selectbox(
        "Select a dataset",
        options=list(dataset_options.keys()),
    )

    selected_key = dataset_options[selected_label]
    dataframe = data[selected_key]

    st.caption(
        f"{len(dataframe):,} records | "
        f"{len(dataframe.columns):,} variables"
    )

    preview_limit = min(len(dataframe), 1000)

    st.dataframe(
        dataframe.head(preview_limit),
        width="stretch",
        hide_index=True,
        height=460,
    )

    if len(dataframe) > preview_limit:
        st.caption(
            f"Showing the first {preview_limit:,} records. "
            "The download contains the complete dataset."
        )

    download_data = dataframe.to_csv(
        index=False
    ).encode("utf-8-sig")

    filename = FILES[selected_key]

    st.download_button(
        label="Download complete dataset as CSV",
        data=download_data,
        file_name=filename,
        mime="text/csv",
        key=f"rti_download_{selected_key}",
    )


def render_retail_trade_intelligence() -> None:
    """Render the dedicated Retail Trade Intelligence page."""

    st.title("Retail Trade Intelligence")

    st.caption(
        "Stats SA P6242.1 | Retail trade sales | September 2026 release"
    )

    try:
        data = load_retail_data()

    except (FileNotFoundError, ValueError, pd.errors.ParserError) as exc:
        st.error(
            "The Retail Trade Intelligence datasets could not be loaded."
        )
        st.exception(exc)
        st.caption(
            f"Expected analytical data directory: {DATA_DIR}"
        )
        return

    problems = validate_retail_data(data)

    if problems:

        st.error(
            "The analytical data did not pass the dashboard schema checks."
        )

        for problem in problems:
            st.write(f"- {problem}")

        st.caption(
            "The underlying CSV files have not been modified."
        )
        return

    st.success(
        "Analytical datasets loaded and required column checks passed."
    )

    tabs = st.tabs(
        [
            "Overview",
            "Sector Performance",
            "Historical Analysis",
            "Robustness",
            "COVID-period Analysis",
            "Visualisations",
            "Data Explorer",
        ]
    )

    with tabs[0]:
        render_overview(data)

    with tabs[1]:
        render_sector_performance(data)

    with tabs[2]:
        render_historical_analysis(data)

    with tabs[3]:
        render_robustness_analysis(data)

    with tabs[4]:
        render_covid_analysis(data)

    with tabs[5]:
        render_visualisations()

    with tabs[6]:
        render_data_explorer(data)
