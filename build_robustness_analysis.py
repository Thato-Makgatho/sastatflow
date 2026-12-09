from pathlib import Path
from collections import defaultdict
from decimal import Decimal
from statistics import mean, median, stdev
import csv


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data/processed/retail_trade/analysis_202609"

MONTHLY_FILE = DATA_DIR / "historical_sector_monthly_comparison.csv"
ANNUAL_FILE = DATA_DIR / "historical_sector_annual_growth.csv"

METRICS_FILE = DATA_DIR / "sector_robustness_metrics.csv"
SHOCK_FILE = DATA_DIR / "covid_shock_observations.csv"
REPORT_FILE = DATA_DIR / "sector_robustness_report.txt"

EXPECTED_INDUSTRIES = 7
EXPECTED_MONTHLY_ROWS = 1575
EXPECTED_VALID_YOY = 213

SHOCK_PERIODS = {"2020-04", "2021-04"}


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, records):
    if not records:
        raise ValueError(f"No records to write: {path}")

    temporary = path.with_suffix(path.suffix + ".tmp")

    with temporary.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=list(records[0].keys())
        )
        writer.writeheader()
        writer.writerows(records)

    temporary.replace(path)


def optional_decimal(value):
    if value is None or value.strip() == "":
        return None
    return Decimal(value)


def number(value):
    if value is None:
        return ""
    return f"{float(value):.6f}"


def calculate_statistics(values):
    numeric = [float(value) for value in values]

    return {
        "observations": len(numeric),
        "mean": mean(numeric),
        "median": median(numeric),
        "std_dev": stdev(numeric) if len(numeric) > 1 else 0.0,
    }


def assign_rank(records, source_field, rank_field):
    ordered = sorted(
        records,
        key=lambda row: float(row[source_field]),
        reverse=True
    )

    previous_value = None
    current_rank = 0

    for position, row in enumerate(ordered, start=1):
        value = float(row[source_field])

        if previous_value is None or value != previous_value:
            current_rank = position

        row[rank_field] = current_rank
        previous_value = value


