
"""Tests for read-only catalogue browsing and dataset recovery."""

import hashlib
import json

import pandas as pd
import pytest

from src.catalogue.database import (
    CatalogueError,
    default_catalogue_path,
)
from src.catalogue.import_workflow import (
    list_catalogued_datasets,
    load_catalogued_dataset,
    register_imported_dataset,
)
from src.storage.filesystem import StorageError


SOURCE_ONE = b"period,sales\n2026-01,100\n2026-02,125\n"
SOURCE_TWO = b"period,sales\n2026-01,150\n2026-02,175\n"


def dataframe_for(sales=(100, 125)):
    return pd.DataFrame(
        {
            "period": ["2026-01", "2026-02"],
            "sales": list(sales),
        }
    )


def metadata_for(source, filename="retail.csv"):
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


def register(
    root,
    source=SOURCE_ONE,
    dataframe=None,
    dataset_name="Retail Trade",
):
    return register_imported_dataset(
        project_root=root,
        dataset_name=dataset_name,
        statistical_domain="Economic statistics",
        dataframe=dataframe if dataframe is not None else dataframe_for(),
        source_bytes=source,
        metadata=metadata_for(source),
    )


def test_empty_catalogue_listing_does_not_create_database(tmp_path):
    assert list_catalogued_datasets(tmp_path) == []
    assert not default_catalogue_path(tmp_path).exists()


def test_catalogue_listing_returns_current_active_dataset(tmp_path):
    registered = register(tmp_path)

    records = list_catalogued_datasets(tmp_path)

    assert len(records) == 1

    record = records[0]

    assert record["dataset_id"] == registered["dataset_id"]
    assert record["dataset_name"] == "Retail Trade"
    assert record["statistical_domain"] == "Economic statistics"
    assert record["current_version_id"] == registered["version_id"]
    assert record["version_number"] == 1
    assert record["row_count"] == 2
    assert record["column_count"] == 2


def test_load_current_version_restores_dataframe_and_metadata(tmp_path):
    registered = register(tmp_path)

    result = load_catalogued_dataset(
        tmp_path,
        registered["dataset_id"],
    )

    assert result["verification"]["verified"] is True
    assert result["version"]["version_number"] == 1
    assert result["dataframe"].shape == (2, 2)
    assert result["dataframe"]["sales"].tolist() == [100, 125]

    metadata = result["metadata"]

    assert metadata["dataset_name"] == "Retail Trade"
    assert metadata["statistical_domain"] == "Economic statistics"
    assert metadata["version_number"] == 1
    assert metadata["loaded_from_catalogue"] is True
    assert metadata["storage_verified"] is True
    assert metadata["filename"] == "retail.csv"


def test_load_defaults_to_latest_registered_version(tmp_path):
    first = register(tmp_path)

    register(
        tmp_path,
        source=SOURCE_TWO,
        dataframe=dataframe_for((150, 175)),
    )

    latest = load_catalogued_dataset(
        tmp_path,
        first["dataset_id"],
    )

    assert latest["version"]["version_number"] == 2
    assert latest["dataframe"]["sales"].tolist() == [150, 175]


def test_load_can_select_an_older_immutable_version(tmp_path):
    first = register(tmp_path)

    register(
        tmp_path,
        source=SOURCE_TWO,
        dataframe=dataframe_for((150, 175)),
    )

    older = load_catalogued_dataset(
        tmp_path,
        first["dataset_id"],
        version_id=first["version_id"],
    )

    assert older["version"]["version_number"] == 1
    assert older["dataframe"]["sales"].tolist() == [100, 125]


def test_load_fails_when_catalogue_does_not_exist(tmp_path):
    with pytest.raises(CatalogueError, match="catalogue"):
        load_catalogued_dataset(
            tmp_path,
            "missing-dataset",
        )

    assert not default_catalogue_path(tmp_path).exists()


def test_load_fails_for_unknown_dataset(tmp_path):
    register(tmp_path)

    with pytest.raises(CatalogueError, match="does not exist"):
        load_catalogued_dataset(
            tmp_path,
            "unknown-dataset",
        )


def test_load_fails_for_version_from_another_dataset(tmp_path):
    first = register(tmp_path)

    second = register(
        tmp_path,
        source=SOURCE_TWO,
        dataframe=dataframe_for((150, 175)),
        dataset_name="Other Dataset",
    )

    assert first["dataset_id"] != second["dataset_id"]
    assert first["version_id"] != second["version_id"]

    with pytest.raises(CatalogueError, match="does not belong"):
        load_catalogued_dataset(
            tmp_path,
            first["dataset_id"],
            version_id=second["version_id"],
        )


def test_tampered_standardised_file_is_rejected(tmp_path):
    registered = register(tmp_path)

    data_path = (
        registered["bundle_path"]
        / "standardised"
        / "data.csv"
    )

    data_path.write_text(
        "period,sales\n2026-01,999999\n",
        encoding="utf-8",
    )

    with pytest.raises(StorageError, match="fingerprint"):
        load_catalogued_dataset(
            tmp_path,
            registered["dataset_id"],
        )


def test_missing_bundle_is_rejected(tmp_path):
    registered = register(tmp_path)

    import shutil
    shutil.rmtree(registered["bundle_path"])

    with pytest.raises(StorageError, match="missing|inaccessible"):
        load_catalogued_dataset(
            tmp_path,
            registered["dataset_id"],
        )
