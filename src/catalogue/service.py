
"""Transactional coordination of the SAStatFlow catalogue and storage."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
import json
import shutil
import sqlite3
import uuid

from .database import CatalogueError
from ..storage.filesystem import persist_dataset_version


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string.")
    return value.strip()


def _row_dict(cursor: sqlite3.Cursor, row: tuple | None) -> dict | None:
    if row is None:
        return None
    return dict(zip((item[0] for item in cursor.description), row))


def _json(value: Any, label: str) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
        )
    except (TypeError, ValueError) as exc:
        raise CatalogueError(
            f"{label} must contain JSON-compatible values."
        ) from exc


def register_dataset_version(
    connection: sqlite3.Connection,
    storage_root: str | Path,
    dataset_id: str,
    dataset_name: str,
    version_number: int | None,
    dataframe,
    source_bytes: bytes,
    metadata: Mapping[str, Any],
    statistical_domain: str = "unspecified",
    description: str | None = None,
    application_version: str = "0.2.0",
) -> dict:
    """
    Persist a dataset bundle and register its version transactionally.

    The SQLite transaction remains open while the filesystem bundle is
    created and verified. On an ordinary exception, catalogue changes
    are rolled back and the bundle created by this operation is removed.

    A process or machine crash between filesystem publication and the
    SQLite commit can still leave an orphan bundle; reconciliation is
    a separate recovery operation.
    """

    if not isinstance(connection, sqlite3.Connection):
        raise TypeError("A SQLite connection is required.")

    if connection.in_transaction:
        raise CatalogueError(
            "Dataset registration requires a connection outside a transaction."
        )

    if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise CatalogueError(
            "SQLite foreign-key enforcement must be enabled."
        )

    dataset_id = _text(dataset_id, "Dataset identifier")
    dataset_name = _text(dataset_name, "Dataset name")
    statistical_domain = _text(statistical_domain, "Statistical domain")

    if description is not None and not isinstance(description, str):
        raise TypeError("Dataset description must be a string or None.")

    if version_number is not None and (
        isinstance(version_number, bool)
        or not isinstance(version_number, int)
        or version_number < 1
    ):
        raise ValueError(
            "Version number must be a positive integer or None."
        )

    if not isinstance(metadata, Mapping):
        raise TypeError("Import metadata must be a mapping.")

    root = Path(storage_root).expanduser().resolve()
    bundle_path = None
    transaction_started = False

    try:
        connection.execute("BEGIN IMMEDIATE")
        transaction_started = True

        dataset_cursor = connection.execute(
            """
            SELECT dataset_name, statistical_domain, status
            FROM datasets
            WHERE dataset_id = ?
            """,
            (dataset_id,),
        )
        existing_dataset = dataset_cursor.fetchone()

        if existing_dataset is None:
            if version_number not in (None, 1):
                raise CatalogueError(
                    "The first version of a dataset must be version 1."
                )

            connection.execute(
                """
                INSERT INTO datasets(
                    dataset_id,
                    dataset_name,
                    statistical_domain,
                    description,
                    created_at_utc,
                    current_version_id,
                    status
                )
                VALUES (?, ?, ?, ?, ?, NULL, 'active')
                """,
                (
                    dataset_id,
                    dataset_name,
                    statistical_domain,
                    description,
                    _utc_now(),
                ),
            )

        else:
            existing_name = existing_dataset[0]
            existing_domain = existing_dataset[1]
            existing_status = existing_dataset[2]

            if existing_status != "active":
                raise CatalogueError(
                    "An archived dataset cannot receive a new version."
                )

            if existing_name != dataset_name:
                raise CatalogueError(
                    "Dataset name does not match the existing catalogue record."
                )

            if existing_domain != statistical_domain:
                raise CatalogueError(
                    "Statistical domain does not match the existing dataset."
                )

        version_cursor = connection.execute(
            """
            SELECT COALESCE(MAX(version_number), 0)
            FROM dataset_versions
            WHERE dataset_id = ?
            """,
            (dataset_id,),
        )
        latest_version = int(version_cursor.fetchone()[0])

        expected_version = latest_version + 1

        if version_number is None:
            version_number = expected_version
        elif version_number != expected_version:
            raise CatalogueError(
                f"Expected version {expected_version}; "
                f"received version {version_number}."
            )

        result = persist_dataset_version(
            storage_root=root,
            dataset_id=dataset_id,
            version_number=version_number,
            dataframe=dataframe,
            source_bytes=source_bytes,
            metadata=metadata,
            application_version=application_version,
        )

        bundle_path = Path(result["bundle_path"]).resolve()
        manifest = result["manifest"]
        verification = result["verification"]

        if verification.get("verified") is not True:
            raise CatalogueError(
                "Storage verification did not confirm the dataset bundle."
            )

        schema_path = bundle_path / "standardised" / "schema.json"
        schema_document = json.loads(
            schema_path.read_text(encoding="utf-8")
        )

        bundle_relative = bundle_path.relative_to(root).as_posix()
        artifacts = manifest["artifacts"]

        raw_path = (
            f"{bundle_relative}/{artifacts['source']['path']}"
        )
        standardised_path = (
            f"{bundle_relative}/{artifacts['standardised']['path']}"
        )

        original_filename = metadata["filename"]
        source_format = Path(original_filename).suffix.lower().lstrip(".")

        protected = {
            "filename",
            "imported_at",
            "file_size_mb",
            "sha256",
            "import_method",
            "column_adjustments",
        }

        import_options = {
            key: value
            for key, value in dict(metadata).items()
            if key not in protected
        }

        version_id = manifest["version_id"]
        imported_at = _utc_now()

        connection.execute(
            """
            INSERT INTO dataset_versions(
                version_id,
                dataset_id,
                version_number,
                original_filename,
                source_format,
                source_sha256,
                source_size_bytes,
                imported_at_utc,
                import_method,
                import_options_json,
                column_adjustments_json,
                row_count,
                column_count,
                schema_json,
                raw_artifact_path,
                standardised_artifact_path,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready')
            """,
            (
                version_id,
                dataset_id,
                version_number,
                original_filename,
                source_format,
                manifest["source"]["sha256"],
                manifest["source"]["size_bytes"],
                imported_at,
                metadata["import_method"],
                _json(import_options, "Import options"),
                _json(metadata["column_adjustments"], "Column adjustments"),
                manifest["row_count"],
                manifest["column_count"],
                _json(schema_document, "Dataset schema"),
                raw_path,
                standardised_path,
            ),
        )

        for artifact_name in ("source", "standardised", "schema"):
            artifact = artifacts[artifact_name]
            artifact_id = uuid.uuid4().hex

            relative_path = (
                f"{bundle_relative}/{artifact['path']}"
            )

            if artifact_name == "source":
                file_format = source_format
            elif artifact_name == "standardised":
                file_format = "csv"
            else:
                file_format = "json"

            connection.execute(
                """
                INSERT INTO artifact_registry(
                    artifact_id,
                    version_id,
                    transformation_run_id,
                    artifact_type,
                    relative_path,
                    file_format,
                    sha256,
                    size_bytes,
                    created_at_utc
                )
                VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?)
                """,
                (
                    artifact_id,
                    version_id,
                    artifact_name,
                    relative_path,
                    file_format,
                    artifact["sha256"],
                    artifact["size_bytes"],
                    imported_at,
                ),
            )

        connection.execute(
            """
            UPDATE datasets
            SET current_version_id = ?
            WHERE dataset_id = ?
            """,
            (version_id, dataset_id),
        )

        connection.commit()
        transaction_started = False

        return {
            "dataset_id": dataset_id,
            "version_id": version_id,
            "version_number": version_number,
            "bundle_path": bundle_path,
            "verification": verification,
        }

    except Exception as exc:
        if transaction_started:
            try:
                connection.rollback()
            except sqlite3.Error:
                pass

        if bundle_path is not None and bundle_path.exists():
            try:
                shutil.rmtree(bundle_path)
            except OSError as cleanup_error:
                raise CatalogueError(
                    "Registration failed and the published bundle could "
                    f"not be removed: {bundle_path}"
                ) from cleanup_error

        raise


def get_dataset(
    connection: sqlite3.Connection,
    dataset_id: str,
) -> dict | None:
    """Retrieve one dataset catalogue record."""

    dataset_id = _text(dataset_id, "Dataset identifier")

    cursor = connection.execute(
        """
        SELECT
            dataset_id,
            dataset_name,
            statistical_domain,
            description,
            created_at_utc,
            current_version_id,
            status
        FROM datasets
        WHERE dataset_id = ?
        """,
        (dataset_id,),
    )

    return _row_dict(cursor, cursor.fetchone())


def list_dataset_versions(
    connection: sqlite3.Connection,
    dataset_id: str,
) -> list[dict]:
    """List registered dataset versions in descending version order."""

    dataset_id = _text(dataset_id, "Dataset identifier")

    cursor = connection.execute(
        """
        SELECT
            version_id,
            dataset_id,
            version_number,
            original_filename,
            source_format,
            source_sha256,
            source_size_bytes,
            imported_at_utc,
            import_method,
            row_count,
            column_count,
            status,
            raw_artifact_path,
            standardised_artifact_path
        FROM dataset_versions
        WHERE dataset_id = ?
        ORDER BY version_number DESC
        """,
        (dataset_id,),
    )

    columns = [item[0] for item in cursor.description]
    return [
        dict(zip(columns, row))
        for row in cursor.fetchall()
    ]