def main():
    print("=" * 75)
    print("SASTATFLOW - SECTOR ROBUSTNESS ANALYSIS")
    print("=" * 75)

    if not MONTHLY_FILE.is_file():
        raise FileNotFoundError(MONTHLY_FILE)

    if not ANNUAL_FILE.is_file():
        raise FileNotFoundError(ANNUAL_FILE)

    monthly = read_csv(MONTHLY_FILE)
    annual = read_csv(ANNUAL_FILE)

    if len(monthly) != EXPECTED_MONTHLY_ROWS:
        raise ValueError(
            f"Expected {EXPECTED_MONTHLY_ROWS} monthly rows; "
            f"found {len(monthly)}."
        )

    monthly_by_industry = defaultdict(list)

    for row in monthly:
        row["growth_value"] = optional_decimal(
            row["constant_price_yoy_growth_pct"]
        )

        row["sales_value"] = optional_decimal(
            row["constant_price_sales_r_million"]
        )

        monthly_by_industry[row["industry_category"]].append(row)

    annual_by_industry = defaultdict(dict)

    for row in annual:
        industry = row["industry_category"]
        year = int(row["year"])

        if year in annual_by_industry[industry]:
            raise ValueError(
                f"Duplicate annual record: {industry}, {year}"
            )

        annual_by_industry[industry][year] = row

    if len(monthly_by_industry) != EXPECTED_INDUSTRIES:
        raise ValueError("Unexpected number of industries.")

    metrics = []
    shock_observations = []

    for industry in sorted(monthly_by_industry):
        rows = monthly_by_industry[industry]

        valid_rows = [
            row for row in rows
            if row["growth_value"] is not None
        ]

        if len(valid_rows) != EXPECTED_VALID_YOY:
            raise ValueError(
                f"Unexpected valid growth count for {industry}: "
                f"{len(valid_rows)}"
            )

        full_values = [
            row["growth_value"] for row in valid_rows
        ]

        sensitivity_rows = [
            row for row in valid_rows
            if row["reference_period"] not in SHOCK_PERIODS
        ]

        sensitivity_values = [
            row["growth_value"] for row in sensitivity_rows
        ]

        full_stats = calculate_statistics(full_values)
        sensitivity_stats = calculate_statistics(sensitivity_values)

        # Calculate 2008-2025 real-sales CAGR using annual
        # average monthly constant-price sales.
        industry_annual = annual_by_industry[industry]

        start_row = industry_annual[2008]
        end_row = industry_annual[2025]

        if (
            int(start_row["coverage_months"]) != 12
            or int(end_row["coverage_months"]) != 12
        ):
            raise ValueError(
                f"Incomplete CAGR comparison period: {industry}"
            )

        start_sales = Decimal(
            start_row["average_constant_price_sales_r_million"]
        )

        end_sales = Decimal(
            end_row["average_constant_price_sales_r_million"]
        )

        if start_sales <= 0 or end_sales <= 0:
            raise ValueError(
                f"Non-positive sales value for CAGR: {industry}"
            )

        years = 2025 - 2008

        cagr = (
            (float(end_sales / start_sales) ** (1 / years)) - 1
        ) * 100

        metrics.append({
            "industry_category": industry,

            "full_yoy_observations": full_stats["observations"],
            "mean_monthly_yoy_growth_pct": number(full_stats["mean"]),
            "median_monthly_yoy_growth_pct": number(full_stats["median"]),
            "sample_std_dev_pp": number(full_stats["std_dev"]),

            "sensitivity_observations": sensitivity_stats["observations"],
            "mean_excluding_april_2020_and_2021_pct": number(
                sensitivity_stats["mean"]
            ),
            "median_excluding_april_2020_and_2021_pct": number(
                sensitivity_stats["median"]
            ),
            "std_dev_excluding_april_2020_and_2021_pp": number(
                sensitivity_stats["std_dev"]
            ),

            "2008_average_real_sales_r_million": number(start_sales),
            "2025_average_real_sales_r_million": number(end_sales),
            "real_sales_cagr_2008_2025_pct": number(cagr),

            "sensitivity_exclusion": (
                "April 2020 and April 2021 only; "
                "diagnostic comparison, not a COVID adjustment"
            )
        })

        # Preserve the actual April observations and compare each
        # with the matching month in the preceding year.
        by_period = {
            row["reference_period"]: row
            for row in rows
        }

        for period in sorted(SHOCK_PERIODS):
            current = by_period.get(period)

            if current is None:
                raise ValueError(
                    f"Missing shock observation: {industry}, {period}"
                )

            year, month = period.split("-")
            previous_period = f"{int(year) - 1}-{month}"
            previous = by_period.get(previous_period)

            if previous is None:
                raise ValueError(
                    f"Missing previous-year observation: "
                    f"{industry}, {previous_period}"
                )

            current_sales = current["sales_value"]
            previous_sales = previous["sales_value"]
            reported_growth = current["growth_value"]

            recalculated_growth = (
                (current_sales / previous_sales) - Decimal("1")
            ) * Decimal("100")

            shock_observations.append({
                "industry_category": industry,
                "reference_period": period,
                "previous_year_period": previous_period,
                "previous_year_constant_price_sales_r_million": number(
                    previous_sales
                ),
                "current_constant_price_sales_r_million": number(
                    current_sales
                ),
                "reported_yoy_growth_pct": number(reported_growth),
                "recalculated_yoy_from_displayed_sales_pct": number(
                    recalculated_growth
                ),
            })

    # Rank sectors separately by each performance measure.
    assign_rank(
        metrics,
        "mean_monthly_yoy_growth_pct",
        "mean_growth_rank"
    )

    assign_rank(
        metrics,
        "median_monthly_yoy_growth_pct",
        "median_growth_rank"
    )

    assign_rank(
        metrics,
        "real_sales_cagr_2008_2025_pct",
        "real_sales_cagr_rank"
    )

    metrics.sort(
        key=lambda row: int(row["real_sales_cagr_rank"])
    )

    if len(shock_observations) != 14:
        raise ValueError("Expected 14 April shock observations.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    write_csv(METRICS_FILE, metrics)
    write_csv(SHOCK_FILE, shock_observations)

    report = [
        "SASTATFLOW - SECTOR ROBUSTNESS ANALYSIS",
        "=" * 70,
        f"Industries analysed: {len(metrics)}",
        f"Monthly observations: {len(monthly)}",
        f"COVID comparison observations: {len(shock_observations)}",
        "",
        "METHODOLOGY",
        "Mean and median use all available monthly constant-price YoY rates.",
        "Sensitivity excludes April 2020 and April 2021 only.",
        "Original observations remain in the main analytical dataset.",
        "CAGR uses annual average constant-price sales for 2008 and 2025.",
        "CAGR formula: ((2025 average / 2008 average)^(1/17) - 1) * 100.",
        "The April sensitivity is not a full adjustment for COVID-19 effects.",
        "",
        "SECTOR PERFORMANCE RANKED BY REAL-SALES CAGR",
    ]

    for row in metrics:
        report.append(
            f"{row['real_sales_cagr_rank']}. "
            f"{row['industry_category']} | "
            f"CAGR: {row['real_sales_cagr_2008_2025_pct']}% | "
            f"Mean YoY: {row['mean_monthly_yoy_growth_pct']}% | "
            f"Median YoY: {row['median_monthly_yoy_growth_pct']}%"
        )

    report.extend([
        "",
        "OUTPUT FILES",
        str(METRICS_FILE),
        str(SHOCK_FILE),
        str(REPORT_FILE),
    ])

    REPORT_FILE.write_text(
        "\n".join(report) + "\n",
        encoding="utf-8"
    )

    print("\n[1] VALIDATION")
    print(f"Monthly rows: {len(monthly):,}")
    print(f"Industries: {len(metrics)}")
    print(f"April shock observations: {len(shock_observations)}")

    print("\n[2] REAL-SALES CAGR AND GROWTH COMPARISON")

    for row in metrics:
        print(
            f"{row['real_sales_cagr_rank']}. "
            f"{row['industry_category']}"
        )
        print(
            f"   CAGR: {row['real_sales_cagr_2008_2025_pct']}%"
        )
        print(
            f"   Mean YoY: {row['mean_monthly_yoy_growth_pct']}%"
        )
        print(
            f"   Median YoY: {row['median_monthly_yoy_growth_pct']}%"
        )
        print(
            "   Mean excluding April 2020/2021: "
            f"{row['mean_excluding_april_2020_and_2021_pct']}%"
        )
        print(
            "   Standard deviation, full sample: "
            f"{row['sample_std_dev_pp']} pp"
        )
        print(
            "   Standard deviation, sensitivity: "
            f"{row['std_dev_excluding_april_2020_and_2021_pp']} pp"
        )

    print("\n[3] OUTPUTS")
    print(METRICS_FILE)
    print(SHOCK_FILE)
    print(REPORT_FILE)

    print("\nSECTOR ROBUSTNESS ANALYSIS COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
