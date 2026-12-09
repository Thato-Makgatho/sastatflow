
"""SQLite catalogue foundations for SAStatFlow."""

from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_VERSION = 1


class CatalogueError(RuntimeError):
    """Base exception for catalogue operations."""


class CatalogueSchemaError(CatalogueError):
    """Raised when the catalogue schema is incompatible."""


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS catalogue_meta (
    meta_key TEXT PRIMARY KEY NOT NULL,
    meta_value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id TEXT PRIMARY KEY NOT NULL,
    dataset_name TEXT NOT NULL
        CHECK(length(trim(dataset_name)) > 0),
    statistical_domain TEXT NOT NULL DEFAULT 'unspecified'
        CHECK(length(trim(statistical_domain)) > 0),
    description TEXT,
    created_at_utc TEXT NOT NULL,
    current_version_id TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK(status IN ('active', 'archived'))
);

CREATE TABLE IF NOT EXISTS dataset_versions (
    version_id TEXT PRIMARY KEY NOT NULL,
    dataset_id TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK(version_number > 0),

    original_filename TEXT NOT NULL
        CHECK(length(trim(original_filename)) > 0),

    source_format TEXT NOT NULL
        CHECK(source_format IN ('csv', 'xlsx', 'xlsm')),

    source_sha256 TEXT NOT NULL
        CHECK(
            length(source_sha256) = 64
            AND source_sha256 = lower(source_sha256)
            AND source_sha256 NOT GLOB '*[^0-9a-f]*'
        ),

    source_size_bytes INTEGER NOT NULL
        CHECK(source_size_bytes > 0),

    imported_at_utc TEXT NOT NULL,
    import_method TEXT NOT NULL,
    import_options_json TEXT NOT NULL DEFAULT '{}',
    column_adjustments_json TEXT NOT NULL DEFAULT '[]',

    row_count INTEGER CHECK(row_count IS NULL OR row_count >= 0),
    column_count INTEGER CHECK(column_count IS NULL OR column_count > 0),

    schema_json TEXT NOT NULL DEFAULT '{}',

    raw_artifact_path TEXT,
    standardised_artifact_path TEXT,

    status TEXT NOT NULL DEFAULT 'staging'
        CHECK(status IN ('staging', 'ready', 'failed')),

    UNIQUE(dataset_id, version_number),
    UNIQUE(dataset_id, version_id),

    CHECK(
        status <> 'ready'
        OR (
            raw_artifact_path IS NOT NULL
            AND standardised_artifact_path IS NOT NULL
        )
    ),

    FOREIGN KEY(dataset_id)
        REFERENCES datasets(dataset_id)
        ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS validation_runs (
    validation_run_id TEXT PRIMARY KEY NOT NULL,
    version_id TEXT NOT NULL,
    ruleset_name TEXT NOT NULL,
    ruleset_version TEXT NOT NULL,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT,
    result_status TEXT NOT NULL
        CHECK(result_status IN ('pass', 'warning', 'fail', 'error')),
    summary_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY(version_id)
        REFERENCES dataset_versions(version_id)
        ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS transformation_runs (
    transformation_run_id TEXT PRIMARY KEY NOT NULL,
    transformation_name TEXT NOT NULL,
    transformation_version TEXT NOT NULL,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT,
    execution_status TEXT NOT NULL
        CHECK(execution_status IN ('running', 'succeeded', 'failed'))
);

CREATE TABLE IF NOT EXISTS transformation_run_inputs (
    transformation_run_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    input_role TEXT NOT NULL DEFAULT 'input',
    input_order INTEGER NOT NULL DEFAULT 1 CHECK(input_order > 0),

    PRIMARY KEY(transformation_run_id, input_order),
    UNIQUE(transformation_run_id, version_id, input_role),

    FOREIGN KEY(transformation_run_id)
        REFERENCES transformation_runs(transformation_run_id)
        ON DELETE RESTRICT,

    FOREIGN KEY(version_id)
        REFERENCES dataset_versions(version_id)
        ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS transformation_run_outputs (
    transformation_run_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    output_role TEXT NOT NULL DEFAULT 'output',
    output_order INTEGER NOT NULL DEFAULT 1 CHECK(output_order > 0),

    PRIMARY KEY(transformation_run_id, output_order),
    UNIQUE(transformation_run_id, version_id, output_role),

    FOREIGN KEY(transformation_run_id)
        REFERENCES transformation_runs(transformation_run_id)
        ON DELETE RESTRICT,

    FOREIGN KEY(version_id)
        REFERENCES dataset_versions(version_id)
        ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS artifact_registry (
    artifact_id TEXT PRIMARY KEY NOT NULL,

    version_id TEXT,
    transformation_run_id TEXT,

    artifact_type TEXT NOT NULL,
    relative_path TEXT NOT NULL UNIQUE,
    file_format TEXT NOT NULL,

    sha256 TEXT NOT NULL
        CHECK(
            length(sha256) = 64
            AND sha256 = lower(sha256)
            AND sha256 NOT GLOB '*[^0-9a-f]*'
        ),

    size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
    created_at_utc TEXT NOT NULL,

    CHECK(
        version_id IS NOT NULL
        OR transformation_run_id IS NOT NULL
    ),

    FOREIGN KEY(version_id)
        REFERENCES dataset_versions(version_id)
        ON DELETE RESTRICT,

    FOREIGN KEY(transformation_run_id)
        REFERENCES transformation_runs(transformation_run_id)
        ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_dataset_versions_dataset
    ON dataset_versions(dataset_id, version_number);

CREATE INDEX IF NOT EXISTS idx_validation_runs_version
    ON validation_runs(version_id);

CREATE INDEX IF NOT EXISTS idx_transformation_inputs_version
    ON transformation_run_inputs(version_id);

CREATE INDEX IF NOT EXISTS idx_transformation_outputs_version
    ON transformation_run_outputs(version_id);

CREATE INDEX IF NOT EXISTS idx_artifact_registry_version
    ON artifact_registry(version_id);

CREATE TRIGGER IF NOT EXISTS trg_dataset_current_version_valid
BEFORE UPDATE OF current_version_id ON datasets
WHEN NEW.current_version_id IS NOT NULL
AND NOT EXISTS (
    SELECT 1
    FROM dataset_versions
    WHERE dataset_versions.version_id = NEW.current_version_id
      AND dataset_versions.dataset_id = NEW.dataset_id
      AND dataset_versions.status = 'ready'
)
BEGIN
    SELECT RAISE(
        ABORT,
        'Current version must belong to the dataset and be ready.'
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_ready_version_no_update
BEFORE UPDATE ON dataset_versions
WHEN OLD.status = 'ready'
BEGIN
    SELECT RAISE(
        ABORT,
        'Ready dataset versions are immutable.'
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_ready_version_no_delete
BEFORE DELETE ON dataset_versions
WHEN OLD.status = 'ready'
BEGIN
    SELECT RAISE(
        ABORT,
        'Ready dataset versions cannot be deleted.'
    );
END;
"""


def default_catalogue_path(project_root: str | Path) -> Path:
    """Return the proposed local catalogue database path."""
    return Path(project_root).resolve() / "database" / "sastatflow_catalogue.sqlite3"


def connect_catalogue(
    database_path: str | Path,
    timeout_seconds: float = 5.0,
) -> sqlite3.Connection:
    """Create a SQLite connection with foreign-key enforcement."""
    if isinstance(timeout_seconds, bool) or not isinstance(
        timeout_seconds, (int, float)
    ):
        raise TypeError("Timeout must be a positive number.")

    if timeout_seconds <= 0:
        raise ValueError("Timeout must be positive.")

    path_string = str(database_path)

    if not path_string.strip():
        raise ValueError("A database path is required.")

    if path_string != ":memory:":
        path = Path(path_string).expanduser()

        if path.exists() and path.is_dir():
            raise ValueError("Database path points to a directory.")

        path.parent.mkdir(parents=True, exist_ok=True)
        path_string = str(path)

    connection = sqlite3.connect(
        path_string,
        timeout=float(timeout_seconds),
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        f"PRAGMA busy_timeout = {int(timeout_seconds * 1000)}"
    )

    return connection


def initialize_catalogue(connection: sqlite3.Connection) -> None:
    """Create catalogue tables and verify the supported schema version."""
    if not isinstance(connection, sqlite3.Connection):
        raise TypeError("A SQLite connection is required.")

    if connection.in_transaction:
        raise CatalogueError(
            "Initialise the catalogue outside an existing transaction."
        )

    if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise CatalogueError("SQLite foreign-key enforcement is disabled.")

    connection.executescript(SCHEMA_SQL)

    row = connection.execute(
        """
        SELECT meta_value
        FROM catalogue_meta
        WHERE meta_key = 'schema_version'
        """
    ).fetchone()

    if row is None:
        connection.execute(
            """
            INSERT INTO catalogue_meta(meta_key, meta_value)
            VALUES ('schema_version', ?)
            """,
            (str(SCHEMA_VERSION),),
        )
        connection.commit()
        return

    try:
        current_version = int(row["meta_value"])
    except (TypeError, ValueError) as exc:
        raise CatalogueSchemaError(
            "Catalogue schema version is invalid."
        ) from exc

    if current_version != SCHEMA_VERSION:
        raise CatalogueSchemaError(
            f"Catalogue schema version {current_version} is not supported; "
            f"this application supports version {SCHEMA_VERSION}."
        )
