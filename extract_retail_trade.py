from pathlib import Path
from datetime import datetime
import csv
import hashlib
import math

from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string


ROOT = Path(__file__).resolve().parent

SOURCE = (
    ROOT / "data/raw/stats_sa/retail_trade/"
    "extracted/202609/EXCEL/"
    "Retail trade sales from 2002.xlsx"
)

AUDIT_DIR = (
    ROOT / "data/processed/retail_trade/audit_202609"
)

OUTPUT_DIR = (
    ROOT / "data/processed/retail_trade/standardised_202609"
)

SERIES_FILE = AUDIT_DIR / "series_inventory.csv"
PERIOD_FILE = AUDIT_DIR / "period_inventory.csv"
SUMMARY_FILE = AUDIT_DIR / "audit_summary.txt"

OUTPUT_FILE = OUTPUT_DIR / "retail_trade_sales_long.csv"
REPORT_FILE = OUTPUT_DIR / "extraction_summary.txt"

EXPECTED_SERIES = 25
EXPECTED_PERIODS = 297
EXPECTED_OBSERVATIONS = 6417
EXPECTED_SHEET = "Retail trade sales from 2002"


def require_file(path):
    if not path.is_file():
        raise FileNotFoundError(f"Required file not found: {path}")


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha256_file(path):
    digest = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def read_audit_hash(path):
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("source_workbook_sha256:"):
            return line.split(":", 1)[1].strip()

    raise ValueError("Source SHA-256 not found in audit summary.")


