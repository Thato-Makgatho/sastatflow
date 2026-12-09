from pathlib import Path
from collections import defaultdict
from datetime import datetime
import csv

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.dates as mdates


ROOT = Path(__file__).resolve().parent

DATA_DIR = (
    ROOT / "data/processed/retail_trade/analysis_202609"
)

OUTPUT_DIR = (
    ROOT / "reports/retail_trade/202609/visualisations"
)

MONTHLY_FILE = DATA_DIR / "historical_sector_monthly_comparison.csv"
METRICS_FILE = DATA_DIR / "sector_robustness_metrics.csv"
LATEST_FILE = DATA_DIR / "latest_sector_performance_202609.csv"

CHARTS = [
    "01_long_run_constant_price_sales_index.png",
    "02_sector_real_sales_cagr_ranking.png",
    "03_latest_sector_growth_september_2026.png",
    "04_april_covid_shock_index.png",
    "05_growth_volatility_sensitivity.png",
]

EXPECTED_INDUSTRIES = 7
EXPECTED_MONTHLY_ROWS = 1575
LATEST_PERIOD = "2026-09"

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


def read_csv(path):
    if not path.is_file():
        raise FileNotFoundError(f"Required input missing: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def require_columns(records, required, filename):
    if not records:
        raise ValueError(f"Empty input file: {filename}")

    missing = set(required) - set(records[0].keys())

    if missing:
        raise ValueError(
            f"Missing columns in {filename}: {sorted(missing)}"
        )


def save_chart(fig, filename):
    path = OUTPUT_DIR / filename

    fig.savefig(
        path,
        dpi=240,
        bbox_inches="tight",
        facecolor="white"
    )

    plt.close(fig)

    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Chart generation failed: {filename}")

    print(f"CREATED | {filename} | {path.stat().st_size:,} bytes")


def date_from_period(period):
    return datetime.strptime(period, "%Y-%m")


def main():

    print("=" * 75)
    print("SASTATFLOW - RETAIL TRADE VISUALISATION ENGINE")
    print("=" * 75)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("\n[1] INPUT VERIFICATION")

    monthly = read_csv(MONTHLY_FILE)
    metrics = read_csv(METRICS_FILE)
    latest = read_csv(LATEST_FILE)

    require_columns(
        monthly,
        [
            "reference_period",
            "industry_category",
            "constant_price_sales_r_million",
        ],
        MONTHLY_FILE.name
    )

    require_columns(
        metrics,
        [
            "industry_category",
            "real_sales_cagr_2008_2025_pct",
            "sample_std_dev_pp",
            "std_dev_excluding_april_2020_and_2021_pp",
        ],
        METRICS_FILE.name
    )

    require_columns(
        latest,
        [
            "industry_category",
            "constant_price_yoy_pct",
            "current_price_yoy_pct",
            "reference_period",
        ],
        LATEST_FILE.name
    )

    if len(monthly) != EXPECTED_MONTHLY_ROWS:
        raise ValueError(
            f"Expected {EXPECTED_MONTHLY_ROWS} monthly records; "
            f"found {len(monthly)}."
        )

    monthly_by_industry = defaultdict(dict)

    for row in monthly:

        industry = row["industry_category"]
        period = row["reference_period"]

        if period in monthly_by_industry[industry]:
            raise ValueError(
                f"Duplicate observation: {industry}, {period}"
            )

        monthly_by_industry[industry][period] = float(
            row["constant_price_sales_r_million"]
        )

    if len(monthly_by_industry) != EXPECTED_INDUSTRIES:
        raise ValueError("Unexpected industry count.")

    for industry, observations in monthly_by_industry.items():

        if len(observations) != 225:
            raise ValueError(
                f"Unexpected monthly coverage: {industry}"
            )

        if len(SHORT_NAMES.get(industry, "")) == 0:
            raise ValueError(
                f"Missing display label: {industry}"
            )

    if len(metrics) != EXPECTED_INDUSTRIES:
        raise ValueError("Unexpected robustness metrics count.")

    if len(latest) != EXPECTED_INDUSTRIES:
        raise ValueError("Unexpected latest sector count.")

    for row in latest:
        if row["reference_period"] != LATEST_PERIOD:
            raise ValueError(
                f"Unexpected latest period: {row['industry_category']}"
            )

    print(f"Monthly observations: {len(monthly):,}")
    print(f"Industries: {len(monthly_by_industry)}")
    print(f"Robustness metrics: {len(metrics)}")
    print(f"Latest-period records: {len(latest)}")
    print("Input checks: PASSED")

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.titlesize": 14,
        "axes.labelsize": 10,
        "figure.titlesize": 17,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "grid.linestyle": "--",
    })

    # --------------------------------------------------
    # CHART 1: LONG-RUN CONSTANT-PRICE SALES INDEX
    # --------------------------------------------------

    print("\n[2] LONG-RUN CONSTANT-PRICE SALES INDEX")

    fig, ax = plt.subplots(figsize=(15, 8))

    colors = plt.cm.tab10.colors

    for position, industry in enumerate(
        sorted(monthly_by_industry)
    ):

        observations = monthly_by_industry[industry]

        periods = sorted(
            observations,
            key=date_from_period
        )

        baseline_values = [
            observations[period]
            for period in periods
            if period.startswith("2008-")
        ]

        if len(baseline_values) != 12:
            raise ValueError(
                f"2008 baseline incomplete: {industry}"
            )

        baseline = sum(baseline_values) / len(baseline_values)

        if baseline <= 0:
            raise ValueError(f"Invalid baseline: {industry}")

        dates = [date_from_period(p) for p in periods]

        indexed_values = [
            observations[p] / baseline * 100
            for p in periods
        ]

        ax.plot(
            dates,
            indexed_values,
            linewidth=1.8,
            color=colors[position],
            label=SHORT_NAMES[industry]
        )

    ax.axhline(
        100,
        color="black",
        linewidth=1,
        linestyle=":",
        label="2008 baseline"
    )

    ax.set_title(
        "South African Retail Trade: Long-run Sector Performance",
        loc="left",
        fontweight="bold",
        pad=18
    )

    ax.set_xlabel("Reference period")
    ax.set_ylabel("Constant-price sales index (2008 average = 100)")

    ax.xaxis.set_major_locator(mdates.YearLocator(base=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

    ax.legend(
        loc="upper left",
        bbox_to_anchor=(1.01, 1),
        frameon=False
    )

    ax.grid(axis="y")
    ax.grid(axis="x", visible=False)

    fig.text(
        0.02,
        0.015,
        "Source: Stats SA P6242.1. "
        "Seasonally adjusted constant-price industry sales. "
        "Each industry is indexed to its own 2008 average.",
        fontsize=8
    )

    fig.tight_layout(rect=[0, 0.05, 0.84, 1])

    save_chart(
        fig,
        CHARTS[0]
    )

    # --------------------------------------------------
    # CHART 2: SECTOR REAL-SALES CAGR RANKING
    # --------------------------------------------------

    print("\n[3] SECTOR REAL-SALES CAGR RANKING")

    ranking = sorted(
        metrics,
        key=lambda row: float(
            row["real_sales_cagr_2008_2025_pct"]
        )
    )

    labels = [
        SHORT_NAMES[row["industry_category"]]
        for row in ranking
    ]

    values = [
        float(row["real_sales_cagr_2008_2025_pct"])
        for row in ranking
    ]

    fig, ax = plt.subplots(figsize=(12, 7))

    bars = ax.barh(
        labels,
        values,
        color="steelblue",
        height=0.65
    )

    ax.axvline(
        0,
        color="black",
        linewidth=0.9
    )

    ax.set_title(
        "Average Annual Growth in Constant-price Retail Sales",
        loc="left",
        fontweight="bold",
        pad=18
    )

    ax.set_xlabel("Compound annual growth rate (%)")

    for bar, value in zip(bars, values):

        offset = 0.08 if value >= 0 else -0.08
        alignment = "left" if value >= 0 else "right"

        ax.annotate(
            f"{value:.2f}%",
            (
                value + offset,
                bar.get_y() + bar.get_height() / 2
            ),
            va="center",
            ha=alignment,
            fontsize=9,
            fontweight="bold"
        )

    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)

    fig.text(
        0.02,
        0.015,
        "Period: 2008–2025. CAGR calculated from annual average "
        "monthly constant-price sales.",
        fontsize=8
    )

    fig.tight_layout(rect=[0, 0.05, 1, 1])

    save_chart(
        fig,
        CHARTS[1]
    )

    # --------------------------------------------------
    # CHART 3: LATEST SECTOR PERFORMANCE
    # --------------------------------------------------

    print("\n[4] SEPTEMBER 2026 SECTOR PERFORMANCE")

    latest_sorted = sorted(
        latest,
        key=lambda row: float(
            row["constant_price_yoy_pct"]
        )
    )

    labels = [
        SHORT_NAMES[row["industry_category"]]
        for row in latest_sorted
    ]

    constant_values = [
        float(row["constant_price_yoy_pct"])
        for row in latest_sorted
    ]

    nominal_values = [
        float(row["current_price_yoy_pct"])
        for row in latest_sorted
    ]

    positions = list(range(len(labels)))
    height = 0.36

    fig, ax = plt.subplots(figsize=(13, 7))

    real_bars = ax.barh(
        [p - height / 2 for p in positions],
        constant_values,
        height=height,
        color="steelblue",
        label="Constant-price growth"
    )

    nominal_bars = ax.barh(
        [p + height / 2 for p in positions],
        nominal_values,
        height=height,
        color="darkorange",
        label="Current-price growth"
    )

    ax.set_yticks(positions)
    ax.set_yticklabels(labels)

    ax.axvline(
        0,
        color="black",
        linewidth=0.9
    )

    ax.set_title(
        "Retail Sector Growth: September 2026",
        loc="left",
        fontweight="bold",
        pad=18
    )

    ax.set_xlabel("Year-on-year growth (%)")

    ax.legend(frameon=False, loc="lower right")

    for bars in [real_bars, nominal_bars]:

        for bar in bars:
            value = bar.get_width()

            offset = 0.08 if value >= 0 else -0.08
            alignment = "left" if value >= 0 else "right"

            ax.annotate(
                f"{value:.2f}%",
                (
                    value + offset,
                    bar.get_y() + bar.get_height() / 2
                ),
                va="center",
                ha=alignment,
                fontsize=8
            )

    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)

    fig.text(
        0.02,
        0.015,
        "Source: Stats SA P6242.1. Seasonally adjusted industry series. "
        "The difference between nominal and constant-price growth "
        "is not a direct inflation measure.",
        fontsize=8
    )

    fig.tight_layout(rect=[0, 0.05, 1, 1])

    save_chart(
        fig,
        CHARTS[2]
    )

    # --------------------------------------------------
    # CHART 4: COVID-19 APRIL SHOCK
    # --------------------------------------------------

    print("\n[5] APRIL 2020 LOCKDOWN AND 2021 RECOVERY")

    required_periods = {
        "2019-04",
        "2020-04",
        "2021-04"
    }

    covid = []

    for industry, observations in monthly_by_industry.items():

        if not required_periods.issubset(observations):
            raise ValueError(
                f"Missing April COVID observation: {industry}"
            )

        baseline = observations["2019-04"]

        if baseline <= 0:
            raise ValueError(
                f"Invalid April 2019 baseline: {industry}"
            )

        index_2020 = (
            observations["2020-04"] / baseline
        ) * 100

        index_2021 = (
            observations["2021-04"] / baseline
        ) * 100

        covid.append({
            "industry": industry,
            "label": SHORT_NAMES[industry],
            "index_2020": index_2020,
            "index_2021": index_2021,
        })

    covid.sort(
        key=lambda row: row["index_2020"]
    )

    labels = [row["label"] for row in covid]

    index_2020 = [
        row["index_2020"] for row in covid
    ]

    index_2021 = [
        row["index_2021"] for row in covid
    ]

    positions = list(range(len(labels)))
    height = 0.36

    fig, ax = plt.subplots(figsize=(13, 7))

    bars_2020 = ax.barh(
        [p - height / 2 for p in positions],
        index_2020,
        height=height,
        color="indianred",
        label="April 2020"
    )

    bars_2021 = ax.barh(
        [p + height / 2 for p in positions],
        index_2021,
        height=height,
        color="seagreen",
        label="April 2021"
    )

    ax.set_yticks(positions)
    ax.set_yticklabels(labels)

    ax.axvline(
        100,
        color="black",
        linestyle="--",
        linewidth=1.1,
        label="April 2019 baseline"
    )

    ax.set_title(
        "COVID-19 Shock and Recovery in Retail Sales",
        loc="left",
        fontweight="bold",
        pad=18
    )

    ax.set_xlabel(
        "Seasonally adjusted constant-price sales index "
        "(April 2019 = 100)"
    )

    ax.legend(frameon=False, loc="lower right")

    for bars in [bars_2020, bars_2021]:

        for bar in bars:
            value = bar.get_width()

            ax.annotate(
                f"{value:.1f}",
                (
                    value + 1,
                    bar.get_y() + bar.get_height() / 2
                ),
                va="center",
                fontsize=8
            )

    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)

    fig.text(
        0.02,
        0.015,
        "The April 2019 value is the reference baseline. "
        "The comparison illustrates the collapse and subsequent "
        "rebound in April observations; it is not a causal estimate.",
        fontsize=8
    )

    fig.tight_layout(rect=[0, 0.05, 1, 1])

    save_chart(
        fig,
        CHARTS[3]
    )

    # --------------------------------------------------
    # CHART 5: VOLATILITY SENSITIVITY
    # --------------------------------------------------

    print("\n[6] GROWTH VOLATILITY SENSITIVITY")

    volatility = sorted(
        metrics,
        key=lambda row: float(row["sample_std_dev_pp"]),
        reverse=True
    )

    labels = [
        SHORT_NAMES[row["industry_category"]]
        for row in volatility
    ]

    full_std = [
        float(row["sample_std_dev_pp"])
        for row in volatility
    ]

    sensitivity_std = [
        float(row["std_dev_excluding_april_2020_and_2021_pp"])
        for row in volatility
    ]

    positions = list(range(len(labels)))
    height = 0.36

    fig, ax = plt.subplots(figsize=(13, 7))

    full_bars = ax.barh(
        [p - height / 2 for p in positions],
        full_std,
        height=height,
        color="steelblue",
        label="Full sample"
    )

    sensitivity_bars = ax.barh(
        [p + height / 2 for p in positions],
        sensitivity_std,
        height=height,
        color="darkorange",
        label="Excluding April 2020 and April 2021"
    )

    ax.set_yticks(positions)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()

    ax.set_title(
        "Sensitivity of Retail Sector Growth Volatility",
        loc="left",
        fontweight="bold",
        pad=18
    )

    ax.set_xlabel("Sample standard deviation (percentage points)")

    ax.legend(frameon=False, loc="lower right")

    for bars in [full_bars, sensitivity_bars]:

        for bar in bars:
            value = bar.get_width()

            ax.annotate(
                f"{value:.2f}",
                (
                    value + 0.8,
                    bar.get_y() + bar.get_height() / 2
                ),
                va="center",
                fontsize=8
            )

    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)

    fig.text(
        0.02,
        0.015,
        "Sensitivity test excludes only April 2020 and April 2021 "
        "from the monthly year-on-year growth observations. "
        "Original observations remain in the full sample.",
        fontsize=8
    )

    fig.tight_layout(rect=[0, 0.05, 1, 1])

    save_chart(
        fig,
        CHARTS[4]
    )

    # --------------------------------------------------
    # 7. VISUALISATION MANIFEST AND REPORT
    # --------------------------------------------------

    print("\n[7] VISUALISATION OUTPUTS")

    manifest = [
        {
            "chart_file": CHARTS[0],
            "description": (
                "Monthly constant-price sector sales indexed "
                "to the 2008 average."
            )
        },
        {
            "chart_file": CHARTS[1],
            "description": (
                "Sector real-sales CAGR ranking, 2008-2025."
            )
        },
        {
            "chart_file": CHARTS[2],
            "description": (
                "September 2026 nominal and constant-price "
                "year-on-year sector growth."
            )
        },
        {
            "chart_file": CHARTS[3],
            "description": (
                "April 2020 and April 2021 constant-price sales "
                "indexed to April 2019."
            )
        },
        {
            "chart_file": CHARTS[4],
            "description": (
                "Full-sample and two-month sensitivity comparison "
                "of year-on-year growth volatility."
            )
        },
    ]

    manifest_file = OUTPUT_DIR / "visualisation_manifest.csv"

    with manifest_file.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=["chart_file", "description"]
        )

        writer.writeheader()
        writer.writerows(manifest)

    report_file = OUTPUT_DIR / "visualisation_generation_report.txt"

    report_lines = [
        "SASTATFLOW - VISUALISATION GENERATION REPORT",
        "=" * 65,
        f"Monthly observations used: {len(monthly)}",
        f"Industries visualised: {len(monthly_by_industry)}",
        f"Charts generated: {len(CHARTS)}",
        "Chart resolution: 240 DPI",
        "Original analysis datasets modified: NO",
        "Visualisation method: Matplotlib",
        "",
        "OUTPUT DIRECTORY",
        str(OUTPUT_DIR),
        "",
        "CHARTS",
    ]

    for filename in CHARTS:
        report_lines.append(filename)

    report_lines.extend([
        "",
        "MANIFEST",
        str(manifest_file),
        "",
        "VISUALISATION STATUS: COMPLETED",
    ])

    report_file.write_text(
        "\n".join(report_lines) + "\n",
        encoding="utf-8"
    )

    print(f"Manifest: {manifest_file}")
    print(f"Report: {report_file}")

    print("\n" + "=" * 75)
    print("SASTATFLOW VISUALISATION GENERATION COMPLETED.")
    print("=" * 75)


if __name__ == "__main__":
    main()
