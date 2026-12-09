from pathlib import Path
from hashlib import sha256
from openpyxl import load_workbook

ROOT = Path.cwd()

WORKBOOK = (
    ROOT
    / "data"
    / "raw"
    / "stats_sa"
    / "retail_trade"
    / "extracted"
    / "202609"
    / "EXCEL"
    / "Retail trade sales from 2002.xlsx"
)

def display_value(value, limit=100):
    if value is None:
        return ""
    text = str(value).replace("\n", " ")
    return text[:limit] + ("..." if len(text) > limit else "")


if not WORKBOOK.is_file():
    raise FileNotFoundError(
        f"Workbook not found: {WORKBOOK}"
    )

print("=" * 75)
print("SASTATFLOW - STATS SA WORKBOOK STRUCTURAL AUDIT")
print("=" * 75)

print(f"\nWorkbook: {WORKBOOK}")
print(f"File size: {WORKBOOK.stat().st_size:,} bytes")

digest = sha256(WORKBOOK.read_bytes()).hexdigest()
print(f"Workbook SHA-256: {digest}")

# Load formulas and cell values without changing the workbook.
workbook = load_workbook(
    WORKBOOK,
    read_only=False,
    data_only=False
)

print("\n" + "=" * 75)
print("WORKBOOK OVERVIEW")
print("=" * 75)

print(f"Number of worksheets: {len(workbook.sheetnames)}")

for index, name in enumerate(workbook.sheetnames, start=1):
    sheet = workbook[name]

    print(f"\n{index}. WORKSHEET: {name}")
    print(f"   Dimensions: {sheet.max_row} rows x {sheet.max_column} columns")
    print(f"   Excel range: {sheet.calculate_dimension()}")
    print(f"   Visibility: {sheet.sheet_state}")
    print(f"   Freeze panes: {sheet.freeze_panes}")

    merged = list(sheet.merged_cells.ranges)

    print(f"   Merged cell ranges: {len(merged)}")

    if merged:
        print("   Examples:", ", ".join(
            str(item) for item in merged[:8]
        ))

    print("\n   FIRST 35 ROWS - NON-EMPTY CELLS")

    max_rows = min(sheet.max_row, 35)
    max_columns = min(sheet.max_column, 20)

    for row in sheet.iter_rows(
        min_row=1,
        max_row=max_rows,
        min_col=1,
        max_col=max_columns
    ):
        populated = []

        for cell in row:
            if cell.value is not None:
                populated.append(
                    f"{cell.coordinate}="
                    f"{display_value(cell.value)!r}"
                )

        if populated:
            print(
                f"   Row {row[0].row}: "
                + " | ".join(populated)
            )

    print("\n   FORMULA AUDIT")

    formulas = []

    for row in sheet.iter_rows():
        for cell in row:
            if (
                isinstance(cell.value, str)
                and cell.value.startswith("=")
            ):
                formulas.append(
                    (cell.coordinate, cell.value)
                )

    print(f"   Formula count: {len(formulas)}")

    for coordinate, formula in formulas[:10]:
        print(f"   {coordinate}: {formula}")

print("\n" + "=" * 75)
print("WORKBOOK AUDIT COMPLETED")
print("=" * 75)

workbook.close()
