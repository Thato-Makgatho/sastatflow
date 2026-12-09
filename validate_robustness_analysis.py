from pathlib import Path
from collections import defaultdict
from decimal import Decimal
from statistics import mean, median, stdev
import csv
import math


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/processed/retail_trade/analysis_202609"

MONTHLY_FILE = DATA / "historical_sector_monthly_comparison.csv"
ANNUAL_FILE = DATA / "historical_sector_annual_growth.csv"
METRICS_FILE = DATA / "sector_robustness_metrics.csv"
SHOCK_FILE = DATA / "covid_shock_observations.csv"

REPORT_FILE = DATA / "robustness_validation_report.txt"

EXPECTED_INDUSTRIES = 7
EXPECTED_MONTHLY_ROWS = 1575
EXPECTED_VALID_YOY = 213
EXPECTED_SENSITIVITY_ROWS = 211
EXPECTED_SHOCK_ROWS = 14

EXCLUDED_PERIODS = {"2020-04", "2021-04"}
TOLERANCE = Decimal("0.00001")


def read_csv(path):
    if not path.is_file():
        raise FileNotFoundError(path)

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def dec(value):
    return Decimal(value)


def optional_dec(value):
    if value is None or value.strip() == "":
        return None
    return Decimal(value)


def rounded(value):
    return Decimal(str(value)).quantize(Decimal("0.000001"))


def close(a, b):
    return abs(Decimal(str(a)) - Decimal(str(b))) <= TOLERANCE


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def calculate_rank(records, field):
    ordered = sorted(
        records,
        key=lambda x: Decimal(x[field]),
        reverse=True
    )

    ranks = {}
    previous = None
    rank = 0

    for position, row in enumerate(ordered, start=1):
        value = Decimal(row[field])

        if previous is None or value != previous:
            rank = position

        ranks[row["industry_category"]] = rank
        previous = value

    return ranks


