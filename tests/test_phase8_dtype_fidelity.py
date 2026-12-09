
"""Regression tests for Phase 8 pandas dtype and value fidelity."""

import hashlib
import json

import pandas as pd
import pytest

from src.catalogue.import_workflow import (
    load_catalogued_dataset,
    register_imported_dataset,
)
from src.storage.filesystem import (
    StorageError,
    build_schema_document,
)


def register_dataframe(root, dataframe):
    source = dataframe.to_csv(
        index=False,
        lineterminator="\n",
    ).encode("utf-8")

    metadata = {
        "filename": "dtype_test.csv",
        "imported_at": "2026-12-09T00:00:00+02:00",
        "file_size_mb": round(len(source) / (1024 * 1024), 3),
        "sha256": hashlib.sha256(source).hexdigest(),
        "import_method": "CSV | UTF-8 | Comma",
        "column_adjustments": [],
    }

    return register_imported_dataset(
        project_root=root,
        dataset_name="Dtype Fidelity Test",
        statistical_domain="Statistical testing",
        dataframe=dataframe,
        source_bytes=source,
        metadata=metadata,
    )


def fidelity_dataframe():
    return pd.DataFrame({
        "period": pd.Series(
            pd.to_datetime([
                "2026-01-01",
                "2026-02-01",
                "2026-03-01",
            ])
        ),
        "sales_count": pd.Series(
            [100, 125, 150],
            dtype="int64",
        ),
        "sales_amount": pd.Series(
            [1000.25, 1200.50, 1350.75],
            dtype="float64",
        ),
        "active": pd.Series(
            [True, False, True],
            dtype="bool",
        ),
        "nullable_count": pd.Series(
            [1, pd.NA, 3],
            dtype="Int64",
        ),
        "nullable_flag": pd.Series(
            [True, pd.NA, False],
            dtype="boolean",
        ),
        "label": pd.Series(
            ["001", "", "NA"],
            dtype="string",
        ),
        "category": pd.Series(
            pd.Categorical(
                ["low", "medium", "high"],
                categories=["low", "medium", "high"],
                ordered=True,
            )
        ),
        "identifier": pd.Series(
            ["0001", "0002", "0003"],
            dtype=object,
        ),
        "timestamp_utc": pd.Series(
            pd.date_range(
                "2026-01-01",
                periods=3,
                freq="D",
                tz="UTC",
            )
        ),
    })


def test_schema_records_dtype_restoration_metadata():
    dataframe = fidelity_dataframe()
    schema = build_schema_document(dataframe)

    assert schema["dtype_restoration_version"] == 1
    assert schema["missing_value_marker"]
    assert len(schema["columns"]) == len(dataframe.columns)

    category = next(
        item for item in schema["columns"]
        if item["name"] == "category"
    )

    assert category["restoration"]["kind"] == "category"
    assert category["restoration"]["ordered"] is True
    assert [
        item["value"]
        for item in category["restoration"]["categories"]
    ] == ["low", "medium", "high"]


def test_round_trip_preserves_supported_dtypes_and_values(tmp_path):
    original = fidelity_dataframe()
    registered = register_dataframe(tmp_path, original)

    result = load_catalogued_dataset(
        tmp_path,
        registered["dataset_id"],
        registered["version_id"],
    )

    restored = result["dataframe"]

    assert result["verification"]["verified"] is True

    pd.testing.assert_frame_equal(
        original,
        restored,
        check_dtype=True,
        check_exact=True,
    )

    assert restored["category"].cat.ordered is True
    assert restored["category"].cat.categories.tolist() == [
        "low",
        "medium",
        "high",
    ]

    assert restored["label"].tolist() == ["001", "", "NA"]
    assert restored["identifier"].tolist() == ["0001", "0002", "0003"]


def test_object_string_missing_values_and_empty_strings_are_distinct(tmp_path):
    dataframe = pd.DataFrame({
        "code": pd.Series(
            ["A", None, "", "NULL"],
            dtype=object,
        ),
    })

    registered = register_dataframe(tmp_path, dataframe)

    result = load_catalogued_dataset(
        tmp_path,
        registered["dataset_id"],
        registered["version_id"],
    )

    restored = result["dataframe"]["code"]

    assert restored.dtype == object
    assert restored.iloc[0] == "A"
    assert pd.isna(restored.iloc[1])
    assert restored.iloc[2] == ""
    assert restored.iloc[3] == "NULL"
    assert restored.isna().tolist() == [False, True, False, False]


def test_ambiguous_mixed_object_column_is_rejected():
    dataframe = pd.DataFrame({
        "mixed": pd.Series([123, "text"], dtype=object),
    })

    with pytest.raises(StorageError, match="Mixed scalar types"):
        build_schema_document(dataframe)


def test_legacy_version_one_bundle_remains_readable(tmp_path):
    original = pd.DataFrame({
        "period": ["2026-01", "2026-02"],
        "sales": [100, 125],
    })

    registered = register_dataframe(tmp_path, original)
    bundle = registered["bundle_path"]

    schema_path = bundle / "standardised" / "schema.json"
    data_path = bundle / "standardised" / "data.csv"
    manifest_path = bundle / "manifest.json"

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema.pop("dtype_restoration_version", None)
    schema.pop("missing_value_marker", None)

    for column in schema["columns"]:
        column.pop("restoration", None)

    schema_bytes = json.dumps(
        schema,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        indent=2,
    ).encode("utf-8")

    data_bytes = original.to_csv(
        index=False,
        lineterminator="\n",
        na_rep="",
    ).encode("utf-8")

    schema_path.write_bytes(schema_bytes)
    data_path.write_bytes(data_bytes)

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    for name, content in [
        ("schema", schema_bytes),
        ("standardised", data_bytes),
    ]:
        manifest["artifacts"][name]["sha256"] = hashlib.sha256(
            content
        ).hexdigest()
        manifest["artifacts"][name]["size_bytes"] = len(content)

    manifest_path.write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            indent=2,
        ),
        encoding="utf-8",
    )

    restored = load_catalogued_dataset(
        tmp_path,
        registered["dataset_id"],
        registered["version_id"],
    )

    assert restored["verification"]["verified"] is True
    assert restored["dataframe"]["period"].tolist() == [
        "2026-01",
        "2026-02",
    ]
    assert restored["dataframe"]["sales"].tolist() == [100, 125]