def main():
    print("=" * 75)
    print("SASTATFLOW - RETAIL TRADE DATA EXTRACTION")
    print("=" * 75)

    for path in (SOURCE, SERIES_FILE, PERIOD_FILE, SUMMARY_FILE):
        require_file(path)

    series = read_csv(SERIES_FILE)
    periods = read_csv(PERIOD_FILE)

    if len(series) != EXPECTED_SERIES:
        raise ValueError(
            f"Expected {EXPECTED_SERIES} series; found {len(series)}."
        )

    if len(periods) != EXPECTED_PERIODS:
        raise ValueError(
            f"Expected {EXPECTED_PERIODS} periods; found {len(periods)}."
        )

    series_codes = [item["series_code"] for item in series]

    if len(set(series_codes)) != len(series_codes):
        raise ValueError("Duplicate series codes in series inventory.")

    period_labels = [item["reference_period"] for item in periods]

    if len(set(period_labels)) != len(period_labels):
        raise ValueError("Duplicate reference periods in period inventory.")

    period_columns = []

    for item in periods:
        datetime.strptime(item["reference_period"], "%Y-%m")

        period_columns.append(
            {
                "period_code": item["period_code"],
                "reference_period": item["reference_period"],
                "excel_column": item["excel_column"],
                "column_index": column_index_from_string(
                    item["excel_column"]
                ),
            }
        )

    period_columns.sort(key=lambda x: x["column_index"])

    column_indices = [p["column_index"] for p in period_columns]

    if any(
        b != a + 1
        for a, b in zip(column_indices, column_indices[1:])
    ):
        raise ValueError("Monthly Excel columns are not consecutive.")

    source_hash = sha256_file(SOURCE)
    audited_hash = read_audit_hash(SUMMARY_FILE)

    if source_hash != audited_hash:
        raise ValueError(
            "Source workbook SHA-256 does not match the completed audit."
        )

    print("\n[1] SOURCE VERIFICATION")
    print(f"Workbook: {SOURCE.name}")
    print(f"SHA-256 verified: {source_hash}")

    print("\n[2] EXTRACTION CONFIGURATION")
    print(f"Series: {len(series)}")
    print(f"Periods: {len(period_columns)}")
    print(
        f"Coverage: {period_columns[0]['reference_period']} "
        f"to {period_columns[-1]['reference_period']}"
    )

    workbook = load_workbook(
        SOURCE,
        read_only=True,
        data_only=True
    )

    try:
        if EXPECTED_SHEET not in workbook.sheetnames:
            raise ValueError(
                f"Expected worksheet not found. "
                f"Available sheets: {workbook.sheetnames}"
            )

        ws = workbook[EXPECTED_SHEET]

        # Read only the 25 known statistical rows and required columns.
        first_row = min(int(s["excel_row"]) for s in series)
        last_row = max(int(s["excel_row"]) for s in series)
        last_column = max(column_indices)

        worksheet_rows = {}

        for excel_row, values in enumerate(
            ws.iter_rows(
                min_row=first_row,
                max_row=last_row,
                min_col=1,
                max_col=last_column,
                values_only=True
            ),
            start=first_row
        ):
            worksheet_rows[excel_row] = values

    finally:
        workbook.close()

    output_records = []
    counts_by_series = {}
    unique_keys = set()

    for item in series:
        excel_row = int(item["excel_row"])

        if excel_row not in worksheet_rows:
            raise ValueError(f"Missing worksheet row: {excel_row}")

        row_values = worksheet_rows[excel_row]
        series_code = item["series_code"]
        series_count = 0

        for period in period_columns:
            raw_value = row_values[period["column_index"] - 1]

            if raw_value is None or raw_value == "":
                continue

            if isinstance(raw_value, bool) or not isinstance(
                raw_value, (int, float)
            ):
                raise ValueError(
                    f"Nonnumeric value in {series_code}, "
                    f"{period['reference_period']}: {raw_value!r}"
                )

            numeric_value = float(raw_value)

            if not math.isfinite(numeric_value):
                raise ValueError(
                    f"Non-finite value in {series_code}, "
                    f"{period['reference_period']}"
                )

            key = (series_code, period["reference_period"])

            if key in unique_keys:
                raise ValueError(f"Duplicate observation: {key}")

            unique_keys.add(key)

            output_records.append(
                {
                    "reference_period": period["reference_period"],
                    "period_code": period["period_code"],
                    "series_code": series_code,
                    "classification_type": item["classification_type"],
                    "industry_category": item["industry_category"],
                    "price_basis": item["price_basis"],
                    "adjustment_status": item["adjustment_status"],
                    "unit": item["unit"],
                    "frequency": item["frequency"],
                    "value": format(numeric_value, ".15g"),
                    "source_workbook": SOURCE.name,
                    "source_sha256": source_hash,
                    "source_excel_row": excel_row,
                    "source_excel_column": period["excel_column"],
                }
            )

            series_count += 1

        expected_count = int(item["numeric_observations"])

        if series_count != expected_count:
            raise ValueError(
                f"Observation count mismatch for {series_code}: "
                f"expected {expected_count}, extracted {series_count}"
            )

        counts_by_series[series_code] = series_count

    if len(output_records) != EXPECTED_OBSERVATIONS:
        raise ValueError(
            f"Expected {EXPECTED_OBSERVATIONS} observations; "
            f"extracted {len(output_records)}."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    fields = [
        "reference_period",
        "period_code",
        "series_code",
        "classification_type",
        "industry_category",
        "price_basis",
        "adjustment_status",
        "unit",
        "frequency",
        "value",
        "source_workbook",
        "source_sha256",
        "source_excel_row",
        "source_excel_column",
    ]

    temporary_file = OUTPUT_FILE.with_suffix(".csv.tmp")

    with temporary_file.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(output_records)

    temporary_file.replace(OUTPUT_FILE)

    output_hash = sha256_file(OUTPUT_FILE)

    report = [
        "SASTATFLOW RETAIL TRADE EXTRACTION SUMMARY",
        "=" * 55,
        f"source_workbook: {SOURCE.name}",
        f"source_sha256: {source_hash}",
        f"output_file: {OUTPUT_FILE.name}",
        f"output_sha256: {output_hash}",
        f"series_extracted: {len(series)}",
        f"periods_available: {len(period_columns)}",
        f"observations_extracted: {len(output_records)}",
        f"unique_observation_keys: {len(unique_keys)}",
        f"first_period: {period_columns[0]['reference_period']}",
        f"last_period: {period_columns[-1]['reference_period']}",
        "duplicate_observations: 0",
        "nonnumeric_observations: 0",
        "audit_count_reconciliation: PASSED",
        "source_checksum_verification: PASSED",
        "extraction_status: SUCCESS",
        "",
        "OBSERVATIONS BY SERIES",
    ]

    for code, count in counts_by_series.items():
        report.append(f"{code}: {count}")

    REPORT_FILE.write_text(
        "\n".join(report) + "\n",
        encoding="utf-8"
    )

    print("\n[3] EXTRACTION QUALITY CHECKS")
    print(f"Series extracted: {len(series)}")
    print(f"Observations extracted: {len(output_records):,}")
    print(f"Unique observation keys: {len(unique_keys):,}")
    print("Duplicate observations: 0")
    print("Nonnumeric observations: 0")
    print("Audit count reconciliation: PASSED")
    print("Source checksum verification: PASSED")

    print("\n[4] OUTPUT FILES")
    print(f"Dataset: {OUTPUT_FILE}")
    print(f"Report: {REPORT_FILE}")
    print(f"Dataset SHA-256: {output_hash}")

    print("\nEXTRACTION COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
