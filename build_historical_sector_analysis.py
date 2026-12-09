from pathlib import Path
from collections import defaultdict
from decimal import Decimal
from statistics import mean, median, stdev
import csv
import hashlib


ROOT = Path(__file__).resolve().parent
BASE = ROOT / "data/processed/retail_trade"

INPUT_FILE = BASE / "analysis_202609/retail_trade_sales_derived.csv"

OUTPUT_DIR = BASE / "analysis_202609"

MONTHLY_OUTPUT = OUTPUT_DIR / "historical_sector_monthly_comparison.csv"
ANNUAL_OUTPUT = OUTPUT_DIR / "historical_sector_annual_growth.csv"
VOLATILITY_OUTPUT = OUTPUT_DIR / "historical_sector_growth_volatility.csv"
RANKING_OUTPUT = OUTPUT_DIR / "historical_sector_long_run_ranking.csv"
REPORT_OUTPUT = OUTPUT_DIR / "historical_sector_analysis_report.txt"

EXPECTED_INDUSTRIES = 7
EXPECTED_MONTHS = 225
EXPECTED_MONTHLY_ROWS = 1575

FIRST_PERIOD = "2008-01"
LAST_PERIOD = "2026-09"

ADJUSTED = "Seasonally adjusted values"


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


def sha256_file(path):
    digest = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def period_index(label):
    year, month = map(int, label.split("-"))

    if not 1 <= month <= 12:
        raise ValueError(f"Invalid period: {label}")

    return year * 12 + month - 1


def to_decimal(value):
    if value is None or value == "":
        return None

    return Decimal(value)


def format_number(value):
    if value is None:
        return ""

    return format(
        Decimal(str(value)).quantize(Decimal("0.000001")),
        "f"
    )


def growth_rate(current, previous):
    if previous is None or previous == 0:
        return None

    return ((current / previous) - Decimal("1")) * Decimal("100")


def annual_average(values):
    if not values:
        return None

    return sum(values, Decimal("0")) / Decimal(len(values))


def volatility_statistics(values):
    numeric = [float(value) for value in values]

    if not numeric:
        return {
            "observations": 0,
            "mean_pct": "",
            "median_pct": "",
            "sample_std_dev_pp": "",
            "minimum_pct": "",
            "maximum_pct": "",
            "negative_growth_months": 0,
            "positive_growth_months": 0,
        }

    return {
        "observations": len(numeric),
        "mean_pct": format_number(mean(numeric)),
        "median_pct": format_number(median(numeric)),
        "sample_std_dev_pp": (
            format_number(stdev(numeric))
            if len(numeric) > 1 else ""
        ),
        "minimum_pct": format_number(min(numeric)),
        "maximum_pct": format_number(max(numeric)),
        "negative_growth_months": sum(x < 0 for x in numeric),
        "positive_growth_months": sum(x > 0 for x in numeric),
    }


