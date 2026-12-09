from pathlib import Path
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import csv
import hashlib


ROOT = Path(__file__).resolve().parent

BASE = ROOT / "data/processed/retail_trade"
INPUT_DIR = BASE / "standardised_202609"
AUDIT_DIR = BASE / "audit_202609"

INPUT_FILE = INPUT_DIR / "retail_trade_sales_long.csv"
SERIES_FILE = AUDIT_DIR / "series_inventory.csv"

OUTPUT_DIR = BASE / "analysis_202609"
OUTPUT_FILE = OUTPUT_DIR / "retail_trade_sales_derived.csv"
SUMMARY_FILE = OUTPUT_DIR / "series_growth_summary.csv"
REPORT_FILE = OUTPUT_DIR / "transformation_summary.txt"

EXPECTED_SERIES = 25
EXPECTED_OBSERVATIONS = 6417
EXPECTED_YOY = 6117
EXPECTED_MOM = 3980

SEASONALLY_ADJUSTED = "Seasonally adjusted values"


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha256_file(path):
    digest = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def period_index(label):
    try:
        year, month = map(int, label.split("-"))
    except (ValueError, AttributeError):
        raise ValueError(f"Invalid reference period: {label}")

    if month < 1 or month > 12:
        raise ValueError(f"Invalid month in reference period: {label}")

    return year * 12 + month - 1


def percentage_change(current, previous):
    if previous is None or previous == 0:
        return ""

    result = ((current / previous) - Decimal("1")) * Decimal("100")

    return format(result.quantize(Decimal("0.000001")), "f")


def write_csv(path, records, fields):
    temporary = path.with_suffix(path.suffix + ".tmp")

    with temporary.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)

    temporary.replace(path)


