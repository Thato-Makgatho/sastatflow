"""Verified local backup and restore operations for SAStatFlow."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import sys
import uuid

from src.catalogue.database import default_catalogue_path
from src.catalogue.reconciliation import build_storage_reconciliation_report
from src.storage.filesystem import default_storage_root


BACKUP_FORMAT = "sastatflow-managed-data-backup"
BACKUP_FORMAT_VERSION = 1

_UNSAFE_RECONCILIATION_STATES = (
    "incomplete_staging_directory",
    "missing_registered_bundle",
    "invalid_or_corrupt_bundle",
    "unexpected_storage_entry",
)

_RESTORE_MARKER = ".sastatflow_restore_in_progress.json"


class BackupRestoreError(RuntimeError):
    """Raised when a backup or restoration cannot be completed safely."""


def _is_link(path: Path) -> bool:
    """Detect symbolic links and, where supported, Windows junctions."""

    if path.is_symlink():
        return True

    is_junction = getattr(path, "is_junction", None)

    return bool(is_junction and is_junction())


def _require_plain_directory(path: Path, label: str) -> None:
    if _is_link(path):
        raise BackupRestoreError(f"{label} must not be a symbolic link or junction.")

    if not path.exists() or not path.is_dir():
        raise BackupRestoreError(f"{label} must be an existing directory.")


def _ensure_safe_tree(root: Path) -> None:
    """Reject links and non-regular filesystem entries in a managed tree."""

    if _is_link(root):
        raise BackupRestoreError(f"Managed directory is a link: {root}")

    if not root.is_dir():
        raise BackupRestoreError(f"Managed path is not a directory: {root}")

    for path in root.rglob("*"):
        if _is_link(path):
            raise BackupRestoreError(f"Links are not permitted in managed storage: {path}")

        mode = path.stat().st_mode

        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise BackupRestoreError(f"Unsupported filesystem entry: {path}")


def _validate_project(project_root: str | Path) -> dict:
    """Require a consistent catalogue and managed-storage inventory."""

    try:
        report = build_storage_reconciliation_report(project_root)
    except Exception as exc:
        raise BackupRestoreError(
            f"Catalogue/storage reconciliation failed: {exc}"
        ) from exc

    problems = {
        name: int(report["summary"].get(name, 0))
        for name in _UNSAFE_RECONCILIATION_STATES
        if int(report["summary"].get(name, 0)) > 0
    }

    if problems:
        raise BackupRestoreError(
            "Backup/restore refused because managed data is inconsistent: "
            + json.dumps(problems, sort_keys=True)
        )

    return report


def _sqlite_integrity_check(database_path: Path) -> None:
    """Run SQLite integrity checks using a read-only connection."""

    uri = database_path.resolve(strict=True).as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)

    try:
        checks = connection.execute("PRAGMA quick_check").fetchall()

        if not checks or any(row[0] != "ok" for row in checks):
            raise BackupRestoreError("SQLite quick_check failed.")

        foreign_key_errors = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_errors:
            raise BackupRestoreError("SQLite foreign-key check failed.")

    except sqlite3.Error as exc:
        raise BackupRestoreError(
            f"SQLite integrity check could not be completed: {exc}"
        ) from exc

    finally:
        connection.close()


def _copy_sqlite_database(source: Path, destination: Path) -> None:
    """Create a consistent SQLite snapshot with SQLite's backup API."""

    if _is_link(source) or not source.is_file():
        raise BackupRestoreError("The catalogue is not a regular database file.")

    destination.parent.mkdir(parents=True, exist_ok=True)

    source_connection = None
    destination_connection = None

    try:
        source_connection = sqlite3.connect(str(source))
        destination_connection = sqlite3.connect(str(destination))

        source_connection.backup(destination_connection)
        destination_connection.commit()

    except sqlite3.Error as exc:
        raise BackupRestoreError(
            f"SQLite database snapshot failed: {exc}"
        ) from exc

    finally:
        if destination_connection is not None:
            destination_connection.close()

        if source_connection is not None:
            source_connection.close()

    _sqlite_integrity_check(destination)


def _collect_file_records(payload_root: Path) -> list[dict]:
    """Create a sorted SHA256 inventory of every payload file."""

    if not payload_root.is_dir():
        raise BackupRestoreError("Backup payload directory is missing.")

    _ensure_safe_tree(payload_root)

    records = []

    for path in sorted(payload_root.rglob("*")):
        if not path.is_file():
            continue

        content = path.read_bytes()

        records.append({
            "path": path.relative_to(payload_root).as_posix(),
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        })

    return records


