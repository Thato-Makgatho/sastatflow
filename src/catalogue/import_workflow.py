
"""Persistent statistical dataset import workflow."""

from __future__ import annotations

from pathlib import Path
from pathlib import PurePosixPath
from collections.abc import Mapping
from typing import Any
import hashlib
import json
import re

import pandas as pd

from .database import (
    SCHEMA_VERSION,
    CatalogueError,
    CatalogueSchemaError,
    connect_catalogue,
    default_catalogue_path,
    initialize_catalogue,
)
from .service import (
    get_dataset,
    register_dataset_version,
)
from ..storage.filesystem import (
    StorageError,
    default_storage_root,
    restore_dataframe_from_csv,
    verify_dataset_bundle,
)


STATISTICAL_DOMAINS = (
    "Unclassified",
    "Economic statistics",
    "Demographic statistics",
    "Labour statistics",
    "Price statistics",
    "Agricultural statistics",
    "Social statistics",
    "Business statistics",
    "Other",
)


def normalise_dataset_name(value: str) -> str:
    """Validate and standardise a user-facing statistical dataset name."""

    if not isinstance(value, str):
        raise TypeError("Dataset name must be a string.")

    result = " ".join(value.split())

    if not result:
        raise ValueError("A dataset name is required.")

    if len(result) > 200:
        raise ValueError("Dataset name must not exceed 200 characters.")

    return result


def build_dataset_id(dataset_name: str) -> str:
    """
    Generate a deterministic catalogue ID from a dataset name.

    Case and repeated whitespace do not create a different identity.
    A short SHA256 suffix protects against collisions between names
    that produce the same readable slug.
    """

    name = normalise_dataset_name(dataset_name)
    canonical = name.casefold()

    slug = re.sub(r"[^a-z0-9]+", "-", canonical).strip("-")
    slug = slug[:52].rstrip("-") or "dataset"

    fingerprint = hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()[:10]

    return f"{slug}-{fingerprint}"


def find_dataset_record(
    project_root: str | Path,
    dataset_name: str,
) -> dict | None:
    """
    Find an existing dataset without creating a database.

    This function is safe to call while rendering an import form.
    """

    root = Path(project_root).expanduser().resolve()
    database_path = default_catalogue_path(root)

    if not database_path.is_file():
        return None

    dataset_id = build_dataset_id(dataset_name)
    connection = connect_catalogue(database_path)

    try:
        return get_dataset(connection, dataset_id)
    finally:
        connection.close()


def register_imported_dataset(
    project_root: str | Path,
    dataset_name: str,
    statistical_domain: str,
    dataframe: pd.DataFrame,
    source_bytes: bytes,
    metadata: Mapping[str, Any],
    application_version: str = "0.2.0",
) -> dict:
    """
    Register an approved import as the next immutable dataset version.

    The database is initialised only when an approved import is
    actually registered. Version allocation occurs inside the
    SQLite write transaction.
    """

    root = Path(project_root).expanduser().resolve()
    name = normalise_dataset_name(dataset_name)

    if not isinstance(statistical_domain, str):
        raise TypeError("Statistical domain must be a string.")

    domain = " ".join(statistical_domain.split())

    if not domain:
        raise ValueError("A statistical domain is required.")

    if len(domain) > 120:
        raise ValueError("Statistical domain must not exceed 120 characters.")

    if not isinstance(metadata, Mapping):
        raise TypeError("Import metadata must be a mapping.")

    database_path = default_catalogue_path(root)
    storage_root = default_storage_root(root)
    dataset_id = build_dataset_id(name)

    connection = connect_catalogue(database_path)

    try:
        initialize_catalogue(connection)

        result = register_dataset_version(
            connection=connection,
            storage_root=storage_root,
            dataset_id=dataset_id,
            dataset_name=name,
            version_number=None,
            dataframe=dataframe,
            source_bytes=source_bytes,
            metadata=metadata,
            statistical_domain=domain,
            description=None,
            application_version=application_version,
        )

    finally:
        connection.close()

    result["dataset_name"] = name
    result["statistical_domain"] = domain

    return result


