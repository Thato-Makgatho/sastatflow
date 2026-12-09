
"""Tests for persistent Streamlit dataset activation."""

from pathlib import Path
import hashlib
import sqlite3

import pandas as pd
import pytest

from src.catalogue.database import default_catalogue_path
from src.ingestion.persistent_import import persist_and_activate_dataset


SOURCE_ONE = b"period,sales\n2026-01,100\n2026-02,125\n"
SOURCE_TWO = b"period,sales\n2026-01,150\n2026-02,175\n"


def dataframe_for(sales=(100, 125)):
    return pd.DataFrame(
        {
            "period": ["2026-01", "2026-02"],
            "sales": list(sales),
        }
    )


def activate(
    session_state,
    project_root,
    source=SOURCE_ONE,
    dataframe=None,
    filename="retail.csv",
    dataset_name="Retail Trade",
    statistical_domain="Economic statistics",
):
    return persist_and_activate_dataset(
        session_state=session_state,
        project_root=project_root,
        dataframe=dataframe if dataframe is not None else dataframe_for(),
        filename=filename,
        file_bytes=source,
        import_method="CSV | UTF-8 | Comma",
        adjustments=[],
        additional_metadata={
            "encoding": "UTF-8",
            "delimiter": "Comma",
            "header_row": 0,
        },
        dataset_name=dataset_name,
        statistical_domain=statistical_domain,
    )


def test_successful_registration_persists_before_activation(tmp_path):
    session_state = {
        "dataset": None,
        "dataset_metadata": None,
        "quality_result": {"old": "result"},
        "validation_runs": 4,
    }

    result = activate(session_state, tmp_path)

    assert result["version_number"] == 1
    assert result["verification"]["verified"] is True

    assert session_state["dataset"] is not None
    assert session_state["dataset"].shape == (2, 2)
    assert session_state["dataset_metadata"]["dataset_name"] == "Retail Trade"
    assert session_state["dataset_metadata"]["version_number"] == 1
    assert session_state["dataset_metadata"]["dataset_id"] == result["dataset_id"]
    assert session_state["dataset_metadata"]["storage_verified"] is True

    assert session_state["quality_result"] is None
    assert session_state["validation_runs"] == 0

    bundle = Path(session_state["dataset_metadata"]["storage_bundle_path"])
    assert bundle.is_dir()
    assert (bundle / "manifest.json").is_file()


def test_failed_persistence_preserves_previous_active_dataset(tmp_path):
    original_dataframe = pd.DataFrame({"existing": [10, 20]})
    original_metadata = {
        "filename": "previous.csv",
        "dataset_name": "Previous Dataset",
        "version_number": 3,
    }
    original_quality = {"warning_count": 2}

    session_state = {
        "dataset": original_dataframe,
        "dataset_metadata": dict(original_metadata),
        "quality_result": dict(original_quality),
        "validation_runs": 7,
    }

    with pytest.raises(ValueError, match="Unsupported"):
        activate(
            session_state,
            tmp_path,
            filename="invalid.txt",
        )

    assert session_state["dataset"] is original_dataframe
    assert session_state["dataset_metadata"] == original_metadata
    assert session_state["quality_result"] == original_quality
    assert session_state["validation_runs"] == 7

    database_path = default_catalogue_path(tmp_path)

    if database_path.exists():
        connection = sqlite3.connect(database_path)
        try:
            count = connection.execute(
                "SELECT COUNT(*) FROM datasets"
            ).fetchone()[0]
            assert count == 0
        finally:
            connection.close()


def test_second_import_activates_next_version(tmp_path):
    session_state = {
        "dataset": None,
        "dataset_metadata": None,
        "quality_result": None,
        "validation_runs": 0,
    }

    first = activate(session_state, tmp_path)

    second = activate(
        session_state,
        tmp_path,
        source=SOURCE_TWO,
        dataframe=dataframe_for((150, 175)),
    )

    assert first["dataset_id"] == second["dataset_id"]
    assert first["version_number"] == 1
    assert second["version_number"] == 2

    assert session_state["dataset_metadata"]["version_number"] == 2
    assert session_state["dataset"]["sales"].tolist() == [150, 175]

    assert first["bundle_path"].is_dir()
    assert second["bundle_path"].is_dir()


def test_invalid_session_state_is_rejected_before_storage(tmp_path):
    with pytest.raises(TypeError, match="Session state"):
        activate(None, tmp_path)

    assert not default_catalogue_path(tmp_path).exists()


def test_empty_dataframe_is_rejected_before_storage(tmp_path):
    session_state = {
        "dataset": None,
        "dataset_metadata": None,
        "quality_result": None,
        "validation_runs": 0,
    }

    with pytest.raises(ValueError, match="empty"):
        activate(
            session_state,
            tmp_path,
            dataframe=pd.DataFrame(),
        )

    assert not default_catalogue_path(tmp_path).exists()


def test_duplicate_columns_are_rejected_before_storage(tmp_path):
    session_state = {
        "dataset": None,
        "dataset_metadata": None,
        "quality_result": None,
        "validation_runs": 0,
    }

    dataframe = pd.DataFrame([[1, 2]], columns=["sales", "sales"])

    with pytest.raises(ValueError, match="unique"):
        activate(
            session_state,
            tmp_path,
            dataframe=dataframe,
        )

    assert not default_catalogue_path(tmp_path).exists()


def test_streamlit_app_starts_without_creating_production_catalogue():
    from streamlit.testing.v1 import AppTest

    project_root = Path(__file__).resolve().parents[1]
    database_path = default_catalogue_path(project_root)

    assert not database_path.exists()

    app = AppTest.from_file(
        str(project_root / "app.py"),
        default_timeout=30,
    ).run()

    assert len(app.exception) == 0
    assert app.session_state["dataset"] is None
    assert not database_path.exists()
