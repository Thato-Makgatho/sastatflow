from pathlib import Path
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from datetime import date
from hashlib import sha256
from collections import Counter
import csv
import math
import re

ROOT = Path.cwd()

WORKBOOK = (
    ROOT / "data" / "raw" / "stats_sa" / "retail_trade"
    / "extracted" / "202609" / "EXCEL"
    / "Retail trade sales from 2002.xlsx"
)

ZIP_FILE = (
    ROOT / "data" / "raw" / "stats_sa" / "retail_trade"
    / "original"
    / "P6242.1 Retail trade sales (New time series) "
    "from January 2002_202609.zip"
)

OUTPUT = (
    ROOT / "data" / "processed" / "retail_trade"
    / "audit_202609"
)


def is_numeric(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def is_blank(value):
    return value is None or (
        isinstance(value, str) and value.strip() == ""
    )


def make_month_range(start, end):
    periods = []
    year, month = start.year, start.month

    while (year, month) <= (end.year, end.month):
        periods.append(date(year, month, 1))
        month += 1

        if month == 13:
            month = 1
            year += 1

    return periods


def write_csv(filepath, records):
    if not records:
        print(f"WARNING: No records to write to {filepath.name}")
        return

    with filepath.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(records[0].keys())
        )
        writer.writeheader()
        writer.writerows(records)


if not WORKBOOK.is_file():
    raise FileNotFoundError(WORKBOOK)

OUTPUT.mkdir(parents=True, exist_ok=True)

print("=" * 85)
print("SASTATFLOW - RETAIL TRADE STATISTICAL AUDIT")
print("=" * 85)

# --------------------------------------------------
# 1. SOURCE VERIFICATION
# --------------------------------------------------

print("\n[1] SOURCE VERIFICATION")

print("Workbook:", WORKBOOK.name)
print("Workbook size:", f"{WORKBOOK.stat().st_size:,}", "bytes")
print("Workbook SHA-256:", sha256(WORKBOOK.read_bytes()).hexdigest())

if ZIP_FILE.exists():
    zip_hash = sha256(ZIP_FILE.read_bytes()).hexdigest()
    expected_hash = (
        "4F4088B6CDB5B5078037B3A0631B66036B2712BE541A9545FD9ED288B9BEBC7A"
    )

    print("Original ZIP SHA-256:", zip_hash)
    print("ZIP hash matches acquisition record:",
          zip_hash.upper() == expected_hash)

else:
    print("WARNING: Original ZIP not found.")

# --------------------------------------------------
# 2. WORKBOOK AND PERIOD STRUCTURE
# --------------------------------------------------

wb = load_workbook(
    WORKBOOK,
    read_only=True,
    data_only=True
)

ws = wb["Retail trade sales from 2002"]

print("\n[2] WORKBOOK STRUCTURE")
print("Worksheet:", ws.title)
print("Rows:", ws.max_row)
print("Columns:", ws.max_column)

period_columns = []
invalid_headers = []

for col in range(10, ws.max_column + 1):
    raw = ws.cell(1, col).value

    match = re.fullmatch(
        r"MO(\d{2})(\d{4})",
        str(raw).strip()
    )

    if not match:
        invalid_headers.append({
            "excel_column": get_column_letter(col),
            "header": str(raw)
        })
        continue

    month = int(match.group(1))
    year = int(match.group(2))

    try:
        period = date(year, month, 1)
    except ValueError:
        invalid_headers.append({
            "excel_column": get_column_letter(col),
            "header": str(raw)
        })
        continue

    period_columns.append({
        "column": col,
        "excel_column": get_column_letter(col),
        "code": str(raw),
        "period": period
    })

if not period_columns:
    raise ValueError("No valid monthly period headers identified.")

period_dates = [
    item["period"] for item in period_columns
]

period_counts = Counter(period_dates)

expected_dates = make_month_range(
    min(period_dates),
    max(period_dates)
)

missing_headers = sorted(
    set(expected_dates) - set(period_dates)
)

duplicate_headers = [
    period for period, count in period_counts.items()
    if count > 1
]

print("\n[3] MONTHLY PERIOD AUDIT")
print("Monthly columns:", len(period_columns))
print("First period:", min(period_dates))
print("Last period:", max(period_dates))
print("First Excel column:", period_columns[0]["excel_column"])
print("Last Excel column:", period_columns[-1]["excel_column"])
print("Expected continuous months:", len(expected_dates))
print("Missing period headers:", len(missing_headers))
print("Duplicate period headers:", len(duplicate_headers))
print("Invalid period headers:", len(invalid_headers))