def _check_catalogue_schema(connection) -> None:
    """Verify the existing catalogue schema without modifying it."""

    row = connection.execute(
        """
        SELECT meta_value
        FROM catalogue_meta
        WHERE meta_key = 'schema_version'
        """
    ).fetchone()

    if row is None:
        raise CatalogueSchemaError(
            "The catalogue schema version is missing."
        )

    try:
        current_version = int(row["meta_value"])
    except (TypeError, ValueError) as exc:
        raise CatalogueSchemaError(
            "The catalogue schema version is invalid."
        ) from exc

    if current_version != SCHEMA_VERSION:
        raise CatalogueSchemaError(
            f"Catalogue schema version {current_version} is unsupported."
        )


def list_catalogued_datasets(
    project_root: str | Path,
) -> list[dict]:
    """
    List registered active datasets without initialising or modifying
    the catalogue database.
    """

    root = Path(project_root).expanduser().resolve()
    database_path = default_catalogue_path(root)

    if not database_path.is_file():
        return []

    connection = connect_catalogue(database_path)

    try:
        _check_catalogue_schema(connection)

        rows = connection.execute(
            """
            SELECT
                d.dataset_id,
                d.dataset_name,
                d.statistical_domain,
                d.description,
                d.created_at_utc,
                d.current_version_id,
                d.status,
                v.version_number,
                v.original_filename,
                v.imported_at_utc,
                v.row_count,
                v.column_count,
                v.source_sha256
            FROM datasets AS d
            LEFT JOIN dataset_versions AS v
                ON d.current_version_id = v.version_id
            WHERE d.status = 'active'
            ORDER BY d.dataset_name COLLATE NOCASE
            """
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def load_catalogued_dataset(
    project_root: str | Path,
    dataset_id: str,
    version_id: str | None = None,
) -> dict:
    """
    Load a registered dataset version after verifying its complete bundle.

    The catalogue is opened read-only at the application level:
    this function does not initialise, update or create a database.
    """

    root = Path(project_root).expanduser().resolve()
    database_path = default_catalogue_path(root)

    if not database_path.is_file():
        raise CatalogueError(
            "No statistical dataset catalogue has been created yet."
        )

    if not isinstance(dataset_id, str) or not dataset_id.strip():
        raise ValueError("Dataset identifier must be a non-empty string.")

    dataset_id = dataset_id.strip()

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", dataset_id):
        raise ValueError("Dataset identifier contains invalid characters.")

    connection = connect_catalogue(database_path)

    try:
        _check_catalogue_schema(connection)

        dataset = get_dataset(connection, dataset_id)

        if dataset is None:
            raise CatalogueError(
                "The requested dataset does not exist in the catalogue."
            )

        selected_version_id = (
            version_id
            if version_id is not None
            else dataset["current_version_id"]
        )

        if not isinstance(selected_version_id, str) or not selected_version_id.strip():
            raise CatalogueError(
                "The dataset has no registered version to load."
            )

        row = connection.execute(
            """
            SELECT *
            FROM dataset_versions
            WHERE dataset_id = ?
              AND version_id = ?
            """,
            (dataset_id, selected_version_id),
        ).fetchone()

        if row is None:
            raise CatalogueError(
                "The requested version does not belong to this dataset."
            )

        version = dict(row)

    finally:
        connection.close()

    if version["status"] != "ready":
        raise CatalogueError(
            "Only fully registered dataset versions can be loaded."
        )

    version_number = int(version["version_number"])
    bundle_relative = PurePosixPath(
        dataset_id,
        f"v{version_number:04d}",
    )

    storage_root = default_storage_root(root)

    try:
        resolved_storage_root = storage_root.resolve(strict=True)
        bundle_path = storage_root.joinpath(
            *bundle_relative.parts
        ).resolve(strict=True)
    except OSError as exc:
        raise StorageError(
            "The stored dataset bundle is missing or inaccessible."
        ) from exc

    if not bundle_path.is_dir():
        raise StorageError(
            "The stored dataset version is not a directory."
        )

    if not bundle_path.is_relative_to(resolved_storage_root):
        raise StorageError(
            "Dataset bundle path escapes the managed storage directory."
        )

    verification = verify_dataset_bundle(bundle_path)

    if verification.get("verified") is not True:
        raise StorageError(
            "The stored dataset bundle failed integrity verification."
        )

    if verification.get("dataset_id") != dataset_id:
        raise StorageError(
            "Stored bundle dataset ID does not match the catalogue."
        )

    if verification.get("version_number") != version_number:
        raise StorageError(
            "Stored bundle version number does not match the catalogue."
        )

    if verification.get("version_id") != selected_version_id:
        raise StorageError(
            "Stored bundle version ID does not match the catalogue."
        )

    manifest_path = bundle_path / "manifest.json"

    try:
        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(
            "The stored dataset manifest could not be read."
        ) from exc

    artifacts = manifest.get("artifacts", {})

    expected_raw_path = (
        bundle_relative / artifacts["source"]["path"]
    ).as_posix()

    expected_standardised_path = (
        bundle_relative / artifacts["standardised"]["path"]
    ).as_posix()

    if version["raw_artifact_path"] != expected_raw_path:
        raise StorageError(
            "Catalogue source artifact path does not match the manifest."
        )

    if version["standardised_artifact_path"] != expected_standardised_path:
        raise StorageError(
            "Catalogue standardised artifact path does not match the manifest."
        )

    source_verification = verification["artifacts"]["source"]
    standardised_verification = verification["artifacts"]["standardised"]

    if source_verification["sha256"] != version["source_sha256"]:
        raise StorageError(
            "Catalogue source fingerprint does not match the stored source."
        )

    if source_verification["size_bytes"] != version["source_size_bytes"]:
        raise StorageError(
            "Catalogue source size does not match the stored source."
        )

    try:
        schema_document = json.loads(
            (
                bundle_path
                / "standardised"
                / "schema.json"
            ).read_text(encoding="utf-8")
        )

        import_options = json.loads(
            version["import_options_json"]
        )

        column_adjustments = json.loads(
            version["column_adjustments_json"]
        )

    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(
            "Dataset schema or import metadata could not be read."
        ) from exc

    if not isinstance(schema_document, dict):
        raise StorageError("Dataset schema is invalid.")

    if not isinstance(import_options, dict):
        raise StorageError("Import options are invalid.")

    if not isinstance(column_adjustments, list):
        raise StorageError("Column adjustment metadata is invalid.")

    if (
        schema_document.get("row_count") != version["row_count"]
        or schema_document.get("column_count") != version["column_count"]
    ):
        raise StorageError(
            "Stored dataset schema dimensions do not match the catalogue."
        )

    schema_columns = schema_document.get("columns")

    if not isinstance(schema_columns, list):
        raise StorageError("Dataset schema columns are invalid.")

    expected_columns = [
        item.get("name")
        for item in schema_columns
        if isinstance(item, dict)
    ]

    if len(expected_columns) != len(schema_columns):
        raise StorageError("Dataset schema contains an invalid column record.")

    date_columns = [
        item["name"]
        for item in schema_columns
        if "datetime64" in str(item.get("pandas_dtype", ""))
    ]

    standardised_path = (
        bundle_path / "standardised" / "data.csv"
    )

    try:
        if "dtype_restoration_version" in schema_document:
            dataframe = restore_dataframe_from_csv(
                standardised_path,
                schema_document,
            )
        else:
            # Backward compatibility for existing version-1 bundles.
            dataframe = pd.read_csv(
                standardised_path,
                encoding="utf-8",
                parse_dates=date_columns if date_columns else None,
            )
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(
            "The standardised dataset could not be read."
        ) from exc

    if list(dataframe.columns) != expected_columns:
        raise StorageError(
            "Loaded dataset columns do not match the stored schema."
        )

    if len(dataframe) != version["row_count"]:
        raise StorageError(
            "Loaded dataset row count does not match the catalogue."
        )

    if len(dataframe.columns) != version["column_count"]:
        raise StorageError(
            "Loaded dataset column count does not match the catalogue."
        )

    metadata = {
        "filename": version["original_filename"],
        "imported_at": version["imported_at_utc"],
        "file_size_mb": round(
            version["source_size_bytes"] / (1024 * 1024),
            3,
        ),
        "sha256": version["source_sha256"],
        "import_method": version["import_method"],
        "column_adjustments": column_adjustments,
    }

    metadata.update(import_options)

    metadata.update(
        {
            "dataset_name": dataset["dataset_name"],
            "statistical_domain": dataset["statistical_domain"],
            "dataset_id": dataset_id,
            "version_id": selected_version_id,
            "version_number": version_number,
            "storage_bundle_path": str(bundle_path),
            "catalogue_status": "ready",
            "storage_verified": True,
            "loaded_from_catalogue": True,
            "standardised_sha256": standardised_verification["sha256"],
        }
    )

    return {
        "dataset": dataset,
        "version": version,
        "dataframe": dataframe,
        "metadata": metadata,
        "bundle_path": bundle_path,
        "verification": verification,
    }
