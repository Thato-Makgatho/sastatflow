from pathlib import Path
from decimal import Decimal
import csv

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "data/processed/retail_trade"

INPUT = BASE / "analysis_202609/series_growth_summary.csv"
OUTPUT_DIR = BASE / "analysis_202609"

SECTOR_OUTPUT = OUTPUT_DIR / "latest_sector_performance_202609.csv"
AGGREGATE_OUTPUT = OUTPUT_DIR / "latest_aggregate_indicators_202609.csv"
REPORT_OUTPUT = OUTPUT_DIR / "economic_analysis_summary.txt"

LATEST_PERIOD = "2026-09"


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, records):
    if not records:
        raise ValueError(f"No records to write: {path}")

    temporary = path.with_suffix(".csv.tmp")

    with temporary.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=list(records[0].keys())
        )
        writer.writeheader()
        writer.writerows(records)

    temporary.replace(path)


def difference(nominal, constant):
    if nominal == "" or constant == "":
        return ""

    return format(
        Decimal(nominal) - Decimal(constant),
        ".6f"
    )


def main():
    print("=" * 70)
    print("SASTATFLOW - RETAIL TRADE ECONOMIC ANALYSIS")
    print("=" * 70)

    if not INPUT.is_file():
        raise FileNotFoundError(INPUT)

    summary = read_csv(INPUT)

    by_code = {row["series_code"]: row for row in summary}

    if len(by_code) != len(summary):
        raise ValueError("Duplicate series codes in growth summary.")

    for row in summary:
        if row["latest_yoy_period"] != LATEST_PERIOD:
            raise ValueError(
                f"Unexpected latest period for {row['series_code']}"
            )

    # 1. Identify seasonally adjusted constant-price industry series.
    real_codes = sorted(
        code for code in by_code
        if code.startswith("con_S") and code.endswith("_D11")
    )

    if len(real_codes) != 7:
        raise ValueError(
            f"Expected seven constant-price industry series; "
            f"found {len(real_codes)}."
        )

    sector_records = []

    for real_code in real_codes:
        base_code = real_code[len("con_S"):-len("_D11")]
        nominal_code = f"sales{base_code}_D11"

        if nominal_code not in by_code:
            raise ValueError(
                f"Matching current-price series not found: {nominal_code}"
            )

        real = by_code[real_code]
        nominal = by_code[nominal_code]

        if real["industry_category"] != nominal["industry_category"]:
            raise ValueError(
                f"Industry classification mismatch: {real_code}"
            )

        sector_records.append({
            "industry_category": real["industry_category"],
            "constant_price_yoy_pct": real["latest_yoy_growth_pct"],
            "current_price_yoy_pct": nominal["latest_yoy_growth_pct"],
            "yoy_growth_difference_pp": difference(
                nominal["latest_yoy_growth_pct"],
                real["latest_yoy_growth_pct"]
            ),
            "constant_price_mom_pct": real["latest_mom_growth_pct"],
            "current_price_mom_pct": nominal["latest_mom_growth_pct"],
            "mom_growth_difference_pp": difference(
                nominal["latest_mom_growth_pct"],
                real["latest_mom_growth_pct"]
            ),
            "constant_price_series": real_code,
            "current_price_series": nominal_code,
            "reference_period": LATEST_PERIOD,
        })

    sector_records.sort(
        key=lambda row: Decimal(row["constant_price_yoy_pct"]),
        reverse=True
    )

    for rank, row in enumerate(sector_records, start=1):
        row["constant_price_yoy_rank"] = rank

    # 2. Extract the four aggregate indicators.
    aggregate_codes = [
        "con_act",
        "con_seas",
        "cur_act",
        "cur_seas",
    ]

    aggregate_records = []

    for code in aggregate_codes:
        if code not in by_code:
            raise ValueError(f"Aggregate indicator missing: {code}")

        row = by_code[code]

        aggregate_records.append({
            "series_code": code,
            "price_basis": row["price_basis"],
            "adjustment_status": row["adjustment_status"],
            "latest_yoy_growth_pct": row["latest_yoy_growth_pct"],
            "latest_mom_growth_pct": row["latest_mom_growth_pct"],
            "reference_period": LATEST_PERIOD,
        })

    # 3. Save analysis outputs.
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    write_csv(SECTOR_OUTPUT, sector_records)
    write_csv(AGGREGATE_OUTPUT, aggregate_records)

    report = [
        "SASTATFLOW ECONOMIC ANALYSIS SUMMARY",
        "=" * 60,
        f"reference_period: {LATEST_PERIOD}",
        f"industry_categories_compared: {len(sector_records)}",
        f"aggregate_indicators: {len(aggregate_records)}",
        "industry_comparison: seasonally adjusted current and constant prices",
        "ranking_basis: year-on-year constant-price growth",
        "growth_difference: current-price growth minus constant-price growth",
        "growth_difference_is_not_a_direct_inflation_measure: TRUE",
        "",
        "INDUSTRY PERFORMANCE RANKING",
    ]

    for row in sector_records:
        report.append(
            f"{row['constant_price_yoy_rank']}. "
            f"{row['industry_category']}: "
            f"{row['constant_price_yoy_pct']}% constant-price YoY"
        )

    report.extend([
        "",
        "OUTPUTS",
        str(SECTOR_OUTPUT),
        str(AGGREGATE_OUTPUT),
    ])

    REPORT_OUTPUT.write_text(
        "\n".join(report) + "\n",
        encoding="utf-8"
    )

    print("\n[1] INDUSTRY COMPARISON")
    print(f"Industries compared: {len(sector_records)}")
    print(f"Ranking period: {LATEST_PERIOD}")

    print("\n[2] AGGREGATE INDICATORS")
    print(f"Indicators extracted: {len(aggregate_records)}")

    print("\n[3] OUTPUTS")
    print(SECTOR_OUTPUT)
    print(AGGREGATE_OUTPUT)
    print(REPORT_OUTPUT)

    print("\nECONOMIC ANALYSIS DATASETS CREATED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
