# SAStatFlow — Phase 8 Statistical Data Architecture

**Status:** Implemented — automated technical acceptance passed
**Phase:** 8 — Statistical Data Architecture
**Implementation and verification date:** 9 December 2026
**Final automated regression:** 173 tests passed
**Operational release:** Conditional pending manual walkthrough and controlled backup/restore rehearsal

---

## 1. Purpose

Phase 8 establishes persistent, traceable and recoverable statistical
dataset management for SAStatFlow.

It extends the existing ingestion, validation, analysis and reporting
application with a persistent SQLite dataset catalogue, managed
filesystem storage, immutable dataset versions, verified recovery,
storage reconciliation and managed-data backup/restore.
The architecture is local-first. SQLite and filesystem storage are
the implemented initial technologies. Institutional databases,
object storage, enterprise access control and cloud infrastructure
remain outside this phase.

## 2. Implemented architecture

The implementation separates catalogue operations, filesystem
persistence, import coordination and Streamlit session activation.

| Component | Responsibility |
|---|---|
| `src/catalogue/database.py` | SQLite connections and schema initialisation |
| `src/catalogue/service.py` | Transactional dataset-version registration |
| `src/catalogue/import_workflow.py` | Import registration and verified dataset loading |
| `src/catalogue/reconciliation.py` | Read-only catalogue and storage reconciliation |
| `src/storage/filesystem.py` | Dataset persistence, verification and reconstruction |
| `src/ingestion/persistent_import.py` | Persistent import and historical recovery |
| `src/backup_restore.py` | Backup, verification and restoration |
| `app.py` | Streamlit integration and catalogue interface |

SQLite uses Python's standard-library `sqlite3` module. The
standardised dataset representation is UTF-8 CSV accompanied by
JSON schema metadata used to reconstruct supported pandas types.

### 2.1 Managed storage locations

Default catalogue database:

`database/sastatflow_catalogue.sqlite3`

Managed dataset storage root:

`data/catalogued/`
The managed storage structure is:

data/catalogued/<dataset_id>/v0001/source/
data/catalogued/<dataset_id>/v0001/standardised/
data/catalogued/<dataset_id>/v0001/manifest.json

The source directory preserves the original uploaded file.
The standardised directory contains data.csv and schema.json.

Versions are stored separately using sequential version directories.
An approved new version does not overwrite an existing version.

The production catalogue is created lazily when an approved dataset
is registered. Previewing an import and performing read-only version
lookups do not require initialising a missing production catalogue.

Historical raw, processed, synthetic and reporting directories
remain separate from managed catalogue storage.
## 3. Catalogue schema

The implemented SQLite catalogue contains these tables:

- `catalogue_meta`
- `datasets`
- `dataset_versions`
- `validation_runs`
- `transformation_runs`
- `transformation_run_inputs`
- `transformation_run_outputs`
- `artifact_registry`

The catalogue separates logical datasets from their individual
versions. It also provides records for validation activity,
transformation inputs and outputs, and managed artifact references.

Statistical observations are stored as filesystem artifacts rather
than as the primary contents of SQLite.

## 4. Dataset persistence and versioning

The managed version bundle preserves:

- The original uploaded source bytes.
- The standardised CSV representation.
- JSON schema metadata.
- A manifest containing artifact and integrity information.

The source SHA256 fingerprint is used for integrity and provenance.
It is not, by itself, the logical dataset identity.

Approved dataset versions are stored separately and are not normally
overwritten by later imports.
## 5. Persistent import lifecycle

The persistent import workflow follows this sequence:

1. Upload and inspect the source file.
2. Prepare an import preview.
3. Obtain user approval.
4. Preserve the original source bytes.
5. Generate the standardised representation and schema metadata.
6. Persist and verify the dataset bundle.
7. Register the dataset version and artifact records.
8. Update the dataset's current-version reference.
9. Activate the verified DataFrame in Streamlit session state.

A preview is not an approved persistent dataset.

Activation is deliberately the final state-changing operation.
A registration or verification failure must not replace the currently
active dataset.

Historical recovery follows the same safety principle. The stored
bundle is verified and reconstructed before the recovered DataFrame
is activated.
## 6. Transaction and crash-recovery behaviour

Dataset registration coordinates a SQLite transaction with
filesystem persistence.

The implemented sequence is:

1. Begin a SQLite write transaction.
2. Prepare the dataset bundle in a temporary `.staging-<uuid>` directory.
3. Preserve the original source bytes.
4. Write the standardised CSV, schema and manifest.
5. Verify the staged bundle and its artifacts.
6. Atomically rename the staging directory to its final version path.
7. Register the version and artifact records in SQLite.
8. Update the current-version reference.
9. Commit the SQLite transaction.

Ordinary exceptions trigger transaction rollback and removal of
the newly published bundle where possible.

Filesystem publication and SQLite commit are separate operations.
An abrupt process termination after filesystem publication but
before database commit can leave a valid orphan bundle. Reconciliation
detects this state rather than silently registering or deleting it.
## 7. Data-type fidelity

Schema metadata supports reconstruction of the pandas data types
handled by the implementation.

The tested fidelity handling includes:

- Nullable integer types.
- Nullable boolean types.
- String values, including identifiers with leading zeros.
- Category data and category ordering.
- Missing-value handling without silently coercing supported types.

