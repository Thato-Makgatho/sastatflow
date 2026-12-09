
"""Tests for immutable SAStatFlow filesystem dataset bundles."""

import hashlib
import json

import pandas as pd
import pytest

from src.storage.filesystem import (
    StorageError,
    VersionAlreadyExistsError,
    build_schema_document,
    default_storage_root,
    persist_dataset_version,
    verify_dataset_bundle,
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


def sample_dataframe():
    return pd.DataFrame(
        {
            "period": ["2026-01", "2026-02"],
            "sales": [100, 125],
        }
    )


def persist_sample(tmp_path, version_number=1):
    return persist_dataset_version(
        storage_root=tmp_path / "catalogued",
        dataset_id="retail-trade",
        version_number=version_number,
        dataframe=sample_dataframe(),
        source_bytes=SOURCE,
        metadata=metadata_for(),
    )


def test_default_storage_root_is_inside_data_directory(tmp_path):
    assert default_storage_root(tmp_path) == (
        tmp_path.resolve() / "data" / "catalogued"
    )


def test_schema_document_records_column_structure():
    dataframe = pd.DataFrame(
        {
            "period": ["2026-01", None],
            "sales": [100, 125],
        }
    )

    schema = build_schema_document(dataframe)

    assert schema["row_count"] == 2
    assert schema["column_count"] == 2
    assert schema["encoding"] == "utf-8"
    assert schema["index_included"] is False

    period = schema["columns"][0]
    assert period["name"] == "period"
    assert period["nullable"] is True
    assert period["null_count"] == 1


def test_persist_creates_complete_verified_bundle(tmp_path):
    result = persist_sample(tmp_path)

    bundle = result["bundle_path"]

    assert bundle.is_dir()
    assert (bundle / "manifest.json").is_file()
    assert (bundle / "source" / "source.csv").is_file()
    assert (bundle / "standardised" / "data.csv").is_file()
    assert (bundle / "standardised" / "schema.json").is_file()

    assert result["verification"]["verified"] is True
    assert result["manifest"]["dataset_id"] == "retail-trade"
    assert result["manifest"]["version_number"] == 1


def test_original_source_bytes_are_preserved_exactly(tmp_path):
    result = persist_sample(tmp_path)

    stored_source = (
        result["bundle_path"] / "source" / "source.csv"
    ).read_bytes()

    assert stored_source == SOURCE


def test_manifest_contains_relative_artifact_paths(tmp_path):
    result = persist_sample(tmp_path)

    manifest = json.loads(
        (result["bundle_path"] / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    for artifact in manifest["artifacts"].values():
        assert not artifact["path"].startswith("/")
        assert ".." not in artifact["path"].split("/")


def test_standardised_csv_can_be_read_back(tmp_path):
    result = persist_sample(tmp_path)

    csv_path = result["bundle_path"] / "standardised" / "data.csv"
    restored = pd.read_csv(csv_path)

    assert restored.shape == (2, 2)
    assert restored["sales"].tolist() == [100, 125]


def test_source_fingerprint_mismatch_is_rejected(tmp_path):
    wrong_metadata = metadata_for()
    wrong_metadata["sha256"] = "0" * 64

    with pytest.raises(StorageError, match="fingerprint"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            1,
            sample_dataframe(),
            SOURCE,
            wrong_metadata,
        )

    assert not (tmp_path / "catalogued").exists()


def test_unsupported_source_format_is_rejected(tmp_path):
    source = b"data"
    metadata = metadata_for(source, "source.txt")

    with pytest.raises(ValueError, match="Unsupported"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            1,
            sample_dataframe(),
            source,
            metadata,
        )


def test_source_path_traversal_is_rejected(tmp_path):
    metadata = metadata_for(filename="../source.csv")

    with pytest.raises(ValueError, match="path"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            1,
            sample_dataframe(),
            SOURCE,
            metadata,
        )


def test_invalid_dataset_identifier_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="identifier"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "../outside",
            1,
            sample_dataframe(),
            SOURCE,
            metadata_for(),
        )


def test_empty_dataframe_is_rejected(tmp_path):
    with pytest.raises(StorageError, match="empty"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            1,
            pd.DataFrame(),
            SOURCE,
            metadata_for(),
        )


def test_duplicate_dataframe_columns_are_rejected(tmp_path):
    dataframe = pd.DataFrame(
        [[1, 2]],
        columns=["sales", "sales"],
    )

    with pytest.raises(StorageError, match="Duplicate"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            1,
            dataframe,
            SOURCE,
            metadata_for(),
        )


def test_existing_version_is_never_overwritten(tmp_path):
    first = persist_sample(tmp_path)

    stored_source = (
        first["bundle_path"] / "source" / "source.csv"
    ).read_bytes()

    with pytest.raises(VersionAlreadyExistsError):
        persist_sample(tmp_path)

    assert (
        first["bundle_path"] / "source" / "source.csv"
    ).read_bytes() == stored_source


def test_different_versions_can_be_stored_immutably(tmp_path):
    first = persist_sample(tmp_path, version_number=1)
    second = persist_sample(tmp_path, version_number=2)

    assert first["bundle_path"] != second["bundle_path"]
    assert first["bundle_path"].is_dir()
    assert second["bundle_path"].is_dir()


def test_tampered_artifact_fails_integrity_verification(tmp_path):
    result = persist_sample(tmp_path)

    data_path = (
        result["bundle_path"] / "standardised" / "data.csv"
    )

    data_path.write_text(
        "period,sales\n2026-01,999999\n",
        encoding="utf-8",
    )

    with pytest.raises(StorageError, match="fingerprint"):
        verify_dataset_bundle(result["bundle_path"])


def test_successful_publication_leaves_no_staging_directory(tmp_path):
    result = persist_sample(tmp_path)

    parent = result["bundle_path"].parent

    leftovers = [
        path for path in parent.iterdir()
        if path.name.startswith(".staging-")
    ]

    assert leftovers == []


def test_non_json_metadata_is_rejected_before_storage(tmp_path):
    metadata = metadata_for()
    metadata["unsupported_object"] = object()

    with pytest.raises(StorageError, match="JSON-compatible"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            1,
            sample_dataframe(),
            SOURCE,
            metadata,
        )

    assert not (tmp_path / "catalogued").exists()


def test_version_number_must_be_positive_integer(tmp_path):
    with pytest.raises(ValueError, match="positive integer"):
        persist_dataset_version(
            tmp_path / "catalogued",
            "dataset-one",
            True,
            sample_dataframe(),
            SOURCE,
            metadata_for(),
        )


def test_bundle_artifact_path_cannot_escape_bundle(tmp_path):
    result = persist_sample(tmp_path)

    manifest_path = result["bundle_path"] / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    manifest["artifacts"]["source"]["path"] = "../../outside.csv"

    manifest_path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    with pytest.raises(StorageError, match="path"):
        verify_dataset_bundle(result["bundle_path"])
