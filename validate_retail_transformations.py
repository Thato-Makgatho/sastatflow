from pathlib import Path
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import csv
import hashlib


ROOT = Path(__file__).resolve().parent
BASE = ROOT / "data/processed/retail_trade"

INPUT_FILE = BASE / "standardised_202609/retail_trade_sales_long.csv"
DERIVED_FILE = BASE / "analysis_202609/retail_trade_sales_derived.csv"
INVENTORY_FILE = BASE / "audit_202609/series_inventory.csv"
TRANSFORM_REPORT = BASE / "analysis_202609/transformation_summary.txt"

VALIDATION_REPORT = BASE / "analysis_202609/transformation_validation_summary.txt"

EXPECTED_ROWS = 6417
EXPECTED_YOY = 6117
EXPECTED_MOM = 3980
ADJUSTED = "Seasonally adjusted values"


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
    year, month = map(int, label.split("-"))
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid period: {label}")
    return year * 12 + month - 1


def calculate_growth(current, previous):
    if previous is None or previous == 0:
        return ""

    result = (
        (current / previous) - Decimal("1")
    ) * Decimal("100")

    return format(
        result.quantize(Decimal("0.000001")),
        "f"
    )


def main():
    print("=" * 70)
    print("SASTATFLOW - INDEPENDENT TRANSFORMATION VALIDATION")
    print("=" * 70)

    for path in [
        INPUT_FILE,
        DERIVED_FILE,
        INVENTORY_FILE,
        TRANSFORM_REPORT
    ]:
        if not path.is_file():
            raise FileNotFoundError(path)

    original = read_csv(INPUT_FILE)
    derived = read_csv(DERIVED_FILE)
    inventory = read_csv(INVENTORY_FILE)

    if len(original) != EXPECTED_ROWS:
        raise ValueError("Unexpected original dataset size.")

    if len(derived) != EXPECTED_ROWS:
        raise ValueError("Unexpected derived dataset size.")

    # Verify the transformation report's hashes.
    report = TRANSFORM_REPORT.read_text(encoding="utf-8-sig")

    input_hash = sha256_file(INPUT_FILE)
    output_hash = sha256_file(DERIVED_FILE)

    assert f"input_sha256: {input_hash}" in report, (
        "Input checksum does not match transformation report."
    )

    assert f"output_sha256: {output_hash}" in report, (
        "Output checksum does not match transformation report."
    )

    print("\n[1] FILE INTEGRITY: PASSED")

    # Build original observations and detect duplicate keys.
    original_map = {}
    grouped = defaultdict(list)

    for row in original:
        key = (row["series_code"], row["reference_period"])

        if key in original_map:
            raise ValueError(f"Duplicate original observation: {key}")

        original_map[key] = row

        grouped[row["series_code"]].append({
            "ordinal": period_index(row["reference_period"]),
            "value": Decimal(row["value"]),
            "key": key,
        })

    derived_map = {}

    for row in derived:
        key = (row["series_code"], row["reference_period"])

        if key in derived_map:
            raise ValueError(f"Duplicate derived observation: {key}")

        derived_map[key] = row

    if set(original_map) != set(derived_map):
        raise ValueError("Original and derived observation keys differ.")

    print("[2] OBSERVATION PRESERVATION: PASSED")

    # Check every original field is preserved.
    original_fields = list(original[0].keys())

    for key, source_row in original_map.items():
        output_row = derived_map[key]

        for field in original_fields:
            if output_row.get(field) != source_row[field]:
                raise ValueError(
                    f"Original field changed: {key}, {field}"
                )

    print("[3] ORIGINAL VALUES AND METADATA: PASSED")

    inventory_map = {
        item["series_code"]: item
        for item in inventory
    }

    if set(grouped) != set(inventory_map):
        raise ValueError("Series inventory mismatch.")

    yoy_count = 0
    mom_count = 0

    # Independently recalculate every growth observation.
    for code, observations in grouped.items():

        observations.sort(key=lambda x: x["ordinal"])

        ordinals = [x["ordinal"] for x in observations]

        if any(
            b != a + 1
            for a, b in zip(ordinals, ordinals[1:])
        ):
            raise ValueError(f"Unexpected period gap: {code}")

        values = {
            item["ordinal"]: item["value"]
            for item in observations
        }

        is_adjusted = (
            inventory_map[code]["adjustment_status"] == ADJUSTED
        )

        for item in observations:
            key = item["key"]
            ordinal = item["ordinal"]
            current = item["value"]
            output_row = derived_map[key]

            expected_yoy = calculate_growth(
                current,
                values.get(ordinal - 12)
            )

            expected_mom = ""

            if is_adjusted:
                expected_mom = calculate_growth(
                    current,
                    values.get(ordinal - 1)
                )

            actual_yoy = output_row["yoy_growth_pct"]
            actual_mom = output_row["mom_growth_pct"]

            if actual_yoy != expected_yoy:
                raise ValueError(
                    f"YoY mismatch: {key}. "
                    f"Expected {expected_yoy}, got {actual_yoy}"
                )

            if actual_mom != expected_mom:
                raise ValueError(
                    f"MoM mismatch: {key}. "
                    f"Expected {expected_mom}, got {actual_mom}"
                )

            if expected_yoy != "":
                yoy_count += 1

            if expected_mom != "":
                mom_count += 1

    if yoy_count != EXPECTED_YOY:
        raise ValueError(
            f"YoY count mismatch: {yoy_count}"
        )

    if mom_count != EXPECTED_MOM:
        raise ValueError(
            f"MoM count mismatch: {mom_count}"
        )

    print("[4] YEAR-ON-YEAR RECALCULATION: PASSED")
    print("[5] MONTH-ON-MONTH RECALCULATION: PASSED")

    # Check series count and report final results.
    assert len(inventory_map) == 25

    report_lines = [
        "SASTATFLOW INDEPENDENT TRANSFORMATION VALIDATION",
        "=" * 60,
        f"original_observations: {len(original)}",
        f"derived_observations: {len(derived)}",
        f"series_validated: {len(inventory_map)}",
        f"yoy_values_validated: {yoy_count}",
        f"mom_values_validated: {mom_count}",
        "original_values_preserved: PASSED",
        "metadata_preserved: PASSED",
        "yoy_recalculation: PASSED",
        "mom_recalculation: PASSED",
        "duplicate_observations: 0",
        "missing_observations: 0",
        "unexpected_period_gaps: 0",
        f"input_sha256: {input_hash}",
        f"derived_sha256: {output_hash}",
        "validation_status: PASSED",
    ]

    VALIDATION_REPORT.write_text(
        "\n".join(report_lines) + "\n",
        encoding="utf-8"
    )

    print("\n" + "=" * 70)
    print("VALIDATION SUMMARY")
    print("=" * 70)
    print(f"Original observations: {len(original):,}")
    print(f"Derived observations: {len(derived):,}")
    print(f"Series validated: {len(inventory_map)}")
    print(f"YoY values independently checked: {yoy_count:,}")
    print(f"MoM values independently checked: {mom_count:,}")
    print("Original values preserved: PASSED")
    print("Metadata preserved: PASSED")
    print("Growth recalculations: PASSED")
    print("Missing observations: 0")
    print("Duplicate observations: 0")
    print(f"Validation report: {VALIDATION_REPORT}")

    print("\nINDEPENDENT TRANSFORMATION VALIDATION PASSED.")


if __name__ == "__main__":
    main()
