
"""Atomic, integrity-checked filesystem storage for dataset versions."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
import json
import math
import numpy as np
import os
import re
import shutil
import tempfile
import uuid

import pandas as pd


BUNDLE_FORMAT_VERSION = 1
SUPPORTED_FORMATS = {".csv", ".xlsx", ".xlsm"}


class StorageError(RuntimeError):
    """Base exception for dataset storage failures."""


class VersionAlreadyExistsError(StorageError):
    """Raised when a dataset version already exists."""


def default_storage_root(project_root: str | Path) -> Path:
    """Return the managed dataset bundle root."""
    return Path(project_root).expanduser().resolve() / "data" / "catalogued"


def _validate_identifier(value: str, label: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{label} must be a string.")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise ValueError(f"{label} contains invalid characters.")

    return value


def _validate_filename(filename: str) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("A source filename is required.")

    if len(filename) > 255:
        raise ValueError("Source filename is too long.")

    if filename in {".", ".."}:
        raise ValueError("Source filename is invalid.")

    if "/" in filename or "\\" in filename:
        raise ValueError("Source filename must not contain a path.")

    if any(ord(char) < 32 for char in filename):
        raise ValueError("Source filename contains control characters.")

    if any(char in '<>:"|?*' for char in filename):
        raise ValueError("Source filename contains invalid characters.")

    if filename.endswith((" ", ".")):
        raise ValueError("Source filename cannot end in a space or period.")

    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_FORMATS:
        raise ValueError("Unsupported source file format.")

    return filename


def _json_bytes(value: Any, label: str) -> bytes:
    try:
        text = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            indent=2,
        )
    except (TypeError, ValueError) as exc:
        raise StorageError(
            f"{label} must contain valid JSON-compatible values."
        ) from exc

    return (text + "\n").encode("utf-8")


def _validate_metadata(
    metadata: Mapping[str, Any],
    filename: str,
    source_hash: str,
) -> dict:
    if not isinstance(metadata, Mapping):
        raise TypeError("Import metadata must be a mapping.")

    result = dict(metadata)

    required = {
        "filename",
        "imported_at",
        "file_size_mb",
        "sha256",
        "import_method",
        "column_adjustments",
    }

    missing = required - set(result)

    if missing:
        raise StorageError(
            f"Required import metadata is missing: {sorted(missing)}"
        )

    if result["filename"] != filename:
        raise StorageError(
            "Metadata filename does not match the source filename."
        )

    if result["sha256"] != source_hash:
        raise StorageError(
            "Metadata source fingerprint does not match the source bytes."
        )

    if not isinstance(result["imported_at"], str) or not result["imported_at"].strip():
        raise StorageError("Import timestamp is invalid.")

    if not isinstance(result["import_method"], str) or not result["import_method"].strip():
        raise StorageError("Import method is invalid.")

    if not isinstance(result["column_adjustments"], list):
        raise StorageError("Column adjustments must be a list.")

    _json_bytes(result, "Import metadata")
    return result



def _encode_schema_scalar(value: Any) -> dict:
    """Encode a supported categorical value as JSON-compatible metadata."""

    if isinstance(value, pd.Timestamp):
        return {
            "type": "timestamp",
            "value": value.isoformat(),
        }

    if isinstance(value, np.generic):
        value = value.item()

    if isinstance(value, bool):
        return {"type": "boolean", "value": value}

    if isinstance(value, str):
        return {"type": "string", "value": value}

    if isinstance(value, int):
        return {"type": "integer", "value": value}

    if isinstance(value, float):
        if not math.isfinite(value):
            raise StorageError(
                "Non-finite categorical values are not supported."
            )
        return {"type": "float", "value": value}

    raise StorageError(
        "Categorical values must be strings, booleans, integers, "
        "finite floats or timestamps."
    )


def _decode_schema_scalar(record: dict) -> Any:
    """Restore a scalar saved in categorical schema metadata."""

    if not isinstance(record, dict):
        raise StorageError("Categorical schema value is invalid.")

    kind = record.get("type")
    value = record.get("value")

    if kind == "string" and isinstance(value, str):
        return value

    if kind == "boolean" and isinstance(value, bool):
        return value

    if kind == "integer" and isinstance(value, int) and not isinstance(value, bool):
        return value

    if kind == "float" and isinstance(value, (int, float)):
        return float(value)

    if kind == "timestamp" and isinstance(value, str):
        return pd.Timestamp(value)

    raise StorageError("Categorical schema value has an invalid type.")


def _new_missing_value_marker(dataframe: pd.DataFrame) -> str:
    """Choose a marker that cannot collide with any non-missing cell."""

    for _ in range(20):
        marker = "__SASTATFLOW_MISSING_" + uuid.uuid4().hex + "__"
        collision = False

        for position in range(len(dataframe.columns)):
            series = dataframe.iloc[:, position]

            for value in series[series.notna()].tolist():
                if marker in str(value):
                    collision = True
                    break

            if collision:
                break

            if isinstance(series.dtype, pd.CategoricalDtype):
                for value in series.cat.categories.tolist():
                    if marker in str(value):
                        collision = True
                        break

            if collision:
                break

        if not collision:
            return marker

    raise StorageError("Could not generate a safe missing-value marker.")


def _object_value_kind(series: pd.Series) -> str:
    """Identify homogeneous scalar values in an object column."""

    kinds = set()

    for value in series[series.notna()].tolist():
        if isinstance(value, np.generic):
            value = value.item()

        if isinstance(value, str):
            kinds.add("string")
        elif isinstance(value, bool):
            kinds.add("boolean")
        elif isinstance(value, int):
            kinds.add("integer")
        elif isinstance(value, float):
            kinds.add("float")
        else:
            raise StorageError(
                "Unsupported Python object in column "
                f"{series.name!r}: {type(value).__name__}."
            )

    if len(kinds) > 1:
        raise StorageError(
            "Mixed scalar types in object column "
            f"{series.name!r} cannot be safely reconstructed."
        )

    return next(iter(kinds), "string")


def build_schema_document(dataframe: pd.DataFrame) -> dict:
    """Describe a DataFrame and record sufficient dtype restoration metadata."""

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("A pandas DataFrame is required.")

    if dataframe.empty or len(dataframe.columns) == 0:
        raise StorageError("Cannot create a schema for an empty dataset.")

    names = [str(column) for column in dataframe.columns]

    if any(not name.strip() for name in names):
        raise StorageError("Column names must not be empty.")

    if len(names) != len(set(names)):
        raise StorageError(
            "Column names must be unique after string normalisation."
        )

    marker = _new_missing_value_marker(dataframe)
    columns = []

    for position, name in enumerate(names):
        series = dataframe.iloc[:, position]
        dtype = series.dtype
        pandas_dtype = str(dtype)

        restoration = {}

        if isinstance(dtype, pd.CategoricalDtype):
            categories = series.cat.categories.tolist()
            category_keys = [str(value) for value in categories]

            if len(category_keys) != len(set(category_keys)):
                raise StorageError(
                    f"Categorical column {name!r} contains ambiguous "
                    "values with identical CSV representations."
                )

            restoration = {
                "kind": "category",
                "categories": [
                    _encode_schema_scalar(value)
                    for value in categories
                ],
                "ordered": bool(series.cat.ordered),
            }

        elif pd.api.types.is_object_dtype(dtype):
            restoration = {
                "kind": "object",
                "value_type": _object_value_kind(series),
            }

        elif isinstance(dtype, pd.StringDtype) or pandas_dtype in {"string", "str"}:
            restoration = {"kind": "string"}

        elif pd.api.types.is_bool_dtype(dtype):
            restoration = {"kind": "boolean"}

        elif pd.api.types.is_datetime64_any_dtype(dtype):
            restoration = {"kind": "datetime"}

        elif pd.api.types.is_integer_dtype(dtype):
            restoration = {"kind": "integer"}

        elif pd.api.types.is_float_dtype(dtype):
            restoration = {"kind": "float"}

        else:
            raise StorageError(
                f"Unsupported pandas dtype in column {name!r}: "
                f"{pandas_dtype}. Convert it to a supported statistical "
                "data type before registration."
            )

        columns.append(
            {
                "position": position,
                "name": name,
                "pandas_dtype": pandas_dtype,
                "nullable": bool(series.isna().any()),
                "null_count": int(series.isna().sum()),
                "restoration": restoration,
            }
        )

    return {
        "schema_version": BUNDLE_FORMAT_VERSION,
        "dtype_restoration_version": 1,
        "missing_value_marker": marker,
        "data_format": "csv",
        "encoding": "utf-8",
        "delimiter": ",",
        "index_included": False,
        "row_count": int(len(dataframe)),
        "column_count": int(len(dataframe.columns)),
        "columns": columns,
    }


def _restore_boolean_values(values: pd.Series) -> list:
    """Parse explicitly serialised boolean values without truthiness coercion."""

    result = []

    for value in values.tolist():
        if pd.isna(value):
            result.append(pd.NA)
        elif str(value).casefold() == "true":
            result.append(True)
        elif str(value).casefold() == "false":
            result.append(False)
        else:
            raise StorageError(
                f"Invalid boolean value in standardised data: {value!r}"
            )

    return result


def _restore_object_values(values: pd.Series, value_type: str) -> pd.Series:
    """Reconstruct supported homogeneous Python object columns."""

    result = []

    for value in values.tolist():
        if pd.isna(value):
            result.append(float("nan"))
            continue

        if value_type == "string":
            result.append(str(value))
        elif value_type == "integer":
            result.append(int(value))
        elif value_type == "float":
            result.append(float(value))
        elif value_type == "boolean":
            token = str(value).casefold()

            if token == "true":
                result.append(True)
            elif token == "false":
                result.append(False)
            else:
                raise StorageError(
                    f"Invalid object boolean value: {value!r}"
                )
        else:
            raise StorageError(
                f"Unsupported object restoration type: {value_type!r}"
            )

    return pd.Series(result, dtype=object)


def restore_dataframe_from_csv(
    csv_path: str | Path,
    schema_document: dict,
) -> pd.DataFrame:
    """Restore a standardised CSV using its verified dtype schema."""

    if not isinstance(schema_document, dict):
        raise StorageError("Dataset schema is invalid.")

    if schema_document.get("dtype_restoration_version") != 1:
        raise StorageError("Unsupported dtype restoration schema version.")

    marker = schema_document.get("missing_value_marker")

    if not isinstance(marker, str) or not marker:
        raise StorageError("Dataset missing-value marker is invalid.")

    try:
        raw = pd.read_csv(
            csv_path,
            encoding="utf-8",
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            skip_blank_lines=False,
        )
    except Exception as exc:
        raise StorageError(
            "The standardised dataset could not be read."
        ) from exc

    records = schema_document.get("columns")

    if not isinstance(records, list):
        raise StorageError("Dataset schema columns are invalid.")

    expected_names = [
        record.get("name") if isinstance(record, dict) else None
        for record in records
    ]

    if list(raw.columns) != expected_names:
        raise StorageError(
            "Loaded dataset columns do not match the stored schema."
        )

    if len(raw) != schema_document.get("row_count"):
        raise StorageError(
            "Loaded dataset row count does not match the stored schema."
        )

    if len(records) != schema_document.get("column_count"):
        raise StorageError(
            "Loaded dataset column count does not match the stored schema."
        )

    restored_columns = []

    for position, record in enumerate(records):
        if not isinstance(record, dict):
            raise StorageError("Dataset schema contains an invalid column record.")

        name = record["name"]
        pandas_dtype = record.get("pandas_dtype")
        restoration = record.get("restoration")

        if not isinstance(pandas_dtype, str) or not isinstance(restoration, dict):
            raise StorageError(
                f"Restoration metadata is invalid for column {name!r}."
            )

        if record.get("position") != position:
            raise StorageError(
                f"Column position is invalid for {name!r}."
            )

        values = raw.iloc[:, position].copy()
        values = values.mask(values.eq(marker), pd.NA)

        kind = restoration.get("kind")

        try:
            if kind == "string":
                restored = values.astype(pandas_dtype)

            elif kind in {"integer", "float"}:
                numeric = pd.to_numeric(values, errors="raise")
                restored = numeric.astype(pandas_dtype)

            elif kind == "boolean":
                parsed = _restore_boolean_values(values)
                restored = pd.Series(
                    pd.array(parsed, dtype=pandas_dtype),
                    name=name,
                )

            elif kind == "datetime":
                timezone_aware = "," in pandas_dtype

                parsed = pd.to_datetime(
                    values,
                    errors="raise",
                    utc=timezone_aware,
                )

                restored = pd.Series(parsed).astype(pandas_dtype)

            elif kind == "object":
                restored = _restore_object_values(
                    values,
                    restoration.get("value_type"),
                )

            elif kind == "category":
                encoded_categories = restoration.get("categories")

                if not isinstance(encoded_categories, list):
                    raise StorageError(
                        f"Categorical levels are invalid for {name!r}."
                    )

                categories = [
                    _decode_schema_scalar(item)
                    for item in encoded_categories
                ]

                lookup = {str(value): value for value in categories}

                if len(lookup) != len(categories):
                    raise StorageError(
                        f"Categorical levels are ambiguous for {name!r}."
                    )

                parsed = []

                for value in values.tolist():
                    if pd.isna(value):
                        parsed.append(pd.NA)
                    elif str(value) in lookup:
                        parsed.append(lookup[str(value)])
                    else:
                        raise StorageError(
                            f"Unrecognised categorical value in {name!r}: "
                            f"{value!r}"
                        )

                ordered = restoration.get("ordered")

                if not isinstance(ordered, bool):
                    raise StorageError(
                        f"Categorical ordering metadata is invalid for {name!r}."
                    )

                restored = pd.Series(
                    pd.Categorical(
                        parsed,
                        categories=categories,
                        ordered=ordered,
                    ),
                    name=name,
                )

            else:
                raise StorageError(
                    f"Unsupported restoration type for {name!r}: {kind!r}"
                )

        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(
                f"Could not restore column {name!r} as {pandas_dtype}."
            ) from exc

        if str(restored.dtype) != pandas_dtype:
            raise StorageError(
                f"Recovered dtype mismatch for {name!r}: expected "
                f"{pandas_dtype}, received {restored.dtype}."
            )

        actual_null_count = int(restored.isna().sum())
        expected_null_count = record.get("null_count")

        if actual_null_count != expected_null_count:
            raise StorageError(
                f"Recovered missing-value count does not match the schema "
                f"for column {name!r}."
            )

        restored.name = name
        restored_columns.append(restored.reset_index(drop=True))

    result = pd.concat(restored_columns, axis=1)
    result.columns = expected_names

    if len(result) != schema_document["row_count"]:
        raise StorageError("Recovered dataset row count is invalid.")

    return result


def _write_new_file(path: Path, content: bytes) -> None:
    """Write a new file and flush it before bundle publication."""

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _safe_artifact_path(bundle_root: Path, relative_path: str) -> Path:
    """Resolve an artifact path while preventing path traversal."""

    if not isinstance(relative_path, str) or not relative_path:
        raise StorageError("Artifact path is invalid.")

    if "\\" in relative_path or ":" in relative_path:
        raise StorageError("Artifact path contains invalid separators.")

    relative = PurePosixPath(relative_path)

    if relative.is_absolute() or any(
        part in {"", ".", ".."} for part in relative.parts
    ):
        raise StorageError("Artifact path must be bundle-relative.")

    resolved_root = bundle_root.resolve(strict=True)
    resolved_file = resolved_root.joinpath(*relative.parts).resolve(strict=True)

    if not resolved_file.is_relative_to(resolved_root):
        raise StorageError("Artifact path escapes the dataset bundle.")

    if not resolved_file.is_file():
        raise StorageError("Artifact is not a regular file.")

    return resolved_file


def verify_dataset_bundle(bundle_path: str | Path) -> dict:
    """Verify required bundle artifacts against the stored manifest."""

    bundle_root = Path(bundle_path).resolve(strict=True)

    if not bundle_root.is_dir():
        raise StorageError("Dataset bundle path is not a directory.")

    manifest_path = bundle_root / "manifest.json"

    try:
        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError("Dataset manifest could not be read.") from exc

    if manifest.get("bundle_format_version") != BUNDLE_FORMAT_VERSION:
        raise StorageError("Unsupported dataset bundle format.")

    artifacts = manifest.get("artifacts")

    if not isinstance(artifacts, dict):
        raise StorageError("Manifest artifact registry is invalid.")

    required_artifacts = {"source", "standardised", "schema"}

    if not required_artifacts.issubset(artifacts):
        raise StorageError("Manifest is missing required artifacts.")

    verified = {}

    for name in sorted(required_artifacts):
        record = artifacts[name]

        if not isinstance(record, dict):
            raise StorageError(f"Artifact record is invalid: {name}")

        artifact_path = _safe_artifact_path(
            bundle_root,
            record.get("path"),
        )

        content = artifact_path.read_bytes()
        actual_hash = sha256(content).hexdigest()

        if actual_hash != record.get("sha256"):
            raise StorageError(
                f"Artifact fingerprint mismatch: {name}"
            )

        if len(content) != record.get("size_bytes"):
            raise StorageError(
                f"Artifact size mismatch: {name}"
            )

        verified[name] = {
            "path": str(record["path"]),
            "sha256": actual_hash,
            "size_bytes": len(content),
        }

    if (
        manifest.get("source", {}).get("sha256")
        != verified["source"]["sha256"]
    ):
        raise StorageError("Source fingerprint does not match the manifest.")

    return {
        "verified": True,
        "dataset_id": manifest["dataset_id"],
        "version_id": manifest["version_id"],
        "version_number": manifest["version_number"],
        "artifacts": verified,
    }


def persist_dataset_version(
    storage_root: str | Path,
    dataset_id: str,
    version_number: int,
    dataframe: pd.DataFrame,
    source_bytes: bytes,
    metadata: Mapping[str, Any],
    application_version: str = "0.2.0",
) -> dict:
    """
    Persist an immutable dataset-version bundle.

    Files are prepared in a staging directory. The directory is
    atomically renamed into its final version location only after
    the manifest and all artifact fingerprints have been verified.
    """

    dataset_id = _validate_identifier(dataset_id, "Dataset identifier")

    if (
        isinstance(version_number, bool)
        or not isinstance(version_number, int)
        or version_number < 1
    ):
        raise ValueError("Version number must be a positive integer.")

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("A pandas DataFrame is required.")

    if dataframe.empty or len(dataframe.columns) == 0:
        raise StorageError("Cannot persist an empty dataset.")

    if not isinstance(source_bytes, (bytes, bytearray)) or not source_bytes:
        raise StorageError("Original source file bytes are required.")

    source_bytes = bytes(source_bytes)

    if not isinstance(application_version, str) or not application_version.strip():
        raise ValueError("Application version is required.")

    if dataframe.columns.duplicated().any():
        raise StorageError("Duplicate DataFrame column labels are not supported.")

    filename = _validate_filename(
        metadata.get("filename") if isinstance(metadata, Mapping) else None
    )

    source_format = Path(filename).suffix.lower().lstrip(".")
    source_hash = sha256(source_bytes).hexdigest()

    safe_metadata = _validate_metadata(
        metadata,
        filename,
        source_hash,
    )

    schema = build_schema_document(dataframe)

    try:
        csv_content = dataframe.to_csv(
            index=False,
            lineterminator="\n",
            na_rep=schema["missing_value_marker"],
        ).encode("utf-8")
    except Exception as exc:
        raise StorageError(
            "Standardised CSV serialisation failed."
        ) from exc

    schema_content = _json_bytes(schema, "Dataset schema")
    metadata_content = _json_bytes(safe_metadata, "Import metadata")

    version_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()

    artifacts_content = {
        "source": source_bytes,
        "standardised": csv_content,
        "schema": schema_content,
    }

    artifact_paths = {
        "source": f"source/{filename}",
        "standardised": "standardised/data.csv",
        "schema": "standardised/schema.json",
    }

    artifacts = {
        name: {
            "path": artifact_paths[name],
            "sha256": sha256(content).hexdigest(),
            "size_bytes": len(content),
        }
        for name, content in artifacts_content.items()
    }

    manifest = {
        "bundle_format_version": BUNDLE_FORMAT_VERSION,
        "dataset_id": dataset_id,
        "version_id": version_id,
        "version_number": version_number,
        "created_at_utc": created_at,
        "application_version": application_version,
        "schema_version": BUNDLE_FORMAT_VERSION,
        "row_count": int(len(dataframe)),
        "column_count": int(len(dataframe.columns)),
        "source": {
            "filename": filename,
            "format": source_format,
            "sha256": source_hash,
            "size_bytes": len(source_bytes),
        },
        "artifacts": artifacts,
        "import_metadata": safe_metadata,
    }

    manifest_content = _json_bytes(manifest, "Dataset manifest")

    root = Path(storage_root).expanduser().resolve()
    dataset_root = root / dataset_id
    target = dataset_root / f"v{version_number:04d}"

    if target.exists():
        raise VersionAlreadyExistsError(
            f"Dataset version already exists: {dataset_id}/v{version_number:04d}"
        )

    dataset_root.mkdir(parents=True, exist_ok=True)

    staging = dataset_root / f".staging-{uuid.uuid4().hex}"
    staging.mkdir(exist_ok=False)

    published = False

    try:
        for name, content in artifacts_content.items():
            relative = PurePosixPath(artifact_paths[name])
            destination = staging.joinpath(*relative.parts)
            _write_new_file(destination, content)

        _write_new_file(
            staging / "manifest.json",
            manifest_content,
        )

        verify_dataset_bundle(staging)

        # The staging and final folders share the same parent and volume.
        # The target must not exist; publication is a directory rename.
        os.replace(staging, target)
        published = True

        verification = verify_dataset_bundle(target)

        return {
            "bundle_path": target,
            "manifest": manifest,
            "verification": verification,
        }

    except Exception as exc:
        if published and target.exists():
            shutil.rmtree(target, ignore_errors=True)

        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)

        if isinstance(exc, StorageError):
            raise

        raise StorageError(
            "Dataset version could not be safely published."
        ) from exc
