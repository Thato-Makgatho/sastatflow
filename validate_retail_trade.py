from pathlib import Path
import csv
import hashlib
import math

from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string


ROOT = Path(__file__).resolve().parent

SOURCE = ROOT / "data/raw/stats_sa/retail_trade/extracted/202609/EXCEL/Retail trade sales from 2002.xlsx"

AUDIT = ROOT / "data/processed/retail_trade/audit_202609"
OUTPUT = ROOT / "data/processed/retail_trade/standardised_202609"

SERIES_FILE = AUDIT / "series_inventory.csv"
PERIOD_FILE = AUDIT / "period_inventory.csv"
SUMMARY_FILE = AUDIT / "audit_summary.txt"
DATA_FILE = OUTPUT / "retail_trade_sales_long.csv"

SHEET = "Retail trade sales from 2002"

METADATA_FIELDS = [
    "classification_type",
    "industry_category",
    "price_basis",
    "adjustment_status",
    "unit",
    "frequency",
]


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    print("=" * 70)
    print("SASTATFLOW - INDEPENDENT RETAIL DATA VALIDATION")
    print("=" * 70)

    for path in [SOURCE, SERIES_FILE, PERIOD_FILE, SUMMARY_FILE, DATA_FILE]:
        if not path.is_file():
            raise FileNotFoundError(path)

    series = read_csv(SERIES_FILE)
    periods = read_csv(PERIOD_FILE)
    records = read_csv(DATA_FILE)

    # 1. Verify source identity
    source_hash = sha256_file(SOURCE)

    summary = SUMMARY_FILE.read_text(encoding="utf-8-sig")
    audited_hash = next(
        line.split(":", 1)[1].strip()
        for line in summary.splitlines()
        if line.startswith("source_workbook_sha256:")
    )

    assert source_hash == audited_hash, "Source checksum mismatch."

    print("\n[1] SOURCE INTEGRITY: PASSED")

    # 2. Verify inventory and output dimensions
    assert len(series) == 25, "Unexpected series inventory count."
    assert len(periods) == 297, "Unexpected period inventory count."
    assert len(records) == 6417, "Unexpected output observation count."

    series_map = {s["series_code"]: s for s in series}
    period_map = {p["reference_period"]: p for p in periods}

    assert len(series_map) == 25, "Duplicate series inventory codes."
    assert len(period_map) == 297, "Duplicate period inventory entries."

    print("[2] INVENTORY DIMENSIONS: PASSED")

    # 3. Read the original workbook's required data range
    first_row = min(int(s["excel_row"]) for s in series)
    last_row = max(int(s["excel_row"]) for s in series)
    last_column = max(
        column_index_from_string(p["excel_column"])
        for p in periods
    )

    workbook = load_workbook(
        SOURCE,
        read_only=True,
        data_only=True
    )

    try:
        assert SHEET in workbook.sheetnames, "Expected worksheet missing."
        ws = workbook[SHEET]

        source_rows = {
            row_number: values
            for row_number, values in enumerate(
                ws.iter_rows(
                    min_row=first_row,
                    max_row=last_row,
                    min_col=1,
                    max_col=last_column,
                    values_only=True
                ),
                start=first_row
            )
        }

    finally:
        workbook.close()

    # 4. Build independent expected observations from source cells
    expected = {}

    for item in series:
        row_number = int(item["excel_row"])
        source_row = source_rows[row_number]

        for period in periods:
            column_number = column_index_from_string(
                period["excel_column"]
            )

            value = source_row[column_number - 1]

            if value is None or value == "":
                continue

            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(
                    f"Unexpected nonnumeric source value: "
                    f"{item['series_code']} / {period['reference_period']}"
                )

            key = (item["series_code"], period["reference_period"])

            expected[key] = {
                "value": float(value),
                "series": item,
                "period": period,
                "row": row_number,
            }

    assert len(expected) == 6417, (
        f"Source produced {len(expected)} observations, not 6417."
    )

    print("[3] ORIGINAL WORKBOOK RE-READ: PASSED")

    # 5. Reconcile every extracted record with its source cell
    actual_keys = set()
    counts = {code: 0 for code in series_map}

    for record in records:
        code = record["series_code"]
        period_label = record["reference_period"]
        key = (code, period_label)

        if key in actual_keys:
            raise ValueError(f"Duplicate output observation: {key}")

        actual_keys.add(key)

        if key not in expected:
            raise ValueError(f"Unexpected output observation: {key}")

        source = expected[key]
        item = source["series"]
        period = source["period"]

        value = float(record["value"])

        if not math.isclose(
            value, source["value"], rel_tol=1e-12, abs_tol=1e-12
        ):
            raise ValueError(
                f"Value mismatch for {key}: "
                f"output={value}, source={source['value']}"
            )

        for field in METADATA_FIELDS:
            if record[field] != item[field]:
                raise ValueError(
                    f"Metadata mismatch: {key}, field={field}"
                )

        if record["period_code"] != period["period_code"]:
            raise ValueError(f"Period code mismatch: {key}")

        if record["source_excel_row"] != str(source["row"]):
            raise ValueError(f"Excel row reference mismatch: {key}")

        if record["source_excel_column"] != period["excel_column"]:
            raise ValueError(f"Excel column reference mismatch: {key}")

        if record["source_sha256"] != source_hash:
            raise ValueError(f"Source hash mismatch in output: {key}")

        counts[code] += 1

    if actual_keys != set(expected):
        missing = set(expected) - actual_keys
        extra = actual_keys - set(expected)
        raise ValueError(
            f"Observation reconciliation failed. "
            f"Missing={len(missing)}, extra={len(extra)}"
        )

    print("[4] ALL 6,417 OBSERVATIONS MATCH SOURCE: PASSED")

    # 6. Reconcile each series with its audit inventory
    for code, item in series_map.items():
        audited_count = int(item["numeric_observations"])

        if counts[code] != audited_count:
            raise ValueError(
                f"Series count mismatch: {code}. "
                f"Expected {audited_count}, got {counts[code]}"
            )

    print("[5] SERIES-BY-SERIES RECONCILIATION: PASSED")

    # 7. Final summary
    output_hash = sha256_file(DATA_FILE)

    print("\n" + "=" * 70)
    print("VALIDATION SUMMARY")
    print("=" * 70)
    print(f"Series validated:       {len(series)}")
    print(f"Periods in inventory:   {len(periods)}")
    print(f"Observations validated: {len(records):,}")
    print(f"Unique observations:   {len(actual_keys):,}")
    print("Value mismatches:       0")
    print("Metadata mismatches:    0")
    print("Missing observations:  0")
    print("Unexpected observations: 0")
    print("Duplicate observations: 0")
    print("Series reconciliation:  PASSED")
    print("Source checksum:        PASSED")
    print(f"Dataset SHA-256:        {output_hash}")

    print("\nINDEPENDENT VALIDATION PASSED.")


if __name__ == "__main__":
    main()