period_inventory = [
    {
        "period_code": item["code"],
        "reference_period": item["period"].strftime("%Y-%m"),
        "excel_column": item["excel_column"]
    }
    for item in period_columns
]

# --------------------------------------------------
# 3. SERIES-BY-SERIES AUDIT
# --------------------------------------------------

print("\n" + "=" * 85)
print("[4] SERIES-BY-SERIES AUDIT")
print("=" * 85)

series_inventory = []

for row in range(9, 34):

    metadata = [
        ws.cell(row, col).value
        for col in range(1, 10)
    ]

    observations = []
    numeric_observations = []
    nonnumeric_observations = []

    for item in period_columns:
        value = ws.cell(row, item["column"]).value

        if is_blank(value):
            continue

        observations.append((item, value))

        if is_numeric(value):
            numeric_observations.append((item, float(value)))
        else:
            nonnumeric_observations.append(
                (item["code"], str(value))
            )

    numeric_periods = {
        item["period"]
        for item, value in numeric_observations
    }

    if numeric_observations:

        first_item, first_value = numeric_observations[0]
        last_item, last_value = numeric_observations[-1]

        first_period = first_item["period"]
        last_period = last_item["period"]

        first_label = first_period.strftime("%Y-%m")
        last_label = last_period.strftime("%Y-%m")

        # Only count missing observations between the
        # first and last available numeric observations.
        expected_inside = [
            period for period in expected_dates
            if first_period <= period <= last_period
        ]

        internal_missing = [
            period for period in expected_inside
            if period not in numeric_periods
        ]

        leading_missing = sum(
            period < first_period for period in period_dates
        )

        trailing_missing = sum(
            period > last_period for period in period_dates
        )

        values = [
            value for _, value in numeric_observations
        ]

        minimum = min(values)
        maximum = max(values)

        negative_count = sum(value < 0 for value in values)
        zero_count = sum(value == 0 for value in values)

    else:

        first_label = "NONE"
        last_label = "NONE"
        first_value = None
        last_value = None
        minimum = None
        maximum = None
        negative_count = 0
        zero_count = 0
        internal_missing = []
        leading_missing = len(period_columns)
        trailing_missing = 0

    result = {
        "excel_row": row,
        "series_code": metadata[2],
        "classification_type": metadata[3],
        "industry_category": metadata[4],
        "price_basis": metadata[5],
        "adjustment_status": metadata[6],
        "unit": metadata[7],
        "frequency": metadata[8],
        "nonempty_cells": len(observations),
        "numeric_observations": len(numeric_observations),
        "nonnumeric_observations": len(nonnumeric_observations),
        "first_numeric_period": first_label,
        "last_numeric_period": last_label,
        "first_numeric_value": first_value,
        "last_numeric_value": last_value,
        "minimum_numeric_value": minimum,
        "maximum_numeric_value": maximum,
        "negative_observations": negative_count,
        "zero_observations": zero_count,
        "internal_missing_months": len(internal_missing),
        "leading_blank_months": leading_missing,
        "trailing_blank_months": trailing_missing,
        "internal_missing_periods": ";".join(
            period.strftime("%Y-%m")
            for period in internal_missing
        ),
        "nonnumeric_examples": ";".join(
            f"{code}={value}"
            for code, value in nonnumeric_observations[:5]
        )
    }

    series_inventory.append(result)

    print(
        f"\n{metadata[2]} | {metadata[4]}"
    )

    print(
        f"  {metadata[5]} | {metadata[6]} | {metadata[7]}"
    )

    print(
        f"  Numeric observations: {len(numeric_observations)}"
    )

    print(
        f"  Coverage: {first_label} to {last_label}"
    )

    print(
        f"  Internal missing months: {len(internal_missing)}"
    )

    print(
        f"  Leading/trailing blanks: "
        f"{leading_missing}/{trailing_missing}"
    )

    print(
        f"  Minimum/maximum: {minimum} / {maximum}"
    )

    print(
        f"  Negative/zero observations: "
        f"{negative_count}/{zero_count}"
    )

    if nonnumeric_observations:
        print(
            "  Non-numeric examples:",
            nonnumeric_observations[:5]
        )

    if internal_missing:
        print(
            "  Internal missing periods:",
            [
                period.strftime("%Y-%m")
                for period in internal_missing[:8]
            ]
        )