def _safe_manifest_path(value: str) -> PurePosixPath:
    """Validate a portable relative path from a backup manifest."""

    if not isinstance(value, str) or not value.strip():
        raise BackupRestoreError("Backup manifest contains an invalid path.")

    if "\\" in value or ":" in value:
        raise BackupRestoreError("Backup manifest contains a non-portable path.")

    relative = PurePosixPath(value)

    if (
        relative.is_absolute()
        or not relative.parts
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise BackupRestoreError("Backup manifest path escapes its payload.")

    return relative


def _validate_backup_reconciliation(payload_root: Path) -> dict:
    return _validate_project(payload_root)


def create_backup(
    project_root: str | Path,
    backup_root: str | Path,
) -> dict:
    """
    Create a verified directory-based snapshot of the catalogue and bundles.

    The application must be stopped before this operation so that the
    catalogue and filesystem snapshot represent one quiescent application state.
    """

    project_input = Path(project_root).expanduser()

    if _is_link(project_input):
        raise BackupRestoreError("Project root must not be a symbolic link.")

    project = project_input.resolve()

    _require_plain_directory(project, "Project root")

    backup_input = Path(backup_root).expanduser()

    if _is_link(backup_input):
        raise BackupRestoreError("Backup root must not be a symbolic link.")

    backup_input.mkdir(parents=True, exist_ok=True)
    backups = backup_input.resolve()

    if (
        backups == project
        or backups.is_relative_to(project)
        or project.is_relative_to(backups)
    ):
        raise BackupRestoreError(
            "Backup root and project root must be separate, non-nested directories."
        )

    database_source = default_catalogue_path(project)
    storage_source = default_storage_root(project)

    if database_source.is_symlink():
        raise BackupRestoreError("The catalogue database must not be a symbolic link.")

    if storage_source.is_symlink():
        raise BackupRestoreError("Managed dataset storage must not be a symbolic link.")

    if database_source.exists() and not database_source.is_file():
        raise BackupRestoreError("Catalogue path is not a regular file.")

    if storage_source.exists():
        _ensure_safe_tree(storage_source)

    # Refuse to snapshot inconsistent data. Valid orphan bundles are preserved.
    source_report = _validate_project(project)

    token = uuid.uuid4().hex
    staging = backups / f".staging-{token}"

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    final = backups / f"SASTATFLOW_Backup_{timestamp}_{token[:8]}"

    if final.exists():
        raise BackupRestoreError("Backup destination unexpectedly already exists.")

    staging.mkdir(exist_ok=False)

    try:
        payload = staging / "payload"
        payload.mkdir()

        database_destination = (
            payload / "database" / "sastatflow_catalogue.sqlite3"
        )

        storage_destination = payload / "data" / "catalogued"

        if database_source.is_file():
            _copy_sqlite_database(
                database_source,
                database_destination,
            )

        if storage_source.is_dir():
            storage_destination.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            shutil.copytree(
                storage_source,
                storage_destination,
                copy_function=shutil.copy2,
            )

        # Verify the copied database and bundles together before publication.
        copied_report = _validate_backup_reconciliation(payload)

        files = _collect_file_records(payload)

        manifest = {
            "format": BACKUP_FORMAT,
            "format_version": BACKUP_FORMAT_VERSION,
            "backup_id": token,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_project_name": project.name,
            "source_project_root": str(project),
            "catalogue_included": database_destination.is_file(),
            "storage_included": storage_destination.is_dir(),
            "file_count": len(files),
            "files": files,
            "reconciliation_summary": copied_report["summary"],
            "backup_scope": [
                "database/sastatflow_catalogue.sqlite3",
                "data/catalogued/",
            ],
        }

        manifest_path = staging / "manifest.json"
        temporary_manifest = staging / ".manifest.tmp"

        temporary_manifest.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )

        os.replace(temporary_manifest, manifest_path)

        # Verify the completed staging snapshot before publishing it.
        verification = verify_backup(staging)

        if not verification["verified"]:
            raise BackupRestoreError("Staged backup did not pass verification.")

        os.replace(staging, final)

        return {
            "backup_path": str(final),
            "backup_id": token,
            "verified": True,
            "file_count": len(files),
            "catalogue_included": database_destination.is_file(),
            "storage_included": storage_destination.is_dir(),
            "reconciliation_summary": copied_report["summary"],
        }

    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_backup(backup_path: str | Path) -> dict:
    """Verify manifest structure, every payload hash, SQLite and reconciliation."""

    backup = Path(backup_path).expanduser()

    if _is_link(backup):
        raise BackupRestoreError("Backup directory must not be a symbolic link.")

    if not backup.is_dir():
        raise BackupRestoreError("Backup directory does not exist.")

    backup = backup.resolve()
    manifest_path = backup / "manifest.json"
    payload = backup / "payload"

    if _is_link(manifest_path) or not manifest_path.is_file():
        raise BackupRestoreError("Backup manifest is missing or invalid.")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupRestoreError("Backup manifest cannot be read.") from exc

    if manifest.get("format") != BACKUP_FORMAT:
        raise BackupRestoreError("Unrecognised backup format.")

    if manifest.get("format_version") != BACKUP_FORMAT_VERSION:
        raise BackupRestoreError("Unsupported backup format version.")

    records = manifest.get("files")

    if not isinstance(records, list):
        raise BackupRestoreError("Backup manifest file inventory is invalid.")

    expected = {}

    for record in records:
        if not isinstance(record, dict):
            raise BackupRestoreError("Backup manifest contains an invalid file record.")

        relative = _safe_manifest_path(record.get("path"))

        size = record.get("size_bytes")
        digest = record.get("sha256")

        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise BackupRestoreError("Backup manifest contains an invalid file size.")

        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest.lower())
        ):
            raise BackupRestoreError("Backup manifest contains an invalid SHA256 hash.")

        key = relative.as_posix()

        if key in expected:
            raise BackupRestoreError("Backup manifest contains duplicate file paths.")

        expected[key] = {
            "size_bytes": size,
            "sha256": digest.lower(),
        }

    if manifest.get("file_count") != len(expected):
        raise BackupRestoreError("Backup manifest file count is inconsistent.")

    actual_records = _collect_file_records(payload)
    actual = {record["path"]: record for record in actual_records}

    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))

        raise BackupRestoreError(
            f"Backup payload inventory mismatch. Missing={missing}; extra={extra}"
        )

    for relative, expected_record in expected.items():
        actual_record = actual[relative]

        if actual_record["size_bytes"] != expected_record["size_bytes"]:
            raise BackupRestoreError(f"Backup file size mismatch: {relative}")

        if actual_record["sha256"] != expected_record["sha256"]:
            raise BackupRestoreError(f"Backup SHA256 mismatch: {relative}")

    database_path = payload / "database" / "sastatflow_catalogue.sqlite3"
    storage_path = payload / "data" / "catalogued"

    if manifest.get("catalogue_included") != database_path.is_file():
        raise BackupRestoreError("Backup catalogue flag disagrees with its payload.")

    if manifest.get("storage_included") != storage_path.is_dir():
        raise BackupRestoreError("Backup storage flag disagrees with its payload.")

    reconciliation = _validate_backup_reconciliation(payload)

    return {
        "verified": True,
        "backup_path": str(backup),
        "backup_id": manifest["backup_id"],
        "file_count": len(actual),
        "catalogue_included": database_path.is_file(),
        "storage_included": storage_path.is_dir(),
        "reconciliation_summary": reconciliation["summary"],
        "payload_path": str(payload),
    }


