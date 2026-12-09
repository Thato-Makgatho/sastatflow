"""Phase 8 read-only storage reconciliation and crash tests."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd

from src.catalogue.database import (
    connect_catalogue,
    default_catalogue_path,
)
from src.catalogue.import_workflow import (
    build_dataset_id,
    register_imported_dataset,
)
from src.catalogue.reconciliation import (
    build_storage_reconciliation_report,
)
from src.storage.filesystem import (
    default_storage_root,
    persist_dataset_version,
)

SOURCE = b"period,sales\n2026-01,100\n2026-02,125\n"


def dataframe():
    return pd.DataFrame({
        "period": ["2026-01", "2026-02"],
        "sales": [100, 125],
    })


def metadata():
    return {
        "filename": "retail.csv",
        "imported_at": "2026-12-09T00:00:00+02:00",
        "file_size_mb": round(len(SOURCE) / (1024 * 1024), 3),
        "sha256": hashlib.sha256(SOURCE).hexdigest(),
        "import_method": "CSV | UTF-8 | Comma",
        "column_adjustments": [],
    }


def register(root):
    return register_imported_dataset(
        project_root=root,
        dataset_name="Retail Trade",
        statistical_domain="Economic statistics",
        dataframe=dataframe(),
        source_bytes=SOURCE,
        metadata=metadata(),
    )


def create_orphan(root, dataset_id="orphan-dataset"):
    return persist_dataset_version(
        storage_root=default_storage_root(root),
        dataset_id=dataset_id,
        version_number=1,
        dataframe=dataframe(),
        source_bytes=SOURCE,
        metadata=metadata(),
    )


def file_snapshot(root):
    snapshot = {}

    if not root.exists():
        return snapshot

    for path in sorted(root.rglob("*")):
        if path.is_file():
            snapshot[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()

    return snapshot


def test_registered_bundle_is_reported_as_verified(tmp_path):
    register(tmp_path)

    report = build_storage_reconciliation_report(tmp_path)

    assert report["dry_run"] is True
    assert report["mutations_performed"] is False
    assert report["summary"]["registered_and_verified"] == 1
    assert report["finding_count"] == 1


def test_valid_orphan_bundle_is_detected(tmp_path):
    register(tmp_path)
    orphan = create_orphan(tmp_path)

    report = build_storage_reconciliation_report(tmp_path)

    assert report["summary"]["valid_orphan_bundle"] == 1

    finding = next(
        item for item in report["findings"]
        if item["classification"] == "valid_orphan_bundle"
    )

    assert Path(finding["path"]) == orphan["bundle_path"]


def test_incomplete_staging_directory_is_detected(tmp_path):
    register(tmp_path)

    staging = (
        default_storage_root(tmp_path)
        / "unfinished-dataset"
        / ".staging-interrupted"
    )

    staging.mkdir(parents=True)

    report = build_storage_reconciliation_report(tmp_path)

    assert report["summary"]["incomplete_staging_directory"] == 1


def test_missing_registered_bundle_is_detected(tmp_path):
    import shutil

    registered = register(tmp_path)
    shutil.rmtree(registered["bundle_path"])

    report = build_storage_reconciliation_report(tmp_path)

    assert report["summary"]["missing_registered_bundle"] == 1


def test_corrupted_registered_bundle_is_detected(tmp_path):
    registered = register(tmp_path)

    data_path = (
        registered["bundle_path"]
        / "standardised"
        / "data.csv"
    )

    data_path.write_bytes(b"tampered data")

    report = build_storage_reconciliation_report(tmp_path)

    assert report["summary"]["invalid_or_corrupt_bundle"] == 1


def test_orphan_is_detected_without_creating_a_catalogue(tmp_path):
    orphan = create_orphan(tmp_path)

    report = build_storage_reconciliation_report(tmp_path)

    assert report["catalogue_exists"] is False
    assert report["summary"]["valid_orphan_bundle"] == 1
    assert not default_catalogue_path(tmp_path).exists()
    assert orphan["bundle_path"].is_dir()


def test_reconciliation_does_not_modify_storage_or_catalogue(tmp_path):
    register(tmp_path)
    create_orphan(tmp_path)

    before = file_snapshot(tmp_path)

    report = build_storage_reconciliation_report(tmp_path)

    after = file_snapshot(tmp_path)

    assert before == after
    assert report["mutations_performed"] is False


def test_actual_process_termination_leaves_detectable_orphan(tmp_path):
    """Force process termination after bundle publication and before SQLite commit."""

    child_script = r'''
import hashlib
import os
from pathlib import Path
import sys
import pandas as pd

import src.catalogue.service as service

project_root = Path(sys.argv[1])
original_persist = service.persist_dataset_version

def persist_then_terminate(*args, **kwargs):
    original_persist(*args, **kwargs)
    os._exit(73)

service.persist_dataset_version = persist_then_terminate

from src.catalogue.import_workflow import register_imported_dataset

dataframe = pd.DataFrame({
    "period": ["2026-01", "2026-02"],
    "sales": [100, 125],
})

source = b"period,sales\n2026-01,100\n2026-02,125\n"

metadata = {
    "filename": "retail.csv",
    "imported_at": "2026-12-09T00:00:00+02:00",
    "file_size_mb": round(len(source) / (1024 * 1024), 3),
    "sha256": hashlib.sha256(source).hexdigest(),
    "import_method": "CSV | UTF-8 | Comma",
    "column_adjustments": [],
}

register_imported_dataset(
    project_root=project_root,
    dataset_name="Crash Simulation",
    statistical_domain="Statistical testing",
    dataframe=dataframe,
    source_bytes=source,
    metadata=metadata,
)
'''

    environment = os.environ.copy()
    project_root = str(Path.cwd())

    existing = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = (
        project_root if not existing
        else project_root + os.pathsep + existing
    )

    process = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-c",
            child_script,
            str(tmp_path),
        ],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=45,
    )

    assert process.returncode == 73, (
        "Injected process termination did not occur. "
        f"Return code={process.returncode}; stderr={process.stderr}"
    )

    database_path = default_catalogue_path(tmp_path)
    assert database_path.is_file()

    connection = connect_catalogue(database_path)

    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM datasets"
        ).fetchone()[0] == 0

        assert connection.execute(
            "SELECT COUNT(*) FROM dataset_versions"
        ).fetchone()[0] == 0

    finally:
        connection.close()

    report = build_storage_reconciliation_report(tmp_path)

    assert report["summary"]["valid_orphan_bundle"] == 1
    assert report["summary"]["registered_and_verified"] == 0

    finding = next(
        item for item in report["findings"]
        if item["classification"] == "valid_orphan_bundle"
    )

    assert finding["dataset_id"] == build_dataset_id("Crash Simulation")