def main():
    print("=" * 75)
    print("SASTATFLOW - INDEPENDENT ROBUSTNESS VALIDATION")
    print("=" * 75)

    monthly = read_csv(MONTHLY_FILE)
    annual = read_csv(ANNUAL_FILE)
    metrics = read_csv(METRICS_FILE)
    shocks = read_csv(SHOCK_FILE)

    check(
        len(monthly) == EXPECTED_MONTHLY_ROWS,
        f"Unexpected monthly row count: {len(monthly)}"
    )

    check(
        len(metrics) == EXPECTED_INDUSTRIES,
        "Unexpected robustness metric count."
    )

    check(
        len(shocks) == EXPECTED_SHOCK_ROWS,
        "Unexpected April shock observation count."
    )

    grouped = defaultdict(list)

    for row in monthly:
        row["growth"] = optional_dec(
            row["constant_price_yoy_growth_pct"]
        )
        row["sales"] = dec(
            row["constant_price_sales_r_million"]
        )
        grouped[row["industry_category"]].append(row)

    check(
        len(grouped) == EXPECTED_INDUSTRIES,
        "Unexpected number of industries."
    )

    metric_map = {
        row["industry_category"]: row for row in metrics
    }

    check(
        len(metric_map) == len(metrics),
        "Duplicate industry in metrics output."
    )

    annual_map = defaultdict(dict)

    for row in annual:
        industry = row["industry_category"]
        year = int(row["year"])

        check(
            year not in annual_map[industry],
            f"Duplicate annual record: {industry}, {year}"
        )

        annual_map[industry][year] = row

    results = []
    validated_growth = 0
    validated_cagr = 0
    validated_annual_averages = 0

    print("\n[1] MONTHLY DATA AND SAMPLE COUNTS")

    for industry, rows in sorted(grouped.items()):
        check(len(rows) == 225, f"Unexpected coverage: {industry}")

        valid_rows = [
            row for row in rows if row["growth"] is not None
        ]

        check(
            len(valid_rows) == EXPECTED_VALID_YOY,
            f"Unexpected YoY count: {industry}"
        )

        excluded_rows = [
            row for row in valid_rows
            if row["reference_period"] not in EXCLUDED_PERIODS
        ]

        check(
            len(excluded_rows) == EXPECTED_SENSITIVITY_ROWS,
            f"Unexpected sensitivity sample: {industry}"
        )

        full_values = [float(x["growth"]) for x in valid_rows]
        sensitivity_values = [
            float(x["growth"]) for x in excluded_rows
        ]

        full_mean = rounded(mean(full_values))
        full_median = rounded(median(full_values))
        full_std = rounded(stdev(full_values))

        sensitivity_mean = rounded(mean(sensitivity_values))
        sensitivity_median = rounded(median(sensitivity_values))
        sensitivity_std = rounded(stdev(sensitivity_values))

        stored = metric_map[industry]

        comparisons = [
            (
                full_mean,
                stored["mean_monthly_yoy_growth_pct"],
                "full-sample mean"
            ),
            (
                full_median,
                stored["median_monthly_yoy_growth_pct"],
                "full-sample median"
            ),
            (
                full_std,
                stored["sample_std_dev_pp"],
                "full-sample standard deviation"
            ),
            (
                sensitivity_mean,
                stored["mean_excluding_april_2020_and_2021_pct"],
                "sensitivity mean"
            ),
            (
                sensitivity_median,
                stored["median_excluding_april_2020_and_2021_pct"],
                "sensitivity median"
            ),
            (
                sensitivity_std,
                stored["std_dev_excluding_april_2020_and_2021_pp"],
                "sensitivity standard deviation"
            ),
        ]

        for calculated, reported, label in comparisons:
            check(
                close(calculated, reported),
                f"{label} mismatch for {industry}"
            )
            validated_growth += 1

        # Independently reconstruct annual average sales
        # from the underlying monthly observations.
        by_year = defaultdict(list)

        for row in rows:
            by_year[int(row["reference_period"][:4])].append(
                row["sales"]
            )

        start_values = by_year[2008]
        end_values = by_year[2025]

        check(
            len(start_values) == 12 and len(end_values) == 12,
            f"Incomplete CAGR endpoint coverage: {industry}"
        )

        start_average = rounded(
            sum(start_values, Decimal("0")) / Decimal(12)
        )

        end_average = rounded(
            sum(end_values, Decimal("0")) / Decimal(12)
        )

        annual_start = annual_map[industry][2008]
        annual_end = annual_map[industry][2025]

        check(
            close(
                start_average,
                annual_start["average_constant_price_sales_r_million"]
            ),
            f"2008 annual average mismatch: {industry}"
        )

        check(
            close(
                end_average,
                annual_end["average_constant_price_sales_r_million"]
            ),
            f"2025 annual average mismatch: {industry}"
        )

        validated_annual_averages += 2

        # Recalculate CAGR independently from monthly sales.
        calculated_cagr = (
            (float(end_average / start_average) ** (1 / 17)) - 1
        ) * 100

        check(
            close(
                rounded(calculated_cagr),
                stored["real_sales_cagr_2008_2025_pct"]
            ),
            f"CAGR mismatch: {industry}"
        )

        validated_cagr += 1

        results.append(industry)

        print(
            f"PASSED | {industry} | "
            f"YoY observations: {len(valid_rows)} | "
            f"Sensitivity observations: {len(excluded_rows)}"
        )

    print("\n[2] RANKING VALIDATION")

    rank_fields = [
        ("mean_monthly_yoy_growth_pct", "mean_growth_rank"),
        ("median_monthly_yoy_growth_pct", "median_growth_rank"),
        ("real_sales_cagr_2008_2025_pct", "real_sales_cagr_rank"),
    ]

    for value_field, rank_field in rank_fields:
        expected_ranks = calculate_rank(metrics, value_field)

        for row in metrics:
            industry = row["industry_category"]

            check(
                int(row[rank_field]) == expected_ranks[industry],
                f"Incorrect {rank_field}: {industry}"
            )

        print(f"PASSED | {rank_field}")

    print("\n[3] APRIL SHOCK OBSERVATION VALIDATION")

    monthly_map = {
        (
            row["industry_category"],
            row["reference_period"]
        ): row
        for row in monthly
    }

    checked_shocks = set()

    for row in shocks:
        industry = row["industry_category"]
        period = row["reference_period"]
        previous_period = row["previous_year_period"]

        check(
            period in EXCLUDED_PERIODS,
            f"Unexpected sensitivity period: {period}"
        )

        key = (industry, period)

        check(
            key not in checked_shocks,
            f"Duplicate shock record: {key}"
        )

        checked_shocks.add(key)

        current = monthly_map[key]
        previous = monthly_map[(industry, previous_period)]

        current_sales = current["sales"]
        previous_sales = previous["sales"]

        recalculated = (
            (current_sales / previous_sales) - Decimal("1")
        ) * Decimal("100")

        check(
            close(
                recalculated,
                row["reported_yoy_growth_pct"]
            ),
            f"Shock YoY mismatch: {industry}, {period}"
        )

        check(
            close(
                recalculated,
                row["recalculated_yoy_from_displayed_sales_pct"]
            ),
            f"Recalculated shock mismatch: {industry}, {period}"
        )

    check(
        len(checked_shocks) == EXPECTED_SHOCK_ROWS,
        "Missing April shock records."
    )

    print(f"PASSED | {len(checked_shocks)} April observations")

    print("\n[4] VALIDATION SUMMARY")

    report_lines = [
        "SASTATFLOW - INDEPENDENT ROBUSTNESS VALIDATION",
        "=" * 65,
        f"monthly_observations: {len(monthly)}",
        f"industries_validated: {len(grouped)}",
        f"growth_statistics_recalculated: {validated_growth}",
        f"annual_endpoint_averages_validated: {validated_annual_averages}",
        f"CAGRs_independently_recalculated: {validated_cagr}",
        f"April_shock_observations_validated: {len(checked_shocks)}",
        "full_sample_counts: 213 per industry",
        "sensitivity_sample_counts: 211 per industry",
        "ranking_validation: PASSED",
        "shock_growth_recalculation: PASSED",
        "validation_status: PASSED",
    ]

    REPORT_FILE.write_text(
        "\n".join(report_lines) + "\n",
        encoding="utf-8"
    )

    for line in report_lines[2:]:
        print(line)

    print(f"\nValidation report: {REPORT_FILE}")
    print("\nINDEPENDENT ROBUSTNESS VALIDATION PASSED.")


if __name__ == "__main__":
    main()