def main():
    print("=" * 75)
    print("SASTATFLOW - HISTORICAL RETAIL TRADE SECTOR ANALYSIS")
    print("=" * 75)

    if not INPUT_FILE.is_file():
        raise FileNotFoundError(INPUT_FILE)

    records = read_csv(INPUT_FILE)
    source_hash = sha256_file(INPUT_FILE)

    print("\n[1] INPUT VERIFICATION")
    print(f"Derived observations: {len(records):,}")
    print(f"Input SHA-256: {source_hash}")

    # Organise the two industry price-basis datasets.
    by_series = defaultdict(dict)

    for record in records:
        code = record["series_code"]
        period = record["reference_period"]

        key = (code, period)

        if period in by_series[code]:
            raise ValueError(f"Duplicate observation: {key}")

        by_series[code][period] = record

    real_codes = sorted(
        code for code in by_series
        if code.startswith("con_S") and code.endswith("_D11")
    )

    if len(real_codes) != EXPECTED_INDUSTRIES:
        raise ValueError(
            f"Expected {EXPECTED_INDUSTRIES} constant-price "
            f"industry series; found {len(real_codes)}."
        )

    monthly_by_industry = {}
    sector_names = {}

    # --------------------------------------------------
    # 2. HISTORICAL MONTHLY SECTOR COMPARISON
    # --------------------------------------------------

    monthly_records = []

    for real_code in real_codes:
        base_code = real_code[len("con_S"):-len("_D11")]
        nominal_code = f"sales{base_code}_D11"

        if nominal_code not in by_series:
            raise ValueError(f"Missing nominal series: {nominal_code}")

        real_data = by_series[real_code]
        nominal_data = by_series[nominal_code]

        common_periods = sorted(
            set(real_data).intersection(nominal_data),
            key=period_index
        )

        if len(common_periods) != EXPECTED_MONTHS:
            raise ValueError(
                f"Unexpected historical coverage for {real_code}: "
                f"{len(common_periods)} months."
            )

        if common_periods[0] != FIRST_PERIOD:
            raise ValueError(f"Unexpected first period: {real_code}")

        if common_periods[-1] != LAST_PERIOD:
            raise ValueError(f"Unexpected last period: {real_code}")

        for code, dataset in [
            (real_code, real_data),
            (nominal_code, nominal_data),
        ]:
            for period in common_periods:
                if dataset[period]["adjustment_status"] != ADJUSTED:
                    raise ValueError(
                        f"Series is not seasonally adjusted: {code}"
                    )

        industry = real_data[common_periods[0]]["industry_category"]

        if industry != nominal_data[common_periods[0]]["industry_category"]:
            raise ValueError(f"Industry mismatch: {real_code}")

        sector_names[real_code] = industry

        sector_rows = []

        for period in common_periods:
            real = real_data[period]
            nominal = nominal_data[period]

            real_value = to_decimal(real["value"])
            nominal_value = to_decimal(nominal["value"])

            real_yoy = to_decimal(real["yoy_growth_pct"])
            nominal_yoy = to_decimal(nominal["yoy_growth_pct"])

            real_mom = to_decimal(real["mom_growth_pct"])
            nominal_mom = to_decimal(nominal["mom_growth_pct"])

            yoy_gap = (
                nominal_yoy - real_yoy
                if nominal_yoy is not None and real_yoy is not None
                else None
            )

            mom_gap = (
                nominal_mom - real_mom
                if nominal_mom is not None and real_mom is not None
                else None
            )

            row = {
                "reference_period": period,
                "industry_category": industry,
                "current_price_sales_r_million": format_number(nominal_value),
                "constant_price_sales_r_million": format_number(real_value),
                "current_price_yoy_growth_pct": format_number(nominal_yoy),
                "constant_price_yoy_growth_pct": format_number(real_yoy),
                "yoy_growth_difference_pp": format_number(yoy_gap),
                "current_price_mom_growth_pct": format_number(nominal_mom),
                "constant_price_mom_growth_pct": format_number(real_mom),
                "mom_growth_difference_pp": format_number(mom_gap),
                "current_price_series": nominal_code,
                "constant_price_series": real_code,
            }

            sector_rows.append(row)
            monthly_records.append(row)

        monthly_by_industry[real_code] = sector_rows

    if len(monthly_records) != EXPECTED_MONTHLY_ROWS:
        raise ValueError(
            f"Expected {EXPECTED_MONTHLY_ROWS} monthly comparison rows; "
            f"found {len(monthly_records)}."
        )

    print("\n[2] HISTORICAL MONTHLY COMPARISON")
    print(f"Industries: {len(real_codes)}")
    print(f"Common periods per industry: {EXPECTED_MONTHS}")
    print(f"Monthly comparison rows: {len(monthly_records):,}")
    print(f"Coverage: {FIRST_PERIOD} to {LAST_PERIOD}")

    # --------------------------------------------------
    # 3. ANNUAL AVERAGE GROWTH
    # --------------------------------------------------

    annual_records = []

    for code in real_codes:
        industry = sector_names[code]
        monthly_rows = monthly_by_industry[code]

        by_year = defaultdict(list)

        for row in monthly_rows:
            by_year[int(row["reference_period"][:4])].append(row)

        for year in sorted(by_year):
            year_rows = by_year[year]
            months = sorted(
                int(row["reference_period"][5:7])
                for row in year_rows
            )

            nominal_values = [
                Decimal(row["current_price_sales_r_million"])
                for row in year_rows
            ]

            real_values = [
                Decimal(row["constant_price_sales_r_million"])
                for row in year_rows
            ]

            nominal_average = annual_average(nominal_values)
            real_average = annual_average(real_values)

            nominal_growth = None
            real_growth = None

            if year == 2008:
                comparison_basis = "Baseline - no prior-year coverage"
            elif year == 2026:
                # Compare Jan-Sep 2026 against Jan-Sep 2025.
                previous_rows = [
                    row for row in by_year[2025]
                    if int(row["reference_period"][5:7]) in months
                ]

                if len(previous_rows) != len(year_rows):
                    raise ValueError(
                        f"YTD comparison coverage mismatch: {industry}"
                    )

                previous_nominal = annual_average([
                    Decimal(row["current_price_sales_r_million"])
                    for row in previous_rows
                ])

                previous_real = annual_average([
                    Decimal(row["constant_price_sales_r_million"])
                    for row in previous_rows
                ])

                nominal_growth = growth_rate(
                    nominal_average, previous_nominal
                )

                real_growth = growth_rate(
                    real_average, previous_real
                )

                comparison_basis = "January-September YTD vs prior year"
            else:
                previous_rows = by_year.get(year - 1)

                if previous_rows is None or len(previous_rows) != 12:
                    raise ValueError(
                        f"Missing complete previous year: {year}, {industry}"
                    )

                previous_nominal = annual_average([
                    Decimal(row["current_price_sales_r_million"])
                    for row in previous_rows
                ])

                previous_real = annual_average([
                    Decimal(row["constant_price_sales_r_million"])
                    for row in previous_rows
                ])

                nominal_growth = growth_rate(
                    nominal_average, previous_nominal
                )

                real_growth = growth_rate(
                    real_average, previous_real
                )

                comparison_basis = "Calendar-year average vs prior year"

            annual_records.append({
                "year": year,
                "industry_category": industry,
                "coverage_months": len(year_rows),
                "period_basis": (
                    "Partial year" if len(year_rows) < 12
                    else "Full calendar year"
                ),
                "comparison_basis": comparison_basis,
                "average_current_price_sales_r_million": format_number(
                    nominal_average
                ),
                "average_constant_price_sales_r_million": format_number(
                    real_average
                ),
                "current_price_annual_growth_pct": format_number(
                    nominal_growth
                ),
                "constant_price_annual_growth_pct": format_number(
                    real_growth
                ),
                "constant_price_series": code,
            })

    if len(annual_records) != EXPECTED_INDUSTRIES * 19:
        raise ValueError("Unexpected annual analysis record count.")

    print("\n[3] ANNUAL SECTOR GROWTH")
    print(f"Annual industry-year records: {len(annual_records)}")
    print("2026 comparison: January-September vs January-September 2025")

    # --------------------------------------------------
    # 4. GROWTH VOLATILITY
    # --------------------------------------------------

    volatility_records = []

    for code in real_codes:
        industry = sector_names[code]
        rows = monthly_by_industry[code]

        for price_basis, field_prefix in [
            ("Current prices - nominal", "current_price"),
            ("Constant prices - volume-related", "constant_price"),
        ]:
            for growth_type, field_name in [
                ("Year-on-year", f"{field_prefix}_yoy_growth_pct"),
                ("Month-on-month", f"{field_prefix}_mom_growth_pct"),
            ]:
                values = [
                    Decimal(row[field_name])
                    for row in rows
                    if row[field_name] != ""
                ]

                stats = volatility_statistics(values)

                volatility_records.append({
                    "industry_category": industry,
                    "price_basis": price_basis,
                    "growth_type": growth_type,
                    **stats,
                    "volatility_measure": (
                        "Sample standard deviation in percentage points"
                    ),
                    "coverage_start": FIRST_PERIOD,
                    "coverage_end": LAST_PERIOD,
                })

    if len(volatility_records) != EXPECTED_INDUSTRIES * 4:
        raise ValueError("Unexpected volatility record count.")

    print("\n[4] GROWTH VOLATILITY")
    print(f"Volatility records: {len(volatility_records)}")

    # --------------------------------------------------
    # 5. LONG-RUN CONSTANT-PRICE GROWTH RANKING
    # --------------------------------------------------

    ranking_records = []

    for code in real_codes:
        industry = sector_names[code]
        rows = monthly_by_industry[code]

        values = [
            Decimal(row["constant_price_yoy_growth_pct"])
            for row in rows
            if row["constant_price_yoy_growth_pct"] != ""
        ]

        stats = volatility_statistics(values)

        ranking_records.append({
            "industry_category": industry,
            "series_code": code,
            "coverage_start": FIRST_PERIOD,
            "coverage_end": LAST_PERIOD,
            "yoy_growth_observations": len(values),
            "mean_monthly_yoy_growth_pct": stats["mean_pct"],
            "median_monthly_yoy_growth_pct": stats["median_pct"],
            "sample_std_dev_pp": stats["sample_std_dev_pp"],
            "minimum_monthly_yoy_growth_pct": stats["minimum_pct"],
            "maximum_monthly_yoy_growth_pct": stats["maximum_pct"],
            "negative_growth_months": stats["negative_growth_months"],
            "positive_growth_months": stats["positive_growth_months"],
        })

    ranking_records.sort(
        key=lambda row: Decimal(row["mean_monthly_yoy_growth_pct"]),
        reverse=True
    )

    for rank, row in enumerate(ranking_records, start=1):
        row["long_run_growth_rank"] = rank

    print("\n[5] LONG-RUN SECTOR RANKING")
    print(f"Industries ranked: {len(ranking_records)}")

    # --------------------------------------------------
    # 6. SAVE OUTPUTS AND REPORT
    # --------------------------------------------------

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    write_csv(MONTHLY_OUTPUT, monthly_records)
    write_csv(ANNUAL_OUTPUT, annual_records)
    write_csv(VOLATILITY_OUTPUT, volatility_records)
    write_csv(RANKING_OUTPUT, ranking_records)

    report_lines = [
        "SASTATFLOW HISTORICAL RETAIL TRADE ANALYSIS",
        "=" * 65,
        f"input_file: {INPUT_FILE.name}",
        f"input_sha256: {source_hash}",
        f"industries_analysed: {EXPECTED_INDUSTRIES}",
        f"historical_coverage: {FIRST_PERIOD} to {LAST_PERIOD}",
        f"months_per_industry: {EXPECTED_MONTHS}",
        f"monthly_comparison_rows: {len(monthly_records)}",
        f"annual_industry_year_records: {len(annual_records)}",
        f"volatility_records: {len(volatility_records)}",
        f"long_run_rankings: {len(ranking_records)}",
        "monthly_basis: seasonally adjusted current and constant prices",
        "annual_basis: average monthly sales levels",
        "2026_basis: January-September YTD vs January-September 2025",
        "volatility_basis: sample standard deviation of monthly growth",
        "long_run_ranking_basis: mean monthly constant-price YoY growth",
        "nominal_and_constant_price_growth_gap_is_not_direct_inflation: TRUE",
        "",
        "LONG-RUN REAL GROWTH RANKING",
    ]

    for row in ranking_records:
        report_lines.append(
            f"{row['long_run_growth_rank']}. "
            f"{row['industry_category']}: "
            f"{row['mean_monthly_yoy_growth_pct']}%"
        )

    report_lines.extend([
        "",
        "OUTPUT FILES",
        str(MONTHLY_OUTPUT),
        str(ANNUAL_OUTPUT),
        str(VOLATILITY_OUTPUT),
        str(RANKING_OUTPUT),
    ])

    REPORT_OUTPUT.write_text(
        "\n".join(report_lines) + "\n",
        encoding="utf-8"
    )

    print("\n[6] OUTPUT FILES")
    print(MONTHLY_OUTPUT)
    print(ANNUAL_OUTPUT)
    print(VOLATILITY_OUTPUT)
    print(RANKING_OUTPUT)
    print(REPORT_OUTPUT)

    print("\nHISTORICAL SECTOR ANALYSIS COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
