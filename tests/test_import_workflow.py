
"""Tests for the persistent statistical dataset import workflow."""

import hashlib
import re

import pandas as pd
import pytest

from src.catalogue.database import (
    connect_catalogue,
    default_catalogue_path,
)
from src.catalogue.service import (
    get_dataset,
    list_dataset_versions,
)
from src.catalogue.import_workflow import (
    build_dataset_id,
    find_dataset_record,
    normalise_dataset_name,
    register_imported_dataset,
)
from src.storage.filesystem import StorageError


SOURCE_ONE = b"period,sales\n2026-01,100\n2026-02,125\n"
SOURCE_TWO = b"period,sales\n2026-01,150\n2026-02,175\n"


def metadata_for(source=SOURCE_ONE, filename="retail.csv"):
    return {
        "filename": filename,
        "imported_at": "2026-12-08T00:00:00+02:00",
        "file_size_mb": round(len(source) / (1024 * 1024), 3),
        "sha256": hashlib.sha256(source).hexdigest(),
        "import_method": "CSV | UTF-8 | Comma",
        "column_adjustments": [],
        "encoding": "UTF-8",
        "delimiter": "Comma",
        "header_row": 0,
    }


def dataframe_for(sales=(100, 125)):
    return pd.DataFrame(
        {
            "period": ["2026-01", "2026-02"],
            "sales": list(sales),
        }
    )


def register(
    project_root,
    name="Retail Trade",
    domain="Economic statistics",
    source=SOURCE_ONE,
    dataframe=None,
    metadata=None,
):
    return register_imported_dataset(
        project_root=project_root,
        dataset_name=name,
        statistical_domain=domain,
        dataframe=dataframe if dataframe is not None else dataframe_for(),
        source_bytes=source,
        metadata=metadata if metadata is not None else metadata_for(source),
    )


def test_dataset_name_is_normalised():
    assert normalise_dataset_name("  Retail   Trade  ") == "Retail Trade"


def test_empty_dataset_name_is_rejected():
    with pytest.raises(ValueError, match="required"):
        normalise_dataset_name("   ")


def test_dataset_identifier_is_stable_and_valid():
    first = build_dataset_id("Retail Trade")
    second = build_dataset_id(" retail   trade ")

    assert first == second
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", first)
    assert len(first) <= 63


def test_different_dataset_names_have_different_identifiers():
    first = build_dataset_id("Retail Trade")
    second = build_dataset_id("Consumer Price Index")

    assert first != second


def test_lookup_does_not_create_a_database(tmp_path):
    project_root = tmp_path / "new-project"

    record = find_dataset_record(project_root, "Retail Trade")

    assert record is None
    assert not default_catalogue_path(project_root).exists()
    assert not project_root.exists()


def test_first_import_creates_catalogue_and_verified_bundle(tmp_path):
    result = register(tmp_path)

    database_path = default_catalogue_path(tmp_path)
    bundle_path = result["bundle_path"]

    assert database_path.is_file()
    assert bundle_path.is_dir()
    assert result["version_number"] == 1
    assert result["verification"]["verified"] is True
    assert result["dataset_name"] == "Retail Trade"
    assert result["statistical_domain"] == "Economic statistics"

    stored_source = (
        bundle_path / "source" / "retail.csv"
    ).read_bytes()

    assert stored_source == SOURCE_ONE

    connection = connect_catalogue(database_path)

    try:
        dataset = get_dataset(connection, result["dataset_id"])
        versions = list_dataset_versions(
            connection,
            result["dataset_id"],
        )

        assert dataset["current_version_id"] == result["version_id"]
        assert len(versions) == 1
        assert versions[0]["status"] == "ready"
    finally:
        connection.close()


def test_same_dataset_name_creates_next_immutable_version(tmp_path):
    first = register(tmp_path)

    second = register(
        tmp_path,
        source=SOURCE_TWO,
        dataframe=dataframe_for((150, 175)),
    )

    assert first["dataset_id"] == second["dataset_id"]
    assert first["version_number"] == 1
    assert second["version_number"] == 2

    assert first["version_id"] != second["version_id"]
    assert first["bundle_path"].is_dir()
    assert second["bundle_path"].is_dir()

    connection = connect_catalogue(default_catalogue_path(tmp_path))

    try:
        versions = list_dataset_versions(
            connection,
            first["dataset_id"],
        )

        assert [item["version_number"] for item in versions] == [2, 1]

        dataset = get_dataset(connection, first["dataset_id"])

        assert dataset["current_version_id"] == second["version_id"]
    finally:
        connection.close()


def test_existing_record_can_be_found_without_mutation(tmp_path):
    first = register(tmp_path)

    record = find_dataset_record(tmp_path, "retail trade")

    assert record is not None
    assert record["dataset_id"] == first["dataset_id"]
    assert record["dataset_name"] == "Retail Trade"
    assert record["statistical_domain"] == "Economic statistics"
    assert record["current_version_id"] == first["version_id"]


def test_failed_registration_does_not_create_a_ready_dataset(tmp_path):
    invalid_metadata = metadata_for()
    invalid_metadata["sha256"] = "0" * 64

    with pytest.raises(StorageError, match="fingerprint"):
        register(
            tmp_path,
            metadata=invalid_metadata,
        )

    database_path = default_catalogue_path(tmp_path)

    assert database_path.is_file()
    assert not (tmp_path / "data" / "catalogued").exists()

    connection = connect_catalogue(database_path)

    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM datasets"
        ).fetchone()[0]

        assert count == 0
    finally:
        connection.close()


def test_existing_dataset_domain_cannot_be_changed(tmp_path):
    first = register(tmp_path)

    with pytest.raises(Exception, match="domain"):
        register(
            tmp_path,
            domain="Demographic statistics",
            source=SOURCE_TWO,
        )

    connection = connect_catalogue(default_catalogue_path(tmp_path))

    try:
        versions = list_dataset_versions(
            connection,
            first["dataset_id"],
        )

        assert len(versions) == 1
        assert versions[0]["version_number"] == 1
    finally:
        connection.close()
