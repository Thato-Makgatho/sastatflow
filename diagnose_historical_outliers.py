from pathlib import Path
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from statistics import mean, median, stdev
import csv

ROOT = Path(__file__).resolve().parent

FILE = (
    ROOT / "data/processed/retail_trade/analysis_202609/"
    "historical_sector_monthly_comparison.csv"
)

TARGET = "Retailers in textiles,clothing,footwear and leather goods"


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def period_index(label):
    year, month = map(int, label.split("-"))
    return year * 12 + month - 1


def optional_decimal(value):
    if value is None or value.strip() == "":
        return None
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric value: {value!r}") from exc


def main():
    if not FILE.is_file():
        raise FileNotFoundError(FILE)

    records = read_csv(FILE)
    grouped = defaultdict(list)

    for row in records:
        period = row["reference_period"]
        grouped[row["industry_category"]].append({
            "period": period,
            "ordinal": period_index(period),
            "growth": optional_decimal(
                row["constant_price_yoy_growth_pct"]
            ),
            "current": optional_decimal(
                row["constant_price_sales_r_million"]
            ),
        })

    print("=" * 75)
    print("SASTATFLOW - HISTORICAL GROWTH OUTLIER DIAGNOSTIC")
    print("=" * 75)
    print(f"Input observations: {len(records):,}")
    print(f"Industries: {len(grouped)}")

    print("\n[1] GROWTH DISTRIBUTION BY INDUSTRY")

    for industry, rows in sorted(grouped.items()):
        valid = [x["growth"] for x in rows if x["growth"] is not None]
        extreme = sorted(
            (x for x in rows if x["growth"] is not None),
            key=lambda x: abs(x["growth"]),
            reverse=True
        )

        print(f"\n{industry}")
        print(f"  Total monthly observations: {len(rows)}")
        print(f"  Valid YoY observations: {len(valid)}")
        print(f"  Missing YoY observations: {len(rows) - len(valid)}")

        if not valid:
            print("  No valid growth observations.")
            continue

        numeric = [float(x) for x in valid]

        print(f"  Minimum YoY: {min(valid):.4f}%")
        print(f"  Maximum YoY: {max(valid):.4f}%")
        print(f"  Mean YoY: {mean(numeric):.4f}%")
        print(f"  Median YoY: {median(numeric):.4f}%")
        print(f"  Sample standard deviation: {stdev(numeric):.4f} pp")
        print(f"  Absolute growth >= 25%: {sum(abs(v) >= 25 for v in valid)}")
        print(f"  Absolute growth >= 50%: {sum(abs(v) >= 50 for v in valid)}")
        print(f"  Absolute growth >= 100%: {sum(abs(v) >= 100 for v in valid)}")

        print("  Five largest absolute movements:")
        for item in extreme[:5]:
            print(f"    {item['period']}: {item['growth']:.4f}%")

    print("\n[2] TEN LARGEST TEXTILE GROWTH MOVEMENTS")

    textile = grouped.get(TARGET)

    if textile is None:
        raise ValueError(f"Target industry not found: {TARGET}")

    textile_by_period = {x["ordinal"]: x for x in textile}

    valid_textile = [
        x for x in textile if x["growth"] is not None
    ]

    for item in sorted(
        valid_textile,
        key=lambda x: abs(x["growth"]),
        reverse=True
    )[:10]:
        previous = textile_by_period.get(item["ordinal"] - 12)
        previous_sales = previous["current"] if previous else None

        print(
            f"{item['period']} | "
            f"YoY: {item['growth']:.4f}% | "
            f"Current constant-price sales: {item['current']} | "
            f"Previous-year sales: {previous_sales}"
        )

    print("\n[3] TEXTILE SERIES - FIRST 24 MONTHS")

    for item in sorted(textile, key=lambda x: x["ordinal"])[:24]:
        growth = (
            f"{item['growth']:.4f}%"
            if item["growth"] is not None
            else "Not available"
        )

        print(
            f"{item['period']} | "
            f"Constant-price sales: {item['current']} | "
            f"YoY growth: {growth}"
        )

    print("\nDIAGNOSTIC COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
