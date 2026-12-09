
"""Tests for the SAStatFlow SQLite catalogue foundation."""

import sqlite3

import pytest

from src.catalogue.database import (
    SCHEMA_VERSION,
    CatalogueSchemaError,
    connect_catalogue,
    default_catalogue_path,
    initialize_catalogue,
)


def make_catalogue(tmp_path):
    # Constraint and trigger tests use in-memory databases.
    connection = connect_catalogue(":memory:")
    initialize_catalogue(connection)
    return connection


def add_dataset(connection, dataset_id="dataset-001"):
    connection.execute(
        """
        INSERT INTO datasets(
            dataset_id,
            dataset_name,
            statistical_domain,
            created_at_utc
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            dataset_id,
            "Test dataset",
            "economic statistics",
            "2026-12-08T00:00:00Z",
        ),
    )


def add_version(
    connection,
    version_id="version-001",
    dataset_id="dataset-001",
    version_number=1,
):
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
            row_count,
            column_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            version_id,
            dataset_id,
            version_number,
            "source.csv",
            "csv",
            "a" * 64,
            100,
            "2026-12-08T00:00:00Z",
            "upload",
            10,
            3,
        ),
    )


def mark_version_ready(connection, version_id="version-001"):
    connection.execute(
        """
        UPDATE dataset_versions
        SET status = 'ready',
            raw_artifact_path = 'source/source.csv',
            standardised_artifact_path = 'standardised/data.csv'
        WHERE version_id = ?
        """,
        (version_id,),
    )


def test_catalogue_creates_expected_tables_and_schema_version(tmp_path):
    connection = make_catalogue(tmp_path)

    tables = {
        row["name"]
        for row in connection.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type = 'table'
            """
        )
    }

    expected = {
        "catalogue_meta",
        "datasets",
        "dataset_versions",
        "validation_runs",
        "transformation_runs",
        "transformation_run_inputs",
        "transformation_run_outputs",
        "artifact_registry",
    }

    assert expected.issubset(tables)

    row = connection.execute(
        """
        SELECT meta_value FROM catalogue_meta
        WHERE meta_key = 'schema_version'
        """
    ).fetchone()

    assert int(row["meta_value"]) == SCHEMA_VERSION
    connection.close()


def test_foreign_keys_are_enabled(tmp_path):
    connection = make_catalogue(tmp_path)

    assert connection.execute(
        "PRAGMA foreign_keys"
    ).fetchone()[0] == 1

    connection.close()


def test_default_catalogue_path_is_under_database_directory(tmp_path):
    result = default_catalogue_path(tmp_path)

    assert result == (
        tmp_path.resolve()
        / "database"
        / "sastatflow_catalogue.sqlite3"
    )


def test_connection_creates_parent_directory(tmp_path):
    path = tmp_path / "new" / "nested" / "catalogue.sqlite3"

    connection = connect_catalogue(path)
    try:
        initialize_catalogue(connection)
        assert path.is_file()
    finally:
        connection.close()

    # Reopen the same on-disk database and verify durable schema state.
    reopened = connect_catalogue(path)
    try:
        row = reopened.execute(
            """
            SELECT meta_value
            FROM catalogue_meta
            WHERE meta_key = 'schema_version'
            """
        ).fetchone()

        assert int(row["meta_value"]) == SCHEMA_VERSION
    finally:
        reopened.close()


def test_duplicate_dataset_version_number_is_rejected(tmp_path):
    connection = make_catalogue(tmp_path)
    add_dataset(connection)
    add_version(connection)

    with pytest.raises(sqlite3.IntegrityError):
        add_version(
            connection,
            version_id="version-002",
            version_number=1,
        )

    connection.close()


def test_dataset_current_version_requires_ready_version(tmp_path):
    connection = make_catalogue(tmp_path)
    add_dataset(connection)
    add_version(connection)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            UPDATE datasets
            SET current_version_id = ?
            WHERE dataset_id = ?
            """,
            ("version-001", "dataset-001"),
        )

    mark_version_ready(connection)

    connection.execute(
        """
        UPDATE datasets
        SET current_version_id = ?
        WHERE dataset_id = ?
        """,
        ("version-001", "dataset-001"),
    )

    current = connection.execute(
        """
        SELECT current_version_id
        FROM datasets
        WHERE dataset_id = ?
        """,
        ("dataset-001",),
    ).fetchone()

    assert current["current_version_id"] == "version-001"
    connection.close()


def test_dataset_cannot_select_another_datasets_version(tmp_path):
    connection = make_catalogue(tmp_path)

    add_dataset(connection, "dataset-A")
    add_dataset(connection, "dataset-B")

    add_version(connection, "version-A", "dataset-A", 1)
    add_version(connection, "version-B", "dataset-B", 1)

    mark_version_ready(connection, "version-B")

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            UPDATE datasets
            SET current_version_id = ?
            WHERE dataset_id = ?
            """,
            ("version-B", "dataset-A"),
        )

    connection.close()


