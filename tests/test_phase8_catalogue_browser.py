
"""Tests for catalogue browsing and safe dataset recovery."""

import hashlib
from pathlib import Path

import pandas as pd
import pytest

from src.catalogue.database import (
    CatalogueError,
    default_catalogue_path,
)
from src.catalogue.import_workflow import register_imported_dataset
from src.ingestion.persistent_import import (
    list_catalogued_dataset_versions,
    load_and_activate_catalogued_dataset,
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


def register(root, source=SOURCE_ONE, sales=(100, 125)):
    return register_imported_dataset(
        project_root=root,
        dataset_name="Retail Trade",
        statistical_domain="Economic statistics",
        dataframe=dataframe_for(sales),
        source_bytes=source,
        metadata={
            "filename": "retail.csv",
            "imported_at": "2026-12-08T00:00:00+02:00",
            "file_size_mb": round(len(source) / (1024 * 1024), 3),
            "sha256": hashlib.sha256(source).hexdigest(),
            "import_method": "CSV | UTF-8 | Comma",
            "column_adjustments": [],
            "encoding": "UTF-8",
            "delimiter": "Comma",
            "header_row": 0,
        },
    )


def initial_state():
    return {
        "dataset": pd.DataFrame({"previous": [10, 20]}),
        "dataset_metadata": {
            "filename": "previous.csv",
            "imported_at": "2026-12-01T00:00:00+02:00",
            "file_size_mb": 0.1,
            "sha256": "previous-hash",
            "import_method": "CSV",
            "column_adjustments": [],
            "dataset_name": "Previous Dataset",
        },
        "quality_result": {"warning_count": 3},
        "validation_runs": 5,
    }


def test_version_listing_does_not_create_missing_catalogue(tmp_path):
    assert list_catalogued_dataset_versions(
        tmp_path,
        "unknown-dataset",
    ) == []

    assert not default_catalogue_path(tmp_path).exists()


def test_version_listing_returns_newest_first(tmp_path):
    first = register(tmp_path)

    second = register(
        tmp_path,
        source=SOURCE_TWO,
        sales=(150, 175),
    )

    versions = list_catalogued_dataset_versions(
        tmp_path,
        first["dataset_id"],
    )

    assert len(versions) == 2
    assert versions[0]["version_id"] == second["version_id"]
    assert versions[0]["version_number"] == 2
    assert versions[1]["version_id"] == first["version_id"]
    assert versions[1]["version_number"] == 1


def test_successful_recovery_activates_verified_current_version(tmp_path):
    registered = register(tmp_path)
    state = initial_state()

    result = load_and_activate_catalogued_dataset(
        state,
        tmp_path,
        registered["dataset_id"],
    )

    assert result["verification"]["verified"] is True
    assert state["dataset"]["sales"].tolist() == [100, 125]
    assert state["dataset_metadata"]["dataset_id"] == registered["dataset_id"]
    assert state["dataset_metadata"]["version_number"] == 1
    assert state["dataset_metadata"]["loaded_from_catalogue"] is True
    assert state["dataset_metadata"]["storage_verified"] is True
    assert state["quality_result"] is None
    assert state["validation_runs"] == 0


def test_historical_version_can_be_recovered(tmp_path):
    first = register(tmp_path)

    register(
        tmp_path,
        source=SOURCE_TWO,
        sales=(150, 175),
    )

    state = initial_state()

    result = load_and_activate_catalogued_dataset(
        state,
        tmp_path,
        first["dataset_id"],
        version_id=first["version_id"],
    )

    assert result["version"]["version_number"] == 1
    assert state["dataset"]["sales"].tolist() == [100, 125]
    assert state["dataset_metadata"]["version_number"] == 1


def test_failed_recovery_preserves_active_dataset_and_quality_state(tmp_path):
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

    state = initial_state()
    previous_dataframe = state["dataset"]
    previous_metadata = dict(state["dataset_metadata"])
    previous_quality = dict(state["quality_result"])

    with pytest.raises(StorageError):
        load_and_activate_catalogued_dataset(
            state,
            tmp_path,
            registered["dataset_id"],
        )

    assert state["dataset"] is previous_dataframe
    assert state["dataset_metadata"] == previous_metadata
    assert state["quality_result"] == previous_quality
    assert state["validation_runs"] == 5


def test_unknown_dataset_preserves_active_session(tmp_path):
    state = initial_state()
    previous_dataframe = state["dataset"]
    previous_metadata = dict(state["dataset_metadata"])

    with pytest.raises(CatalogueError):
        load_and_activate_catalogued_dataset(
            state,
            tmp_path,
            "unknown-dataset",
        )

    assert state["dataset"] is previous_dataframe
    assert state["dataset_metadata"] == previous_metadata
    assert state["quality_result"] == {"warning_count": 3}
    assert state["validation_runs"] == 5
