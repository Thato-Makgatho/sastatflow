# SAStatFlow — Operations Guide

**Applies to:** Phase 8 persistent dataset architecture
**Verified runtime:** Python 3.12.10 and Streamlit 1.68.0
**Project root:** C:\Users\27662\Documents\SASTATFLOW

The historical filename PHASE7_OPERATIONS.md is retained to avoid
breaking existing document references. This guide includes the
Phase 8 persistence and recovery procedures.

---

## 1. Runtime and virtual environment

Use the project's virtual environment from the project root.

Python executable:

.\.venv\Scripts\python.exe

The application startup checks require Python 3.10 or newer.
The Phase 8 regression environment used Python 3.12.10.

## 2. Dependencies

Install application dependencies:

.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Install development dependencies:

.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

Check installed dependencies:

.\.venv\Scripts\python.exe -m pip check
## 3. Starting and stopping the application

Start Streamlit from the project root:

.\.venv\Scripts\python.exe -m streamlit run app.py

If the default port is occupied, use:

.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8504

Stop the application with Ctrl+C in the terminal running Streamlit.

Stop Streamlit before creating a backup or restoring catalogue data.

The --confirm-stopped flag records operator confirmation. It does not
automatically detect or terminate running Streamlit processes.

## 4. Uploads and import approval

The current upload limit is 50 MB. Keep
SASTATFLOW_MAX_UPLOAD_MB and Streamlit's server.maxUploadSize
setting aligned.

Supported formats:

- CSV
- XLSX
- XLSM

The import preview is not an approved persistent dataset.

The persistent workflow requires user approval before the source
file and standardised dataset are registered in the catalogue.

A dataset becomes active only after persistence and verification
succeed. A failed import must not replace the active dataset.
## 5. Persistent dataset locations

The catalogue database is created when an approved dataset is
registered:

database/sastatflow_catalogue.sqlite3

Managed dataset versions are stored under:

data/catalogued/<dataset_id>/v0001/

Each version contains:

- source/<original_filename>
- standardised/data.csv
- standardised/schema.json
- manifest.json

New versions are stored separately. Do not manually rename, edit,
replace or delete managed version folders or catalogue records.

The catalogue may be absent before the first approved import.
This is an expected initial state.

## 6. Browsing and historical recovery

Use the application catalogue interface to browse registered
datasets and their available versions.

Historical recovery verifies the stored bundle, reconstructs the
DataFrame and checks that the recovered object is valid before
changing the active session state.

If recovery fails, preserve the affected files. Do not manually
edit the catalogue or bundle. Investigate the integrity or
reconciliation report before attempting another recovery.
## 7. Storage integrity and reconciliation

The reconciliation implementation is read-only. It checks the
catalogue and managed storage for:

- Registered and verified bundles.
- Valid orphan bundles.
- Incomplete staging directories.
- Missing registered bundles.
- Invalid or corrupt bundles.
- Unexpected storage entries.

Valid orphan bundles are identified but are not automatically
registered or deleted.

Backup creation refuses unsafe reconciliation states.

Do not manually delete staging directories, alter manifests or
modify catalogue records to make a reconciliation report pass.
Preserve the affected files and investigate the reported condition.
## 8. Creating a backup

The backup utility is:

src/backup_restore.py

### 8.1 Backup scope

The utility backs up only:

- database/sastatflow_catalogue.sqlite3
- data/catalogued/

It does not back up the complete project, Python environment,
source code, logs or historical data outside managed storage.

### 8.2 Backup procedure

1. Stop Streamlit using Ctrl+C.
2. Choose a backup destination outside the project root.
3. Ensure the backup destination and project root are separate
   and are not nested inside one another.
4. Run the following command from the project root:

.\.venv\Scripts\python.exe -m src.backup_restore backup --project-root . --backup-root "C:\SAStatFlow_Backups" --confirm-stopped

Replace the example backup destination with your intended
external backup directory.

The command reports the published backup path, backup ID,
file count, verification status and reconciliation summary.

Keep the published backup directory intact. Do not manually
modify its payload or manifest.
## 9. Verifying a backup

Backup verification does not restore or modify the project.

Run:

.\.venv\Scripts\python.exe -m src.backup_restore verify --backup-path "C:\SAStatFlow_Backups\SASTATFLOW_Backup_<timestamp>_<id>"

Replace the example path with the exact backup directory
reported by the backup command.

A successful verification reports:

verified: true

Verification checks the manifest, payload inventory, file sizes,
SHA256 hashes, catalogue/storage consistency and managed bundle
integrity.

Do not restore a backup that fails verification.
## 10. Restoring a backup

### 10.1 Restore restrictions

Stop Streamlit before restoring.

The destination project directory must already exist.
Its catalogue database and managed storage paths must not exist.

The restoration utility refuses to overwrite existing managed data.
It restores the catalogue and managed dataset storage, not the
application source code or Python environment.

### 10.2 Restore procedure

1. Stop Streamlit.
2. Verify the backup successfully.
3. Prepare an existing, empty destination project directory.
4. Run:

.\.venv\Scripts\python.exe -m src.backup_restore restore --backup-path "C:\SAStatFlow_Backups\<backup_directory>" --destination-root "C:\SAStatFlow_Restore_Test" --confirm-stopped

Replace both example paths with the correct locations.

The command validates the restored catalogue and managed storage.
## 11. Recovery and failure handling

If a backup or restore operation fails:

- Preserve the original project and backup directory.
- Retain the command output and error message.
- Do not manually edit the manifest, catalogue or managed artifacts.
- Do not delete staging or interruption-marker paths before inspection.
- Do not repeatedly retry restoration into a possibly modified destination.

Ordinary restoration exceptions attempt to roll back paths installed
by that restoration attempt.

An abrupt process termination may leave an interruption marker.
Inspect the marker and destination before attempting another restore.

Always verify a backup before relying on it for recovery.
## 12. Environment settings

SASTATFLOW_MAX_UPLOAD_MB: maximum upload size; default 50.

SASTATFLOW_LOG_LEVEL: logging level; default INFO.

SASTATFLOW_LOG_DIR: log directory; default logs.

Restart the application after changing environment variables.

## 13. Logging and security

Logs use rotating file handling.

Do not log uploaded data, credentials or access tokens.

Keep secrets and private keys out of source control.

Keep user-imported catalogue databases and managed datasets
outside source control.

Store backups separately from the project directory and protect
them as potentially confidential data.
## 14. Quality checks

Run the complete project test suite:

.\.venv\Scripts\python.exe -m pytest -q

Check Python dependencies:

.\.venv\Scripts\python.exe -m pip check

The Phase 8 final regression on 9 December 2026 recorded:

- 173 tests passed.
- No broken Python requirements.
- Backup CLI stopped-application safeguard passed.
- Restore CLI stopped-application safeguard passed.
- Production catalogue isolation passed.
- Production managed-storage isolation passed.

Full regression transcript:

SASTATFLOW_BACKUPS/SASTATFLOW_Pre_Phase7_20261208_202105/Phase8_FinalRegression_20261209_090912_715.log

Focused backup/restore tests recorded 8 passed.

## 15. Operational qualification

The backup/restore implementation has passed isolated automated
tests, including round-trip recovery and dtype preservation.

The production catalogue and managed dataset storage were absent
during the final isolation check. No real production-data backup
or restore has therefore been performed.

A manual application walkthrough and controlled backup/restore
rehearsal using an isolated project copy remain necessary before
unconditional Phase 8 operational sign-off.