def main():
    print("=" * 75)
    print("SASTATFLOW - RETAIL TRADE STATISTICAL TRANSFORMATIONS")
    print("=" * 75)

    for path in [INPUT_FILE, SERIES_FILE]:
        if not path.is_file():
            raise FileNotFoundError(path)

    records = read_csv(INPUT_FILE)
    inventory = read_csv(SERIES_FILE)

    if len(records) != EXPECTED_OBSERVATIONS:
        raise ValueError(
            f"Expected {EXPECTED_OBSERVATIONS} observations; "
            f"found {len(records)}."
        )

    if len(inventory) != EXPECTED_SERIES:
        raise ValueError("Unexpected series inventory size.")

    source_hash = sha256_file(INPUT_FILE)

    by_series = defaultdict(list)
    seen_keys = set()

    for record in records:
        code = record["series_code"]
        label = record["reference_period"]
        key = (code, label)

        if key in seen_keys:
            raise ValueError(f"Duplicate observation: {key}")

        seen_keys.add(key)

        try:
            value = Decimal(record["value"])
        except InvalidOperation:
            raise ValueError(f"Invalid value: {key}")

        if not value.is_finite():
            raise ValueError(f"Non-finite value: {key}")

        ordinal = period_index(label)

        by_series[code].append({
            "record": record,
            "ordinal": ordinal,
            "value": value,
        })

    inventory_map = {item["series_code"]: item for item in inventory}

    if set(by_series) != set(inventory_map):
        raise ValueError("Series codes do not match the audit inventory.")

    derived_records = []
    growth_summary = []

    total_yoy = 0
    total_mom = 0

    for code, item in inventory_map.items():
        observations = sorted(
            by_series[code],
            key=lambda x: x["ordinal"]
        )

        # No missing or duplicated months are allowed within coverage.
        ordinals = [x["ordinal"] for x in observations]

        if any(b != a + 1 for a, b in zip(ordinals, ordinals[1:])):
            raise ValueError(f"Unexpected period gap in {code}.")

        value_by_period = {
            x["ordinal"]: x["value"]
            for x in observations
        }

        is_adjusted = (
            item["adjustment_status"] == SEASONALLY_ADJUSTED
        )

        series_yoy = 0
        series_mom = 0
        latest_yoy = ""
        latest_yoy_period = ""
        latest_mom = ""
        latest_mom_period = ""

        for observation in observations:
            record = dict(observation["record"])
            ordinal = observation["ordinal"]
            current = observation["value"]

            # Year-on-year growth: same month 12 months earlier.
            previous_year = value_by_period.get(ordinal - 12)

            yoy = percentage_change(current, previous_year)

            # Month-on-month growth is calculated only for
            # seasonally adjusted series.
            if is_adjusted:
                previous_month = value_by_period.get(ordinal - 1)
                mom = percentage_change(current, previous_month)
            else:
                mom = ""

            record["mom_growth_pct"] = mom
            record["yoy_growth_pct"] = yoy

            if yoy != "":
                series_yoy += 1
                total_yoy += 1
                latest_yoy = yoy
                latest_yoy_period = record["reference_period"]

            if mom != "":
                series_mom += 1
                total_mom += 1
                latest_mom = mom
                latest_mom_period = record["reference_period"]

            derived_records.append(record)

        price_measure = (
            "Constant-price measure"
            if item["price_basis"] == "At constant prices"
            else "Current-price measure (nominal)"
        )

        growth_summary.append({
            "series_code": code,
            "classification_type": item["classification_type"],
            "industry_category": item["industry_category"],
            "price_basis": item["price_basis"],
            "adjustment_status": item["adjustment_status"],
            "price_measure_interpretation": price_measure,
            "observations": len(observations),
            "first_period": observations[0]["record"]["reference_period"],
            "last_period": observations[-1]["record"]["reference_period"],
            "yoy_growth_observations": series_yoy,
            "latest_yoy_period": latest_yoy_period,
            "latest_yoy_growth_pct": latest_yoy,
            "mom_growth_observations": series_mom,
            "latest_mom_period": latest_mom_period,
            "latest_mom_growth_pct": latest_mom,
        })

    if total_yoy != EXPECTED_YOY:
        raise ValueError(
            f"Expected {EXPECTED_YOY} YoY values; got {total_yoy}."
        )

    if total_mom != EXPECTED_MOM:
        raise ValueError(
            f"Expected {EXPECTED_MOM} MoM values; got {total_mom}."
        )

    if len(derived_records) != EXPECTED_OBSERVATIONS:
        raise ValueError("Derived dataset observation count changed.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    data_fields = list(records[0].keys()) + [
        "mom_growth_pct",
        "yoy_growth_pct",
    ]

    summary_fields = list(growth_summary[0].keys())

    write_csv(OUTPUT_FILE, derived_records, data_fields)
    write_csv(SUMMARY_FILE, growth_summary, summary_fields)

    output_hash = sha256_file(OUTPUT_FILE)

    report = [
        "SASTATFLOW RETAIL TRADE TRANSFORMATION SUMMARY",
        "=" * 65,
        f"input_file: {INPUT_FILE.name}",
        f"input_sha256: {source_hash}",
        f"output_file: {OUTPUT_FILE.name}",
        f"output_sha256: {output_hash}",
        f"series_processed: {EXPECTED_SERIES}",
        f"observations_preserved: {len(derived_records)}",
        f"yoy_growth_observations: {total_yoy}",
        f"mom_growth_observations: {total_mom}",
        "yoy_method: same month in previous year",
        "mom_method: previous month, seasonally adjusted series only",
        "missing_values: retained as blanks; no imputation",
        "source_observations_modified: no",
        "transformation_status: SUCCESS",
        "",
        "INTERPRETATION:",
        "Current-price growth is nominal and is not CPI-adjusted.",
        "Constant-price growth is a volume-related measure.",
        "Month-on-month growth is calculated only for seasonally adjusted series.",
        "Year-on-year growth uses a 12-month comparison for all series.",
    ]

    REPORT_FILE.write_text(
        "\n".join(report) + "\n",
        encoding="utf-8"
    )

    print("\n[1] INPUT VERIFICATION")
    print(f"Input observations: {len(records):,}")
    print(f"Input SHA-256: {source_hash}")

    print("\n[2] TRANSFORMATIONS")
    print(f"Series processed: {EXPECTED_SERIES}")
    print(f"Observations preserved: {len(derived_records):,}")
    print(f"Year-on-year growth values: {total_yoy:,}")
    print(f"Month-on-month growth values: {total_mom:,}")

    print("\n[3] QUALITY CONTROLS")
    print("Duplicate observations: 0")
    print("Unexpected period gaps: 0")
    print("Series coverage preserved: PASSED")
    print("Observation count reconciliation: PASSED")

    print("\n[4] OUTPUTS")
    print(f"Derived dataset: {OUTPUT_FILE}")
    print(f"Growth summary: {SUMMARY_FILE}")
    print(f"Transformation report: {REPORT_FILE}")
    print(f"Output SHA-256: {output_hash}")

    print("\nSTATISTICAL TRANSFORMATIONS COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