Ambiguous mixed-type object columns that cannot be safely restored
are rejected rather than silently coerced.

Legacy version-1 bundles without the newer dtype metadata continue
to use the legacy loading path.

## 8. Integrity and reconciliation

The reconciliation implementation is read-only.

Its checks include SQLite integrity and foreign-key checks,
catalogue relationships, bundle structure, manifest and artifact
agreement, hashes, file sizes, schema consistency and storage paths.

The report distinguishes these states:

- `registered_and_verified`
- `valid_orphan_bundle`
- `incomplete_staging_directory`
- `missing_registered_bundle`
- `invalid_or_corrupt_bundle`
- `unexpected_storage_entry`

Valid orphan bundles are identified and preserved. Reconciliation
does not silently adopt, register or delete them.

Backup creation refuses unsafe reconciliation states, preventing
known inconsistent managed data from being packaged as a verified
backup.
## 9. Backup and restore

The utility is implemented in:

`src/backup_restore.py`

Its backup scope is limited to:

- `database/sastatflow_catalogue.sqlite3`
- `data/catalogued/`

A backup contains a payload and a manifest with the inventory,
file sizes and SHA256 hashes. SQLite is copied using its backup API.
The completed backup is verified before publication.

Verification checks the payload inventory, file sizes, hashes,
catalogue/storage consistency and managed bundle integrity.

Restoration verifies the backup before copying, requires an existing
destination project directory, and refuses to overwrite an existing
catalogue or managed storage directory.

The utility stages and validates the restoration before installation.
It verifies the installed state and uses an interruption marker to
identify an incomplete restore.

The application must be stopped before backup creation or restoration.
The `--confirm-stopped` flag is an operator confirmation; it does not
automatically detect running processes.

### 9.1 Backup limitations

This is a managed-data backup, not a complete project or computer
backup. It excludes source code, tests, the virtual environment,
logs, environment settings and historical raw, processed, synthetic
or reporting directories outside the managed catalogue.

Those assets need separate backup arrangements.

Automated backup/restore tests used isolated temporary project
directories. No production catalogue or managed storage directory
was present during the final isolation check. A real production-data
backup and restore have therefore not been performed.
## 10. Streamlit integration

The Streamlit application integrates persistent imports, catalogue
browsing and historical recovery with the existing application.

Session state continues to hold the currently active DataFrame and
metadata for analysis. The persistent catalogue and managed bundle
provide the durable dataset record.

The application updates the active session only after persistence,
verification and DataFrame reconstruction have succeeded.

The full automated regression includes the project's Streamlit
integration tests. A separate manual browser walkthrough remains
to be recorded.

## 11. Security and repository hygiene

- Keep user-imported catalogue databases and managed data out of
  source control.
- Do not commit confidential or unauthorised source files.
- Keep credentials, secrets and access tokens out of source code.
- Do not log uploaded source contents or credentials.
- Keep automated fixtures in isolated test directories.
- Store backups separately from the project root.
- Do not manually edit managed bundles or catalogue records.
- Do not restore over existing managed catalogue paths.
- Stop the application before backup creation or restoration.

## 12. Compatibility and migration

Existing historical raw, processed, synthetic and reporting datasets
were not moved or overwritten by the Phase 8 implementation.

The catalogue manages newly approved imports. Migration of selected
historical datasets requires a separate tested and documented process.

Existing application functionality remains subject to the complete
project regression suite.
## 13. Scope boundaries

Phase 8 establishes local persistent dataset management, versioning,
integrity verification, recovery, reconciliation and managed-data
backup/restore.

It does not establish:

- Institutional authentication.
- Enterprise multi-user authorisation.
- Cloud object-storage infrastructure.
- Distributed database infrastructure.
- Institutional disaster-recovery services.
- Integration with Statistics South Africa systems.
- Full-project or full-computer backup.

These capabilities require separate design and acceptance criteria.

## 14. Verification evidence

The following automated checks were recorded on 9 December 2026:

| Check | Result |
|---|---|
| Focused backup/restore tests | 8 passed |
| Complete project regression | 173 passed |
| Full regression duration | 423.87 seconds |
| Dependency check | No broken requirements |
| Backup CLI stopped-application safeguard | Passed |
| Restore CLI stopped-application safeguard | Passed |
| Production catalogue isolation | Passed; catalogue absent |
| Production managed-storage isolation | Passed; storage absent |

The focused backup/restore tests completed with 8 passed in
455.08 seconds.

Full regression transcript:

`SASTATFLOW_BACKUPS/SASTATFLOW_Pre_Phase7_20261208_202105/Phase8_FinalRegression_20261209_090912_715.log`

Backup/restore implementation recovery record:

`SASTATFLOW_BACKUPS/SASTATFLOW_Pre_Phase7_20261208_202105/Phase8_BackupRestore_Build_20261209_085743_088/RECOVERY_NOTE.json`

## 15. Acceptance position

The core Phase 8 architecture, persistence, integrity, reconciliation,
backup/restore implementation and automated regression gates have
passed their recorded tests.

Automated technical acceptance has passed against the evidence above.

Operational sign-off remains conditional on a manual application
walkthrough and a controlled backup/restore rehearsal using an
isolated project copy. No claim is made that a real production-data
backup or restore has already been completed.

---

**Architecture status:** Implemented
**Automated technical acceptance:** Passed
**Operational release sign-off:** Pending the remaining walkthrough