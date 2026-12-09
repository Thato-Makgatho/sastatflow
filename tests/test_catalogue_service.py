
"""Integration tests for the SQLite catalogue and filesystem storage."""

from pathlib import Path
import hashlib
import sqlite3

import pandas as pd
import pytest

from src.catalogue.database import (
    CatalogueError,
    connect_catalogue,
    initialize_catalogue,
)
from src.catalogue.service import (
    get_dataset,
    list_dataset_versions,
    register_dataset_version,
)


SOURCE = b"period,sales\n2026-01,100\n2026-02,125\n"


def metadata_for(source=SOURCE, filename="source.csv"):
    return {
        "filename": filename,
        "imported_at": "2026-12-08T00:00:00+02:00",
        "file_size_mb": round(len(source) / (1024 * 1024), 3),
        "sha256": hashlib.sha256(source).hexdigest(),
        "import_method": "csv_upload",
        "column_adjustments": [],
    }


def dataframe_for(sales=(100, 125)):
    return pd.DataFrame(
        {
            "period": ["2026-01", "2026-02"],
            "sales": list(sales),
        }
    )


def make_database():
    connection = connect_catalogue(":memory:")
    initialize_catalogue(connection)
    return connection


def register(
    connection,
    storage_root,
    version=1,
    source=SOURCE,
    metadata=None,
    dataframe=None,
):
    return register_dataset_version(
        connection=connection,
        storage_root=storage_root,
        dataset_id="retail-trade",
        dataset_name="Retail Trade",
        version_number=version,
        dataframe=dataframe if dataframe is not None else dataframe_for(),
        source_bytes=source,
        metadata=metadata if metadata is not None else metadata_for(source),
        statistical_domain="economic statistics",
        description="Test retail trade dataset",
    )


def test_registration_commits_catalogue_and_storage_together(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    result = register(connection, storage_root)

    dataset = get_dataset(connection, "retail-trade")
    versions = list_dataset_versions(connection, "retail-trade")

    assert dataset["current_version_id"] == result["version_id"]
    assert len(versions) == 1
    assert versions[0]["status"] == "ready"
    assert result["verification"]["verified"] is True
    assert result["bundle_path"].is_dir()

    artifact_count = connection.execute(
        """
        SELECT COUNT(*)
        FROM artifact_registry
        WHERE version_id = ?
        """,
        (result["version_id"],),
    ).fetchone()[0]

    assert artifact_count == 3
    connection.close()


def test_registration_creates_sequential_immutable_versions(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    first = register(connection, storage_root, version=1)
    second = register(
        connection,
        storage_root,
        version=2,
        dataframe=dataframe_for((150, 175)),
    )

    assert first["version_id"] != second["version_id"]
    assert first["bundle_path"].is_dir()
    assert second["bundle_path"].is_dir()

    versions = list_dataset_versions(connection, "retail-trade")

    assert [item["version_number"] for item in versions] == [2, 1]

    dataset = get_dataset(connection, "retail-trade")
    assert dataset["current_version_id"] == second["version_id"]

    connection.close()


def test_non_sequential_version_is_rejected_without_storage(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    with pytest.raises(CatalogueError, match="first version"):
        register(connection, storage_root, version=2)

    assert get_dataset(connection, "retail-trade") is None
    assert not storage_root.exists()

    connection.close()


def test_failed_storage_validation_rolls_back_new_dataset(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    invalid_metadata = metadata_for()
    invalid_metadata["sha256"] = "0" * 64

    with pytest.raises(Exception, match="fingerprint"):
        register(
            connection,
            storage_root,
            metadata=invalid_metadata,
        )

    assert get_dataset(connection, "retail-trade") is None
    assert list_dataset_versions(connection, "retail-trade") == []
    assert not storage_root.exists()

    connection.close()


def test_existing_version_number_cannot_be_registered_twice(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    first = register(connection, storage_root, version=1)
    original_source = (
        first["bundle_path"] / "source" / "source.csv"
    ).read_bytes()

    with pytest.raises(CatalogueError, match="Expected version 2"):
        register(connection, storage_root, version=1)

    assert (
        first["bundle_path"] / "source" / "source.csv"
    ).read_bytes() == original_source

    assert len(list_dataset_versions(connection, "retail-trade")) == 1
    connection.close()


def test_existing_dataset_name_must_match(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    register(connection, storage_root)

    with pytest.raises(CatalogueError, match="name"):
        register_dataset_version(
            connection=connection,
            storage_root=storage_root,
            dataset_id="retail-trade",
            dataset_name="Different Name",
            version_number=2,
            dataframe=dataframe_for(),
            source_bytes=SOURCE,
            metadata=metadata_for(),
            statistical_domain="economic statistics",
        )

    assert len(list_dataset_versions(connection, "retail-trade")) == 1
    connection.close()


def test_catalogue_artifact_paths_reference_existing_bundle_files(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    result = register(connection, storage_root)

    records = connection.execute(
        """
        SELECT relative_path, sha256, size_bytes
        FROM artifact_registry
        WHERE version_id = ?
        """,
        (result["version_id"],),
    ).fetchall()

    for relative_path, expected_hash, expected_size in records:
        artifact_path = storage_root / Path(relative_path)

        assert artifact_path.is_file()
        content = artifact_path.read_bytes()
        assert hashlib.sha256(content).hexdigest() == expected_hash
        assert len(content) == expected_size

    connection.close()


def test_catalogue_service_requires_foreign_keys(tmp_path):
    connection = connect_catalogue(":memory:")
    initialize_catalogue(connection)

    connection.execute("PRAGMA foreign_keys = OFF")

    with pytest.raises(CatalogueError, match="foreign-key"):
        register(connection, tmp_path / "catalogued")

    assert connection.execute(
        "SELECT COUNT(*) FROM datasets"
    ).fetchone()[0] == 0

    connection.close()

def test_registration_allocates_next_version_when_number_is_omitted(tmp_path):
    connection = make_database()
    storage_root = tmp_path / "catalogued"

    first = register(connection, storage_root, version=None)
    second = register(
        connection,
        storage_root,
        version=None,
        dataframe=dataframe_for((150, 175)),
    )

    assert first["version_number"] == 1
    assert second["version_number"] == 2
    assert first["version_id"] != second["version_id"]

    versions = list_dataset_versions(connection, "retail-trade")

    assert [item["version_number"] for item in versions] == [2, 1]
    connection.close()
