
"""Persist approved statistical imports before activating them in Streamlit."""

from __future__ import annotations

from pathlib import Path
from collections.abc import MutableMapping, Mapping
from typing import Any

import pandas as pd

from src.catalogue.database import (
    connect_catalogue,
    default_catalogue_path,
)
from src.catalogue.import_workflow import (
    load_catalogued_dataset,
    register_imported_dataset,
)
from src.catalogue.service import list_dataset_versions
from src.storage.filesystem import StorageError
from src.data_import_engine import (
    activate_dataset,
    build_dataset_metadata,
)


def persist_and_activate_dataset(
    session_state: MutableMapping,
    project_root: str | Path,
    dataframe: pd.DataFrame,
    filename: str,
    file_bytes: bytes,
    import_method: str,
    adjustments: list[str],
    additional_metadata: Mapping[str, Any],
    dataset_name: str,
    statistical_domain: str,
    application_version: str = "0.2.0",
) -> dict:
    """
    Persist an approved dataset before changing the active session state.

    All basic activation preconditions are checked before catalogue
    registration. The session state is updated only after the source
    file, standardised data, schema, manifest and catalogue version
    have been successfully persisted and verified.
    """

    if not isinstance(session_state, MutableMapping):
        raise TypeError("Session state must support mapping updates.")

    if not isinstance(dataframe, pd.DataFrame):
        raise TypeError("The imported dataset must be a pandas DataFrame.")

    if dataframe.empty or len(dataframe.columns) == 0:
        raise ValueError("Cannot register an empty dataset.")

    if dataframe.columns.duplicated().any():
        raise ValueError("Dataset columns must have unique labels.")

    metadata = build_dataset_metadata(
        filename=filename,
        file_bytes=file_bytes,
        import_method=import_method,
        adjustments=adjustments,
        additional_metadata=dict(additional_metadata),
    )

    registration = register_imported_dataset(
        project_root=project_root,
        dataset_name=dataset_name,
        statistical_domain=statistical_domain,
        dataframe=dataframe,
        source_bytes=file_bytes,
        metadata=metadata,
        application_version=application_version,
    )

    activated_metadata = dict(metadata)

    activated_metadata.update(
        {
            "dataset_name": registration["dataset_name"],
            "statistical_domain": registration["statistical_domain"],
            "dataset_id": registration["dataset_id"],
            "version_id": registration["version_id"],
            "version_number": registration["version_number"],
            "storage_bundle_path": str(registration["bundle_path"]),
            "catalogue_status": "ready",
            "storage_verified": bool(
                registration["verification"]["verified"]
            ),
        }
    )

    # This is deliberately the final operation. A registration or
    # verification failure cannot replace the currently active dataset.
    activate_dataset(
        session_state=session_state,
        dataframe=dataframe,
        metadata=activated_metadata,
    )

    return registration


def list_catalogued_dataset_versions(
    project_root: str | Path,
    dataset_id: str,
) -> list[dict]:
    """
    List versions for one registered dataset.

    This function never initialises a missing production catalogue.
    """

    root = Path(project_root).expanduser().resolve()
    database_path = default_catalogue_path(root)

    if not database_path.is_file():
        return []

    connection = connect_catalogue(database_path)

    try:
        return list_dataset_versions(connection, dataset_id)
    finally:
        connection.close()


def load_and_activate_catalogued_dataset(
    session_state: MutableMapping,
    project_root: str | Path,
    dataset_id: str,
    version_id: str | None = None,
) -> dict:
    """
    Verify and recover a catalogue dataset before activating it.

    Session state is changed only after the complete bundle has passed
    integrity verification and the loader has reconstructed the data.
    """

    if not isinstance(session_state, MutableMapping):
        raise TypeError("Session state must support mapping updates.")

    loaded = load_catalogued_dataset(
        project_root=project_root,
        dataset_id=dataset_id,
        version_id=version_id,
    )

    verification = loaded.get("verification")

    if not isinstance(verification, dict) or (
        verification.get("verified") is not True
    ):
        raise StorageError(
            "Dataset recovery cannot proceed without successful verification."
        )

    dataframe = loaded.get("dataframe")
    metadata = loaded.get("metadata")

    if not isinstance(dataframe, pd.DataFrame):
        raise StorageError(
            "Recovered dataset is not a valid pandas DataFrame."
        )

    if not isinstance(metadata, dict):
        raise StorageError("Recovered dataset metadata is invalid.")

    if dataframe.empty or len(dataframe.columns) == 0:
        raise StorageError("Recovered dataset contains no usable data.")

    if dataframe.columns.duplicated().any():
        raise StorageError(
            "Recovered dataset contains duplicate column labels."
        )

    # This remains the final state-changing operation. Any failure above
    # leaves the previous dataset and its analysis state untouched.
    activate_dataset(
        session_state=session_state,
        dataframe=dataframe,
        metadata=metadata,
    )

    return loaded
