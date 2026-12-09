from __future__ import annotations

import csv

from collections.abc import MutableMapping
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pandas as pd


ENCODING_MAP = {
    "UTF-8": ["utf-8-sig", "utf-8"],
    "Windows-1252": ["cp1252"],
    "Latin-1": ["latin1"],
    "Auto-detect": [
        "utf-8-sig",
        "utf-8",
        "cp1252",
        "latin1",
    ],
}

DELIMITER_MAP = {
    "Comma (,)": ",",
    "Semicolon (;)": ";",
    "Tab": "\t",
    "Pipe (|)": "|",
}


def validate_header_row(header_row: int) -> int:
    """Validate and return a zero-based header-row index."""
    if isinstance(header_row, bool):
        raise ValueError("Header row must be a non-negative integer.")

    if not isinstance(header_row, int):
        raise ValueError("Header row must be a non-negative integer.")

    if header_row < 0:
        raise ValueError("Header row cannot be negative.")

    return header_row


def normalise_column_names(
    dataframe: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    """
    Produce non-empty, case-insensitively unique column headings.

    The input dataframe is not modified. Adjustments are returned
    as an audit trail.
    """
    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("Input must be a pandas DataFrame.")

    result = dataframe.copy(deep=True)
    new_columns = []
    adjustments = []
    used_names = set()

    for position, original_column in enumerate(
        result.columns,
        start=1,
    ):
        original_name = str(original_column)
        name = original_name.strip()

        if not name or name.lower().startswith("unnamed:"):
            name = f"column_{position}"

        candidate = name
        suffix = 2

        while candidate.casefold() in used_names:
            candidate = f"{name}_{suffix}"
            suffix += 1

        used_names.add(candidate.casefold())
        new_columns.append(candidate)

        if candidate != original_name:
            adjustments.append(
                f"{original_name!r} changed to {candidate!r}"
            )

    result.columns = new_columns

    return result, adjustments


def read_csv_data(
    file_bytes: bytes,
    delimiter: str,
    encoding_option: str,
    header_row: int,
) -> tuple[pd.DataFrame, str]:
    """Read CSV data using a selected or reliably detected delimiter."""
    if not isinstance(file_bytes, (bytes, bytearray)):
        raise TypeError("CSV input must be bytes.")

    file_bytes = bytes(file_bytes)

    if not file_bytes:
        raise ValueError("The selected CSV file is empty.")

    header_row = validate_header_row(header_row)

    if encoding_option not in ENCODING_MAP:
        raise ValueError(f"Unsupported CSV encoding: {encoding_option}")

    if delimiter != "Automatic detection" and delimiter not in DELIMITER_MAP:
        raise ValueError(f"Unsupported CSV delimiter: {delimiter}")

    last_error = None

    for encoding in ENCODING_MAP[encoding_option]:
        try:
            if delimiter == "Automatic detection":
                decoded = file_bytes.decode(encoding)
                sample = decoded[:65536]

                try:
                    detected_delimiter = csv.Sniffer().sniff(
                        sample,
                        delimiters=",;\\t|",
                    ).delimiter
                except csv.Error as exc:
                    raise ValueError(
                        "Could not reliably detect the CSV delimiter. "
                        "Please select the delimiter manually."
                    ) from exc

                dataframe = pd.read_csv(
                    BytesIO(file_bytes),
                    encoding=encoding,
                    sep=detected_delimiter,
                    engine="python",
                    header=header_row,
                )
            else:
                dataframe = pd.read_csv(
                    BytesIO(file_bytes),
                    encoding=encoding,
                    sep=DELIMITER_MAP[delimiter],
                    engine="python",
                    header=header_row,
                )

            if dataframe.empty or len(dataframe.columns) == 0:
                raise ValueError(
                    "The CSV file contains no usable data rows or columns."
                )

            return dataframe, encoding

        except Exception as exc:
            last_error = exc

    raise ValueError(
        f"CSV import failed. Last reported error: {last_error}"
    ) from last_error


def read_excel_data(
    file_bytes: bytes,
    sheet_name: str,
    header_row: int,
) -> pd.DataFrame:
    """Read a selected worksheet from an XLSX or XLSM workbook."""
    if not isinstance(file_bytes, (bytes, bytearray)):
        raise TypeError("Excel input must be bytes.")

    file_bytes = bytes(file_bytes)

    if not file_bytes:
        raise ValueError("The selected Excel file is empty.")

    if not isinstance(sheet_name, str) or not sheet_name.strip():
        raise ValueError("A valid Excel worksheet must be selected.")

    header_row = validate_header_row(header_row)

    try:
        workbook = pd.ExcelFile(
            BytesIO(file_bytes),
            engine="openpyxl",
        )

        try:
            if sheet_name not in workbook.sheet_names:
                raise ValueError(
                    f"Worksheet not found: {sheet_name}"
                )

            dataframe = pd.read_excel(
                workbook,
                sheet_name=sheet_name,
                header=header_row,
            )
        finally:
            workbook.close()

    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            f"Unable to read the selected Excel worksheet: {exc}"
        ) from exc

    if dataframe.empty or len(dataframe.columns) == 0:
        raise ValueError(
            "The selected worksheet contains no usable data rows or columns."
        )

    return dataframe


