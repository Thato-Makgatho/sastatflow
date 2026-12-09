
"""Persistent statistical dataset catalogue."""

from .database import (
    SCHEMA_VERSION,
    CatalogueError,
    CatalogueSchemaError,
    connect_catalogue,
    default_catalogue_path,
    initialize_catalogue,
)
from .import_workflow import (
    STATISTICAL_DOMAINS,
    build_dataset_id,
    find_dataset_record,
    normalise_dataset_name,
    register_imported_dataset,
    list_catalogued_datasets,
    load_catalogued_dataset,
)
from .service import (
    get_dataset,
    list_dataset_versions,
    register_dataset_version,
)

__all__ = [
    "SCHEMA_VERSION",
    "CatalogueError",
    "CatalogueSchemaError",
    "connect_catalogue",
    "default_catalogue_path",
    "initialize_catalogue",
    "get_dataset",
    "list_dataset_versions",
    "register_dataset_version",
    "STATISTICAL_DOMAINS",
    "build_dataset_id",
    "find_dataset_record",
    "normalise_dataset_name",
    "register_imported_dataset",
    "list_catalogued_datasets",
    "load_catalogued_dataset",
]
