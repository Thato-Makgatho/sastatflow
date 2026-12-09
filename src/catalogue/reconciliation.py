"""Read-only storage reconciliation for SAStatFlow."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sqlite3

from .database import (
    SCHEMA_VERSION,
    CatalogueSchemaError,
    default_catalogue_path,
)
from ..storage.filesystem import (
    StorageError,
    default_storage_root,
    verify_dataset_bundle,
)

CLASSIFICATIONS = (
    "registered_and_verified",
    "valid_orphan_bundle",
    "incomplete_staging_directory",
    "missing_registered_bundle",
    "invalid_or_corrupt_bundle",
    "unexpected_storage_entry",
)

_DATASET_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_VERSION_PATTERN = re.compile(r"^v([0-9]{4,})$")

_REQUIRED_TABLES = {
    "catalogue_meta",
    "datasets",
    "dataset_versions",
    "artifact_registry",
}


def _catalogue_inventory(database_path: Path) -> tuple[bool, dict]:
    """Read the catalogue using a read-only SQLite connection."""

    if not database_path.is_file():
        return False, {}

    uri = database_path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("PRAGMA query_only = ON")

        check = connection.execute("PRAGMA quick_check").fetchone()

        if check is None or check[0] != "ok":
            raise CatalogueSchemaError("SQLite catalogue integrity check failed.")

        foreign_key_errors = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_errors:
            raise CatalogueSchemaError(
                "SQLite catalogue contains foreign-key violations."
            )

        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

        missing = _REQUIRED_TABLES - tables

        if missing:
            raise CatalogueSchemaError(
                f"Catalogue is missing required tables: {sorted(missing)}"
            )

        schema_row = connection.execute(
            "SELECT meta_value FROM catalogue_meta "
            "WHERE meta_key = 'schema_version'"
        ).fetchone()

        if schema_row is None:
            raise CatalogueSchemaError("Catalogue schema version is missing.")

        try:
            schema_version = int(schema_row["meta_value"])
        except (TypeError, ValueError) as exc:
            raise CatalogueSchemaError("Catalogue schema version is invalid.") from exc

        if schema_version != SCHEMA_VERSION:
            raise CatalogueSchemaError(
                f"Unsupported catalogue schema version: {schema_version}"
            )

        rows = connection.execute(
            """
            SELECT
                v.*,
                d.dataset_name,
                d.statistical_domain,
                d.status AS dataset_status,
                d.current_version_id
            FROM dataset_versions AS v
            INNER JOIN datasets AS d
                ON d.dataset_id = v.dataset_id
            ORDER BY v.dataset_id, v.version_number
            """
        ).fetchall()

        artifact_rows = connection.execute(
            """
            SELECT
                artifact_id,
                version_id,
                artifact_type,
                relative_path,
                file_format,
                sha256,
                size_bytes
            FROM artifact_registry
            WHERE version_id IS NOT NULL
            ORDER BY version_id, artifact_type
            """
        ).fetchall()

        artifacts_by_version = {}

        for row in artifact_rows:
            item = dict(row)
            artifacts_by_version.setdefault(
                item["version_id"], []
            ).append(item)

        records = {}

        for row in rows:
            record = dict(row)
            record["artifacts"] = artifacts_by_version.get(
                record["version_id"], []
            )

            dataset_id = record["dataset_id"]
            version_number = int(record["version_number"])

            if not _DATASET_ID_PATTERN.fullmatch(dataset_id):
                raise CatalogueSchemaError(
                    f"Invalid dataset identifier in catalogue: {dataset_id!r}"
                )

            key = (dataset_id, version_number)

            if key in records:
                raise CatalogueSchemaError(
                    f"Duplicate catalogue version key: {key}"
                )

            records[key] = record

        return True, records

    finally:
        connection.close()


def _verify_registered_bundle(
    storage_root: Path,
    record: dict,
    bundle_path: Path,
) -> None:
    """Verify agreement between catalogue, manifest and registered artifacts."""

    dataset_id = record["dataset_id"]
    version_number = int(record["version_number"])
    version_id = record["version_id"]

    if record["status"] != "ready":
        raise StorageError(
            f"Catalogue version is not ready: {record['status']!r}"
        )

    if bundle_path.is_symlink():
        raise StorageError("Registered bundle is a symbolic link.")

    if not bundle_path.is_dir():
        raise StorageError("Registered bundle is not a directory.")

    storage_resolved = storage_root.resolve(strict=True)
    bundle_resolved = bundle_path.resolve(strict=True)

    if not bundle_resolved.is_relative_to(storage_resolved):
        raise StorageError("Registered bundle escapes managed storage.")

    verification = verify_dataset_bundle(bundle_resolved)

    if verification.get("verified") is not True:
        raise StorageError("Bundle integrity verification failed.")

    for key, expected in [
        ("dataset_id", dataset_id),
        ("version_id", version_id),
        ("version_number", version_number),
    ]:
        if verification.get(key) != expected:
            raise StorageError(
                f"Bundle {key} does not match the catalogue."
            )

    manifest = json.loads(
        (bundle_resolved / "manifest.json").read_text(encoding="utf-8")
    )

    if manifest.get("dataset_id") != dataset_id:
        raise StorageError("Manifest dataset identifier mismatch.")

    if manifest.get("version_id") != version_id:
        raise StorageError("Manifest version identifier mismatch.")

    if manifest.get("version_number") != version_number:
        raise StorageError("Manifest version number mismatch.")

    source = manifest.get("source", {})

    if source.get("sha256") != record["source_sha256"]:
        raise StorageError("Source SHA256 disagrees with catalogue.")

    if source.get("size_bytes") != record["source_size_bytes"]:
        raise StorageError("Source size disagrees with catalogue.")

    if manifest.get("row_count") != record["row_count"]:
        raise StorageError("Dataset row count disagrees with catalogue.")

    if manifest.get("column_count") != record["column_count"]:
        raise StorageError("Dataset column count disagrees with catalogue.")

    artifacts = manifest.get("artifacts")

    expected_types = {"source", "standardised", "schema"}

    if not isinstance(artifacts, dict) or set(artifacts) != expected_types:
        raise StorageError("Manifest artifact definitions are invalid.")

    bundle_relative = f"{dataset_id}/v{version_number:04d}"

    expected_paths = {
        "source": (
            f"{bundle_relative}/{artifacts['source']['path']}"
        ),
        "standardised": (
            f"{bundle_relative}/{artifacts['standardised']['path']}"
        ),
        "schema": (
            f"{bundle_relative}/{artifacts['schema']['path']}"
        ),
    }

    if record["raw_artifact_path"] != expected_paths["source"]:
        raise StorageError("Raw artifact path disagrees with catalogue.")

    if record["standardised_artifact_path"] != expected_paths["standardised"]:
        raise StorageError("Standardised artifact path disagrees with catalogue.")

    registered = record["artifacts"]

    if (
        len(registered) != 3
        or {item["artifact_type"] for item in registered} != expected_types
    ):
        raise StorageError("Catalogue artifact registry is incomplete.")

    registered_by_type = {
        item["artifact_type"]: item for item in registered
    }

    formats = {
        "source": record["source_format"],
        "standardised": "csv",
        "schema": "json",
    }

    for artifact_type in expected_types:
        db_item = registered_by_type[artifact_type]
        manifest_item = artifacts[artifact_type]
        verified_item = verification["artifacts"][artifact_type]

        if db_item["relative_path"] != expected_paths[artifact_type]:
            raise StorageError(f"Artifact path mismatch: {artifact_type}")

        if db_item["sha256"] != verified_item["sha256"]:
            raise StorageError(f"Artifact hash mismatch: {artifact_type}")

        if db_item["size_bytes"] != verified_item["size_bytes"]:
            raise StorageError(f"Artifact size mismatch: {artifact_type}")

        if db_item["file_format"] != formats[artifact_type]:
            raise StorageError(f"Artifact file format mismatch: {artifact_type}")

    schema_path = bundle_resolved / artifacts["schema"]["path"]
    stored_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    catalogue_schema = json.loads(record["schema_json"])

    if stored_schema != catalogue_schema:
        raise StorageError("Stored schema disagrees with catalogue schema.")


def _verify_orphan_bundle(
    storage_root: Path,
    dataset_id: str,
    version_number: int,
    bundle_path: Path,
) -> None:
    """Verify an unregistered bundle without adopting it."""

    if bundle_path.is_symlink() or not bundle_path.is_dir():
        raise StorageError("Orphan bundle is not a regular directory.")

    storage_resolved = storage_root.resolve(strict=True)
    bundle_resolved = bundle_path.resolve(strict=True)

    if not bundle_resolved.is_relative_to(storage_resolved):
        raise StorageError("Orphan bundle escapes managed storage.")

    verification = verify_dataset_bundle(bundle_resolved)

    if verification.get("verified") is not True:
        raise StorageError("Orphan bundle integrity verification failed.")

    if verification.get("dataset_id") != dataset_id:
        raise StorageError("Orphan dataset identifier disagrees with its directory.")

    if verification.get("version_number") != version_number:
        raise StorageError("Orphan version number disagrees with its directory.")


def build_storage_reconciliation_report(
    project_root: str | Path,
) -> dict:
    """
    Inventory catalogue and filesystem consistency without changing either.

    No registration, adoption, deletion, cleanup or repair is performed.
    """

    root = Path(project_root).expanduser().resolve()

    if not root.is_dir():
        raise ValueError("Project root must be an existing directory.")

    database_path = default_catalogue_path(root)
    storage_root = default_storage_root(root)

    if storage_root.is_symlink():
        raise StorageError("Managed storage root is a symbolic link.")

    catalogue_exists, registered = _catalogue_inventory(database_path)

    findings = []

    def add(
        classification,
        path,
        dataset_id=None,
        version_number=None,
        detail=None,
    ):
        findings.append({
            "classification": classification,
            "path": str(path),
            "dataset_id": dataset_id,
            "version_number": version_number,
            "detail": detail,
        })

    registered_keys = set(registered)

    # Inspect versions that the catalogue expects to exist.
    for key, record in sorted(registered.items()):
        dataset_id, version_number = key

        bundle_path = (
            storage_root / dataset_id / f"v{version_number:04d}"
        )

        if not bundle_path.exists() and not bundle_path.is_symlink():
            add(
                "missing_registered_bundle",
                bundle_path,
                dataset_id,
                version_number,
                "Catalogue version has no filesystem bundle.",
            )
            continue

        try:
            _verify_registered_bundle(
                storage_root,
                record,
                bundle_path,
            )

            add(
                "registered_and_verified",
                bundle_path,
                dataset_id,
                version_number,
                "Catalogue and all stored artifacts agree.",
            )

        except Exception as exc:
            add(
                "invalid_or_corrupt_bundle",
                bundle_path,
                dataset_id,
                version_number,
                f"{type(exc).__name__}: {exc}",
            )

    # Inventory unregistered filesystem entries.
    if storage_root.exists():
        if not storage_root.is_dir():
            raise StorageError("Managed storage root is not a directory.")

        for dataset_directory in sorted(storage_root.iterdir()):
            dataset_id = dataset_directory.name

            if dataset_directory.is_symlink():
                add(
                    "invalid_or_corrupt_bundle",
                    dataset_directory,
                    dataset_id,
                    None,
                    "Dataset directory is a symbolic link.",
                )
                continue

            if not dataset_directory.is_dir():
                add(
                    "unexpected_storage_entry",
                    dataset_directory,
                    dataset_id,
                    None,
                    "Unexpected file at the storage root.",
                )
                continue

            if not _DATASET_ID_PATTERN.fullmatch(dataset_id):
                add(
                    "unexpected_storage_entry",
                    dataset_directory,
                    dataset_id,
                    None,
                    "Invalid dataset directory name.",
                )
                continue

            children = sorted(dataset_directory.iterdir())

            if not children:
                add(
                    "unexpected_storage_entry",
                    dataset_directory,
                    dataset_id,
                    None,
                    "Empty dataset storage directory.",
                )
                continue

            for child in children:
                if child.name.startswith(".staging-"):
                    add(
                        "incomplete_staging_directory",
                        child,
                        dataset_id,
                        None,
                        "Staging entry requires investigation; not removed.",
                    )
                    continue

                match = _VERSION_PATTERN.fullmatch(child.name)

                if match is None:
                    add(
                        "unexpected_storage_entry",
                        child,
                        dataset_id,
                        None,
                        "Unrecognised entry in the dataset directory.",
                    )
                    continue

                version_number = int(match.group(1))
                key = (dataset_id, version_number)

                if key in registered_keys:
                    continue

                try:
                    _verify_orphan_bundle(
                        storage_root,
                        dataset_id,
                        version_number,
                        child,
                    )

                    add(
                        "valid_orphan_bundle",
                        child,
                        dataset_id,
                        version_number,
                        "Verified bundle has no registered catalogue version.",
                    )

                except Exception as exc:
                    add(
                        "invalid_or_corrupt_bundle",
                        child,
                        dataset_id,
                        version_number,
                        f"{type(exc).__name__}: {exc}",
                    )

    counts = Counter(
        item["classification"] for item in findings
    )

    summary = {
        name: counts.get(name, 0)
        for name in CLASSIFICATIONS
    }

    return {
        "report_type": "read_only_storage_reconciliation",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "project_root": str(root),
        "catalogue_path": str(database_path),
        "storage_root": str(storage_root),
        "catalogue_exists": catalogue_exists,
        "dry_run": True,
        "mutations_performed": False,
        "registered_version_count": len(registered),
        "finding_count": len(findings),
        "summary": summary,
        "findings": findings,
    }