def test_ready_dataset_versions_cannot_be_updated_or_deleted(tmp_path):
    connection = make_catalogue(tmp_path)
    add_dataset(connection)
    add_version(connection)
    mark_version_ready(connection)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            UPDATE dataset_versions
            SET original_filename = 'changed.csv'
            WHERE version_id = ?
            """,
            ("version-001",),
        )

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            DELETE FROM dataset_versions
            WHERE version_id = ?
            """,
            ("version-001",),
        )

    connection.close()


def test_validation_run_requires_an_existing_version(tmp_path):
    connection = make_catalogue(tmp_path)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO validation_runs(
                validation_run_id,
                version_id,
                ruleset_name,
                ruleset_version,
                started_at_utc,
                result_status
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "validation-001",
                "missing-version",
                "basic-quality",
                "1.0",
                "2026-12-08T00:00:00Z",
                "pass",
            ),
        )

    connection.close()


def test_transformation_supports_multiple_inputs_and_outputs(tmp_path):
    connection = make_catalogue(tmp_path)

    for dataset_id in ("dataset-A", "dataset-B", "dataset-C"):
        add_dataset(connection, dataset_id)

    add_version(connection, "version-A", "dataset-A", 1)
    add_version(connection, "version-B", "dataset-B", 1)
    add_version(connection, "version-C", "dataset-C", 1)

    for version_id in ("version-A", "version-B", "version-C"):
        mark_version_ready(connection, version_id)

    connection.execute(
        """
        INSERT INTO transformation_runs(
            transformation_run_id,
            transformation_name,
            transformation_version,
            started_at_utc,
            execution_status
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            "run-001",
            "combine-statistical-series",
            "1.0",
            "2026-12-08T00:00:00Z",
            "succeeded",
        ),
    )

    connection.executemany(
        """
        INSERT INTO transformation_run_inputs(
            transformation_run_id,
            version_id,
            input_role,
            input_order
        )
        VALUES (?, ?, ?, ?)
        """,
        [
            ("run-001", "version-A", "source", 1),
            ("run-001", "version-B", "source", 2),
        ],
    )

    connection.execute(
        """
        INSERT INTO transformation_run_outputs(
            transformation_run_id,
            version_id,
            output_role,
            output_order
        )
        VALUES (?, ?, ?, ?)
        """,
        ("run-001", "version-C", "combined", 1),
    )

    inputs = connection.execute(
        """
        SELECT version_id
        FROM transformation_run_inputs
        WHERE transformation_run_id = ?
        ORDER BY input_order
        """,
        ("run-001",),
    ).fetchall()

    outputs = connection.execute(
        """
        SELECT version_id
        FROM transformation_run_outputs
        WHERE transformation_run_id = ?
        """,
        ("run-001",),
    ).fetchall()

    assert [row["version_id"] for row in inputs] == [
        "version-A",
        "version-B",
    ]

    assert [row["version_id"] for row in outputs] == [
        "version-C",
    ]

    connection.close()


def test_artifact_requires_a_valid_owner(tmp_path):
    connection = make_catalogue(tmp_path)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO artifact_registry(
                artifact_id,
                artifact_type,
                relative_path,
                file_format,
                sha256,
                size_bytes,
                created_at_utc
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "artifact-001",
                "report",
                "reports/output.csv",
                "csv",
                "b" * 64,
                100,
                "2026-12-08T00:00:00Z",
            ),
        )

    connection.close()


def test_incompatible_schema_version_is_rejected(tmp_path):
    connection = make_catalogue(tmp_path)

    connection.execute(
        """
        UPDATE catalogue_meta
        SET meta_value = '99'
        WHERE meta_key = 'schema_version'
        """
    )
    connection.commit()

    with pytest.raises(CatalogueSchemaError):
        initialize_catalogue(connection)

    connection.close()