def inspect_import_dataframe(
    dataframe: pd.DataFrame,
) -> dict:
    """Calculate basic, non-destructive import preview diagnostics."""
    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("Import preview must be a pandas DataFrame.")

    if dataframe.empty or len(dataframe.columns) == 0:
        raise ValueError("The dataset contains no usable data.")

    empty_columns = [
        str(column)
        for column in dataframe.columns
        if dataframe[column].isna().all()
    ]

    empty_rows = int(dataframe.isna().all(axis=1).sum())

    return {
        "row_count": int(len(dataframe)),
        "column_count": int(len(dataframe.columns)),
        "missing_cells": int(dataframe.isna().to_numpy().sum()),
        "duplicate_rows": int(dataframe.duplicated().sum()),
        "empty_columns": empty_columns,
        "empty_rows": empty_rows,
        "all_values_missing": bool(dataframe.isna().to_numpy().all()),
    }


def build_dataset_metadata(
    filename: str,
    file_bytes: bytes,
    import_method: str,
    adjustments: list[str],
    additional_metadata: dict | None = None,
) -> dict:
    """Build provenance metadata before activating an imported dataset."""
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("A filename is required.")

    if not isinstance(file_bytes, (bytes, bytearray)) or not file_bytes:
        raise ValueError("Original file bytes are required.")

    if not isinstance(import_method, str) or not import_method.strip():
        raise ValueError("Import method must be recorded.")

    protected_keys = {
        "filename",
        "imported_at",
        "file_size_mb",
        "sha256",
        "import_method",
        "column_adjustments",
    }

    extra = dict(additional_metadata or {})
    conflicts = protected_keys.intersection(extra)

    if conflicts:
        raise ValueError(
            f"Additional metadata cannot overwrite protected fields: "
            f"{sorted(conflicts)}"
        )

    file_bytes = bytes(file_bytes)
    now = datetime.now().astimezone()

    metadata = {
        "filename": filename,
        "imported_at": now.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "file_size_mb": round(
            len(file_bytes) / (1024 * 1024),
            3,
        ),
        "sha256": sha256(file_bytes).hexdigest(),
        "import_method": import_method,
        "column_adjustments": list(adjustments),
    }

    metadata.update(extra)

    return metadata


def build_import_signature(
    filename: str,
    source_hash: str,
    extension: str,
    sheet_name: str | None,
    header_row: int,
    encoding_option: str | None,
    delimiter: str | None,
) -> tuple:
    """
    Identify a precise preview configuration.

    Filename is deliberately included so that an identical file
    under another name cannot silently reuse the earlier preview.
    """
    if not filename or not source_hash:
        raise ValueError("Filename and source hash are required.")

    return (
        filename,
        source_hash,
        extension.lower(),
        sheet_name,
        validate_header_row(header_row),
        encoding_option,
        delimiter,
    )


def activate_dataset(
    session_state: MutableMapping,
    dataframe: pd.DataFrame,
    metadata: dict,
) -> None:
    """
    Activate an already approved dataset.

    All new state values are prepared and validated before updating
    the active dataset state.
    """
    if not isinstance(session_state, MutableMapping):
        raise TypeError("Session state must support mapping updates.")

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("Active dataset must be a pandas DataFrame.")

    if dataframe.empty or len(dataframe.columns) == 0:
        raise ValueError("Cannot activate an empty dataset.")

    required_metadata = {
        "filename",
        "imported_at",
        "file_size_mb",
        "sha256",
        "import_method",
        "column_adjustments",
    }

    if not isinstance(metadata, dict):
        raise TypeError("Dataset metadata must be a dictionary.")

    missing_metadata = required_metadata - set(metadata)

    if missing_metadata:
        raise ValueError(
            f"Required dataset metadata is missing: "
            f"{sorted(missing_metadata)}"
        )

    # Prepare the complete state update before committing.
    update = {
        "dataset": dataframe,
        "dataset_metadata": dict(metadata),
        "quality_result": None,
        "validation_runs": 0,
    }

    session_state.update(update)