def restore_backup(
    backup_path: str | Path,
    destination_root: str | Path,
) -> dict:
    """
    Restore catalogue and managed storage into a project without managed data.

    Existing catalogue or managed storage paths are never overwritten.
    The application must be stopped before restoration.
    """

    backup_report = verify_backup(backup_path)

    destination_input = Path(destination_root).expanduser()

    if _is_link(destination_input):
        raise BackupRestoreError("Destination project root must not be a link.")

    destination = destination_input.resolve()

    _require_plain_directory(destination, "Destination project root")

    database_target = default_catalogue_path(destination)
    storage_target = default_storage_root(destination)

    if database_target.exists() or database_target.is_symlink():
        raise BackupRestoreError(
            f"Refusing to overwrite an existing catalogue: {database_target}"
        )

    if storage_target.exists() or storage_target.is_symlink():
        raise BackupRestoreError(
            f"Refusing to overwrite existing managed storage: {storage_target}"
        )

    for parent in (database_target.parent, storage_target.parent):
        if _is_link(parent):
            raise BackupRestoreError(
                f"Restore destination parent must not be a link: {parent}"
            )

    marker = destination / _RESTORE_MARKER

    if marker.exists() or marker.is_symlink():
        raise BackupRestoreError(
            "A previous restoration may have been interrupted. "
            f"Inspect this marker before proceeding: {marker}"
        )

    staging = destination / f".sastatflow_restore_staging_{uuid.uuid4().hex}"
    staging.mkdir(exist_ok=False)

    installed = []
    marker_created = False

    try:
        payload = Path(backup_report["payload_path"])

        staged_database = (
            staging / "database" / "sastatflow_catalogue.sqlite3"
        )
        staged_storage = staging / "data" / "catalogued"

        source_database = (
            payload / "database" / "sastatflow_catalogue.sqlite3"
        )
        source_storage = payload / "data" / "catalogued"

        if source_database.is_file():
            staged_database.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_database, staged_database)

        if source_storage.is_dir():
            staged_storage.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                source_storage,
                staged_storage,
                copy_function=shutil.copy2,
            )

        # Validate the complete staged restoration before installing anything.
        staged_report = _validate_project(staging)

        marker_payload = {
            "backup_path": str(Path(backup_path).resolve()),
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "destination_root": str(destination),
        }

        with marker.open("x", encoding="utf-8") as marker_file:
            json.dump(marker_payload, marker_file, indent=2)
            marker_file.write("\n")

        marker_created = True

        if staged_database.is_file():
            database_target.parent.mkdir(parents=True, exist_ok=True)

            if database_target.exists() or database_target.is_symlink():
                raise BackupRestoreError("Catalogue appeared during restoration.")

            staged_database.rename(database_target)
            installed.append(database_target)

        if staged_storage.is_dir():
            storage_target.parent.mkdir(parents=True, exist_ok=True)

            if storage_target.exists() or storage_target.is_symlink():
                raise BackupRestoreError("Managed storage appeared during restoration.")

            staged_storage.rename(storage_target)
            installed.append(storage_target)

        # Verify the installed state before removing the interruption marker.
        final_report = _validate_project(destination)

        marker.unlink()
        marker_created = False

        return {
            "restored": True,
            "backup_id": backup_report["backup_id"],
            "destination_root": str(destination),
            "catalogue_restored": database_target.is_file(),
            "storage_restored": storage_target.is_dir(),
            "reconciliation_summary": final_report["summary"],
        }

    except Exception as exc:
        # Roll back only paths installed by this restoration attempt.
        for path in reversed(installed):
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            except OSError:
                pass

        if marker_created:
            marker.unlink(missing_ok=True)

        if isinstance(exc, BackupRestoreError):
            raise

        raise BackupRestoreError(
            f"Restoration failed and its installed paths were rolled back: {exc}"
        ) from exc

    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SAStatFlow managed-data backup and restoration utility."
    )

    commands = parser.add_subparsers(dest="command", required=True)

    backup_parser = commands.add_parser("backup")
    backup_parser.add_argument("--project-root", default=".")
    backup_parser.add_argument("--backup-root", required=True)
    backup_parser.add_argument(
        "--confirm-stopped",
        action="store_true",
        help="Confirm that the Streamlit application is stopped.",
    )

    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("--backup-path", required=True)

    restore_parser = commands.add_parser("restore")
    restore_parser.add_argument("--backup-path", required=True)
    restore_parser.add_argument("--destination-root", required=True)
    restore_parser.add_argument(
        "--confirm-stopped",
        action="store_true",
        help="Confirm that the Streamlit application is stopped.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    try:
        if args.command == "backup":
            if not args.confirm_stopped:
                raise BackupRestoreError(
                    "Stop Streamlit and pass --confirm-stopped before creating a backup."
                )

            result = create_backup(
                project_root=args.project_root,
                backup_root=args.backup_root,
            )

        elif args.command == "verify":
            result = verify_backup(args.backup_path)

        elif args.command == "restore":
            if not args.confirm_stopped:
                raise BackupRestoreError(
                    "Stop Streamlit and pass --confirm-stopped before restoration."
                )

            result = restore_backup(
                backup_path=args.backup_path,
                destination_root=args.destination_root,
            )

        else:
            raise BackupRestoreError("Unsupported command.")

        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        return 0

    except (BackupRestoreError, OSError, ValueError) as exc:
        print(f"BACKUP/RESTORE ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())