# --------------------------------------------------
# 4. LATEST SIX MONTHS
# --------------------------------------------------

print("\n" + "=" * 85)
print("[5] LATEST SIX MONTHS")
print("=" * 85)

recent_periods = period_columns[-6:]

print(
    "Periods:",
    " | ".join(
        item["period"].strftime("%Y-%m")
        for item in recent_periods
    )
)

for series in series_inventory:

    row = series["excel_row"]
    values = []

    for item in recent_periods:
        value = ws.cell(row, item["column"]).value

        if is_numeric(value):
            values.append(f"{value:,.3f}")
        elif is_blank(value):
            values.append("MISSING")
        else:
            values.append(str(value))

    print(
        f"{series['series_code']}: "
        + " | ".join(values)
    )

# --------------------------------------------------
# 5. METADATA CLASSIFICATION
# --------------------------------------------------

print("\n" + "=" * 85)
print("[6] METADATA CLASSIFICATION")
print("=" * 85)

for field in [
    "classification_type",
    "price_basis",
    "adjustment_status",
    "unit",
    "frequency"
]:
    counts = Counter(
        str(item[field])
        for item in series_inventory
    )

    print(f"\n{field.upper()}")

    for value, count in counts.items():
        print(f"  {value}: {count}")

# --------------------------------------------------
# 6. ANOMALY SUMMARY
# --------------------------------------------------

print("\n" + "=" * 85)
print("[7] POTENTIAL DATA QUALITY ISSUES")
print("=" * 85)

for item in series_inventory:

    issues = []

    if item["numeric_observations"] == 0:
        issues.append("No numeric observations")

    if item["nonnumeric_observations"] > 0:
        issues.append("Non-numeric values")

    if item["internal_missing_months"] > 0:
        issues.append("Internal missing months")

    if item["negative_observations"] > 0:
        issues.append("Negative observations")

    if issues:
        print(
            item["series_code"],
            "|",
            item["industry_category"],
            "|",
            "; ".join(issues)
        )

# --------------------------------------------------
# 7. SAVE AUDIT OUTPUTS
# --------------------------------------------------

print("\n" + "=" * 85)
print("[8] SAVING AUDIT OUTPUTS")
print("=" * 85)

write_csv(
    OUTPUT / "series_inventory.csv",
    series_inventory
)

write_csv(
    OUTPUT / "period_inventory.csv",
    period_inventory
)

summary = [
    ("source_workbook", WORKBOOK.name),
    ("source_workbook_sha256", sha256(WORKBOOK.read_bytes()).hexdigest()),
    ("worksheet", ws.title),
    ("worksheet_rows", ws.max_row),
    ("worksheet_columns", ws.max_column),
    ("monthly_columns", len(period_columns)),
    ("first_reference_period", str(min(period_dates))),
    ("last_reference_period", str(max(period_dates))),
    ("expected_months", len(expected_dates)),
    ("missing_period_headers", len(missing_headers)),
    ("duplicate_period_headers", len(duplicate_headers)),
    ("invalid_period_headers", len(invalid_headers)),
    ("series_rows_audited", len(series_inventory)),
    ("series_with_numeric_data", sum(
        item["numeric_observations"] > 0
        for item in series_inventory
    )),
    ("total_numeric_observations", sum(
        item["numeric_observations"]
        for item in series_inventory
    )),
    ("series_with_internal_gaps", sum(
        item["internal_missing_months"] > 0
        for item in series_inventory
    )),
    ("series_with_nonnumeric_values", sum(
        item["nonnumeric_observations"] > 0
        for item in series_inventory
    ))
]

with (OUTPUT / "audit_summary.txt").open(
    "w", encoding="utf-8"
) as file:
    file.write("SASTATFLOW RETAIL TRADE AUDIT SUMMARY\n")
    file.write("=" * 55 + "\n")

    for key, value in summary:
        file.write(f"{key}: {value}\n")

print("Audit directory:", OUTPUT)
print("Created: series_inventory.csv")
print("Created: period_inventory.csv")
print("Created: audit_summary.txt")

print("\nFINAL SUMMARY")

for key, value in summary:
    print(f"{key}: {value}")

print("\nDETAILED AUDIT COMPLETED SUCCESSFULLY.")

wb.close()
