
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import uuid

import numpy as np
import pandas as pd
import plotly.express as px
from src.data_import_engine import (
    build_import_signature,
    inspect_import_dataframe,
    normalise_column_names as _engine_normalise_column_names,
    read_csv_data as _engine_read_csv_data,
    read_excel_data as _engine_read_excel_data,
)
from src.distributive_trade_analysis import (
    build_grouped_summary,
    build_measure_profile,
    classify_measure,
    get_group_candidates,
    get_measure_candidates,
)
import streamlit as st

from src.app_config import load_settings
from src.logging_config import configure_logging
from src.startup import validate_runtime
from src.ingestion.upload_validation import validate_upload_metadata
from src.ingestion.persistent_import import (
    load_and_activate_catalogued_dataset,
    list_catalogued_dataset_versions,
    persist_and_activate_dataset,
)
from src.catalogue.import_workflow import (
    STATISTICAL_DOMAINS,
    list_catalogued_datasets,
)
from src.catalogue.database import CatalogueError
from src.storage.filesystem import StorageError

from src.retail_trade_intelligence import render_retail_trade_intelligence
from src.ui.theme import apply_global_styles
from src.ui.components import render_page_header, render_section_heading, render_metric_row, render_module_card
from src.validation.quality_engine import (
    build_missing_value_mask,
    build_column_profile,
    build_quality_report,
)
from src.validation.retail_trade_rules import (
    is_retail_trade_derived_dataset,
    build_retail_trade_expected_missing_mask,
)
from src.validation.retail_trade_diagnostics import (
    build_retail_trade_iqr_report,
)


# ============================================================
# PHASE 7 — APPLICATION CONFIGURATION AND STARTUP
# ============================================================

SETTINGS = load_settings()
LOGGER = configure_logging(SETTINGS)
RUNTIME_DIAGNOSTICS = validate_runtime(SETTINGS)

LOGGER.debug(
    "SAStatFlow runtime initialised: %s",
    RUNTIME_DIAGNOSTICS,
)


# ============================================================
# SAStatFlow
# Statistical Data Management and Production Prototype
# Version: 0.2.0
# ============================================================

APP_VERSION = "0.2.0"
MAX_FILE_SIZE_MB = SETTINGS.max_upload_size_mb

PAGE_NAMES = [
    "Dashboard",
    "Data Import",
    "Data Quality",
    "Distributive Trade",
    "Retail Trade Intelligence",
    "Business Register",
    "Classification",
    "Statistical Reporting",
]

st.set_page_config(
    page_title="SAStatFlow",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

apply_global_styles()


# ============================================================
# 1. SESSION STATE
# ============================================================

def initialise_session_state() -> None:
    """Create application state variables when necessary."""

    defaults = {
        "dataset": None,
        "dataset_metadata": None,
        "quality_result": None,
        "validation_runs": 0,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


initialise_session_state()


# ============================================================
# 2. GENERAL UTILITIES
# ============================================================

def get_current_dataset() -> pd.DataFrame | None:
    return st.session_state.get("dataset")


def get_current_metadata() -> dict | None:
    return st.session_state.get("dataset_metadata")


def create_safe_filename(filename: str) -> str:
    stem = Path(filename).stem
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem)
    return safe_stem or "dataset"


def normalise_column_names(
    dataframe: pd.DataFrame,
) -> tuple[pd.DataFrame, list[str]]:
    """Delegate column-heading normalisation to the import engine."""
    return _engine_normalise_column_names(dataframe)



# ============================================================
# 3. DATA INGESTION
# ============================================================

def read_csv_data(
    file_bytes: bytes,
    delimiter: str,
    encoding_option: str,
    header_row: int,
) -> tuple[pd.DataFrame, str]:
    """Delegate CSV parsing to the reusable import engine."""
    return _engine_read_csv_data(
        file_bytes=file_bytes,
        delimiter=delimiter,
        encoding_option=encoding_option,
        header_row=header_row,
    )



def read_excel_data(
    file_bytes: bytes,
    sheet_name: str,
    header_row: int,
) -> pd.DataFrame:
    """Delegate Excel parsing to the reusable import engine."""
    return _engine_read_excel_data(
        file_bytes=file_bytes,
        sheet_name=sheet_name,
        header_row=header_row,
    )



def import_dataset(
    dataframe: pd.DataFrame,
    filename: str,
    file_bytes: bytes,
    import_method: str,
    adjustments: list[str],
    additional_metadata: dict,
    dataset_name: str,
    statistical_domain: str,
) -> dict:
    """
    Persist and verify an approved dataset before activating it.

    A failed catalogue or storage operation leaves the current
    active dataset unchanged.
    """

    registration = persist_and_activate_dataset(
        session_state=st.session_state,
        project_root=Path(__file__).resolve().parent,
        dataframe=dataframe,
        filename=filename,
        file_bytes=file_bytes,
        import_method=import_method,
        adjustments=adjustments,
        additional_metadata=additional_metadata,
        dataset_name=dataset_name,
        statistical_domain=statistical_domain,
        application_version=APP_VERSION,
    )

    LOGGER.info(
        "Dataset persisted and activated | dataset_id=%s | "
        "version_id=%s | version=%d | records=%d | variables=%d",
        registration["dataset_id"],
        registration["version_id"],
        registration["version_number"],
        len(dataframe),
        len(dataframe.columns),
    )

    return registration




# ============================================================
# 4. DATA QUALITY ENGINE
# ============================================================







# ============================================================
# 5. DASHBOARD
# ============================================================

def render_dashboard() -> None:
    """Render the redesigned SAStatFlow platform dashboard."""

    dataframe = get_current_dataset()
    metadata = get_current_metadata() or {}
    quality_result = st.session_state.get("quality_result")

    render_page_header(
        "SAStatFlow",
        "South African Statistical Production & Data Quality Platform",
        eyebrow="Statistical intelligence workspace",
    )

    # --------------------------------------------------------
    # INTRODUCTORY PANEL
    # --------------------------------------------------------

    with st.container(border=True):

        intro_col, release_col = st.columns([3, 1])

        with intro_col:
            st.markdown("### From statistical data to insight")

            st.write(
                "Import datasets, assess structural quality, "
                "explore statistical indicators and generate "
                "analytical outputs in one workspace."
            )

        with release_col:
            st.metric(
                "Platform version",
                APP_VERSION,
            )

    # --------------------------------------------------------
    # LIVE SYSTEM INDICATORS
    # --------------------------------------------------------

    render_section_heading(
        "System overview",
        "Current dataset and application activity.",
    )

    if dataframe is None:
        record_count = 0
        variable_count = 0
    else:
        record_count = len(dataframe)
        variable_count = len(dataframe.columns)

    validation_runs = st.session_state.get("validation_runs", 0)

    if quality_result is None:
        validation_alerts = "Not run"
    elif isinstance(quality_result, dict):
        validation_alerts = str(
            quality_result.get("warning_count", "Completed")
        )
    else:
        validation_alerts = "Completed"

    render_metric_row([
        {
            "label": "Records loaded",
            "value": f"{record_count:,}",
            "help": "Number of rows in the currently active dataset.",
        },
        {
            "label": "Variables",
            "value": f"{variable_count:,}",
            "help": "Number of columns in the currently active dataset.",
        },
        {
            "label": "Validation runs",
            "value": f"{validation_runs:,}",
            "help": "Structural validation executions in this session.",
        },
        {
            "label": "Checks requiring attention",
            "value": validation_alerts,
            "help": "Warnings reported by the latest validation.",
        },
    ])

    st.divider()

    # --------------------------------------------------------
    # ACTIVE DATASET
    # --------------------------------------------------------

    render_section_heading(
        "Active dataset",
        "Information about the currently imported statistical file.",
    )

    if dataframe is None:

        st.info(
            "No dataset is currently loaded. "
            "Open Data Import to begin."
        )

    else:

        with st.container(border=True):

            st.markdown(
                f"**{metadata.get('filename', 'Imported dataset')}**"
            )

            detail_columns = st.columns(3)

            detail_columns[0].caption("Records")
            detail_columns[0].write(f"{len(dataframe):,}")

            detail_columns[1].caption("Variables")
            detail_columns[1].write(f"{len(dataframe.columns):,}")

            detail_columns[2].caption("Import method")
            detail_columns[2].write(
                metadata.get("import_method", "Not recorded")
            )

            imported_at = metadata.get("imported_at")

            if imported_at:
                st.caption(f"Imported: {imported_at}")

            file_size = metadata.get("file_size_mb")

            if file_size is not None:
                st.caption(f"File size: {file_size:.3f} MB")

            fingerprint = metadata.get("sha256")

            if fingerprint:
                with st.expander("Dataset integrity fingerprint"):
                    st.code(fingerprint, language="text")

            if quality_result is None:
                st.caption(
                    "Structural quality validation has not been run "
                    "for the current session."
                )
            else:
                st.caption(
                    "A structural validation result is available "
                    "for this session."
                )

    st.divider()

    # --------------------------------------------------------
    # FEATURED ANALYTICAL WORKSPACE
    # --------------------------------------------------------

    render_section_heading(
        "Featured analytical workspace",
        "An independent statistical analysis project using Stats SA data.",
    )

    with st.container(border=True):

        featured_left, featured_right = st.columns([3, 1])

        with featured_left:
            st.markdown("### Retail Trade Intelligence")

            st.write(
                "Explore South African retail trade sales, "
                "historical sector performance, real-sales growth, "
                "robustness analysis and COVID-period observations."
            )

            st.caption(
                "Source: Stats SA P6242.1 | September 2026 release"
            )

        with featured_right:
            st.metric(
                "Latest analysis period",
                "2026-09",
            )

            st.metric(
                "Industries analysed",
                "7",
            )

    st.divider()

    # --------------------------------------------------------
    # PLATFORM MODULES
    # --------------------------------------------------------

    render_section_heading(
        "Platform modules",
        "Statistical production, data management and analytical tools.",
    )

    modules = [
        (
            "Data Import",
            "Import CSV and Excel files, select worksheets and inspect datasets.",
            "Available",
        ),
        (
            "Data Quality",
            "Run structural checks, inspect missing values and identify duplicate records.",
            "Available",
        ),
        (
            "Distributive Trade",
            "Explore numerical variables and compare results across categories.",
            "Available",
        ),
        (
            "Retail Trade Intelligence",
            "Analyse retail-sector performance, long-run trends and robustness.",
            "Available",
        ),
        (
            "Statistical Reporting",
            "Inspect dataset summaries and export statistical reports.",
            "Available — basic",
        ),
        (
            "Business Register",
            "Develop enterprise-record management and business information workflows.",
            "In development",
        ),
        (
            "Classification",
            "Develop industry classification mapping and statistical coding workflows.",
            "In development",
        ),
    ]

    module_columns = st.columns(3)

    for index, (name, description, status) in enumerate(modules):

        with module_columns[index % 3]:
            render_module_card(
                name=name,
                description=description,
                status=status,
            )

    st.divider()

    st.caption(
        "SAStatFlow is an independent portfolio prototype. "
        "It is not connected to Stats SA internal systems and "
        "does not contain confidential survey microdata."
    )

# ============================================================
# 6. DATA IMPORT PAGE
# ============================================================

def render_catalogue_browser() -> None:
    """Browse persisted datasets and safely recover selected versions."""

    st.markdown("### 1. Browse registered datasets")

    project_root = Path(__file__).resolve().parent

    try:
        records = list_catalogued_datasets(project_root)
    except Exception:
        error_reference = uuid.uuid4().hex[:10]
        LOGGER.exception(
            "Catalogue browser could not list registered datasets. "
            "Reference=%s",
            error_reference,
        )
        st.error(
            "The statistical dataset catalogue could not be read. "
            f"Support reference: {error_reference}"
        )
        return

    if not records:
        st.info(
            "No registered datasets were found. Import and approve a "
            "statistical dataset below to create the first catalogue entry."
        )
        return

    records_by_id = {
        str(record["dataset_id"]): record
        for record in records
    }

    dataset_ids = list(records_by_id)

    selected_dataset_id = st.selectbox(
        "Registered statistical dataset",
        options=dataset_ids,
        format_func=lambda value: (
            f"{records_by_id[value]['dataset_name']} | "
            f"{records_by_id[value]['statistical_domain']} | "
            f"Current v{int(records_by_id[value]['version_number']):04d}"
            if records_by_id[value].get("version_number") is not None
            else (
                f"{records_by_id[value]['dataset_name']} | "
                f"{records_by_id[value]['statistical_domain']}"
            )
        ),
        key="catalogue_dataset_selector",
    )

    selected_record = records_by_id[selected_dataset_id]

    try:
        versions = list_catalogued_dataset_versions(
            project_root,
            selected_dataset_id,
        )
    except Exception:
        error_reference = uuid.uuid4().hex[:10]
        LOGGER.exception(
            "Catalogue version listing failed. Reference=%s",
            error_reference,
        )
        st.error(
            "The registered versions could not be retrieved. "
            f"Support reference: {error_reference}"
        )
        return

    versions = [
        version
        for version in versions
        if version.get("status") == "ready"
    ]

    if not versions:
        st.warning(
            "This dataset has no ready versions available for recovery."
        )
        return

    versions_by_id = {
        str(version["version_id"]): version
        for version in versions
    }

    version_ids = list(versions_by_id)

    def format_version(version_id: str) -> str:
        version = versions_by_id[version_id]
        return (
            f"v{int(version['version_number']):04d} | "
            f"{version['original_filename']} | "
            f"{int(version['row_count']):,} rows × "
            f"{int(version['column_count']):,} columns | "
            f"{version['imported_at_utc']}"
        )

    selected_version_id = st.selectbox(
        "Dataset version",
        options=version_ids,
        format_func=format_version,
        key="catalogue_version_selector",
    )

    selected_version = versions_by_id[selected_version_id]

    metric_columns = st.columns(3)

    metric_columns[0].metric(
        "Records",
        f"{int(selected_version['row_count']):,}",
    )

    metric_columns[1].metric(
        "Variables",
        f"{int(selected_version['column_count']):,}",
    )

    metric_columns[2].metric(
        "Version",
        f"v{int(selected_version['version_number']):04d}",
    )

    current_version_id = selected_record.get("current_version_id")

    if selected_version_id == current_version_id:
        st.caption("This is the dataset's current registered version.")
    else:
        st.caption(
            "This is a historical immutable version. Loading it will "
            "not overwrite newer registered versions."
        )

    st.warning(
        "Loading a saved version replaces the active dataset in this "
        "session and resets its session quality results."
    )

    if st.button(
        "Verify and load selected version",
        type="primary",
        key="catalogue_load_version_button",
    ):
        try:
            loaded = load_and_activate_catalogued_dataset(
                session_state=st.session_state,
                project_root=project_root,
                dataset_id=selected_dataset_id,
                version_id=selected_version_id,
            )

        except (CatalogueError, StorageError, ValueError, TypeError) as exc:
            LOGGER.exception(
                "Catalogue dataset recovery was rejected."
            )
            st.error(
                "The selected dataset could not be recovered. "
                "The previously active dataset and analysis state "
                f"have been preserved. Details: {exc}"
            )

        except Exception:
            error_reference = uuid.uuid4().hex[:10]
            LOGGER.exception(
                "Unexpected dataset recovery failure. Reference=%s",
                error_reference,
            )
            st.error(
                "Dataset recovery failed unexpectedly. The previously "
                "active dataset has been preserved. "
                f"Support reference: {error_reference}"
            )

        else:
            loaded_version = loaded["version"]
            st.success(
                f"Successfully verified and loaded "
                f"{selected_record['dataset_name']} "
                f"version v{int(loaded_version['version_number']):04d}."
            )


def render_data_import() -> None:
    """Configure, preview and register CSV or Excel datasets."""

    render_page_header(
        "Data Import and Ingestion",
        "Configure, inspect and register statistical datasets.",
        eyebrow="Statistical data management",
    )

    st.write(
        "Review the interpretation of a dataset before making it "
        "the active dataset in SAStatFlow."
    )

    render_catalogue_browser()
    st.divider()

    st.markdown("### 2. Select a statistical dataset")

    uploaded_file = st.file_uploader(
        "Choose a CSV or Excel workbook",
        type=["csv", "xlsx", "xlsm"],
        help=f"Maximum file size: {MAX_FILE_SIZE_MB} MB.",
        key="statistical_dataset_uploader",
        max_upload_size=MAX_FILE_SIZE_MB,
    )

    if uploaded_file is not None:

        filename = uploaded_file.name

        try:
            extension = validate_upload_metadata(
                filename=filename,
                size_bytes=uploaded_file.size,
                max_upload_size_mb=MAX_FILE_SIZE_MB,
            )

        except (TypeError, ValueError) as exc:
            LOGGER.warning(
                "Upload metadata validation rejected a file: %s",
                exc,
            )
            st.error(str(exc))
            return

        # Read file contents only after metadata validation.
        file_bytes = uploaded_file.getvalue()

        if len(file_bytes) != uploaded_file.size:
            LOGGER.error(
                "Uploaded file size did not match its declared size."
            )
            st.error(
                "The uploaded file failed its integrity check. "
                "Please select it again."
            )
            return

        file_size_mb = len(file_bytes) / (1024 * 1024)
        source_hash = sha256(file_bytes).hexdigest()

        st.caption(
            f"Selected file: {filename} | "
            f"{file_size_mb:.3f} MB"
        )

        too_large = file_size_mb > MAX_FILE_SIZE_MB

        if not file_bytes:
            st.error("The selected file is empty.")

        elif too_large:
            st.error(
                f"The file exceeds the {MAX_FILE_SIZE_MB} MB limit."
            )

        elif extension not in [".csv", ".xlsx", ".xlsm"]:
            st.error("Unsupported file format.")

        else:

            sheet_names = []
            workbook_error = None

            if extension in [".xlsx", ".xlsm"]:

                try:
                    workbook = pd.ExcelFile(
                        BytesIO(file_bytes),
                        engine="openpyxl",
                    )

                    sheet_names = workbook.sheet_names
                    workbook.close()

                    if not sheet_names:
                        workbook_error = (
                            "No worksheets were found in this workbook."
                        )

                except Exception:
                    error_reference = uuid.uuid4().hex[:10]

                    LOGGER.exception(
                        "Excel workbook inspection failed. "
                        "Reference=%s",
                        error_reference,
                    )

                    workbook_error = (
                        "The workbook could not be inspected. "
                        f"Support reference: {error_reference}"
                    )

            if workbook_error:
                st.error(
                    f"Unable to inspect the Excel workbook: "
                    f"{workbook_error}"
                )

            else:

                st.markdown("### 3. Configure the import")

                with st.form("statistical_import_configuration"):

                    identity_col1, identity_col2 = st.columns(2)

                    with identity_col1:
                        dataset_name = st.text_input(
                            "Statistical dataset name",
                            value=(
                                Path(filename).stem
                                .replace("_", " ")
                                .replace("-", " ")
                                .strip()
                                or filename
                            ),
                            key=f"dataset_name_{source_hash[:12]}",
                            help=(
                                "Use the same name when importing a new "
                                "version of an existing statistical dataset."
                            ),
                        )

                    with identity_col2:
                        statistical_domain = st.selectbox(
                            "Statistical domain",
                            options=STATISTICAL_DOMAINS,
                            index=0,
                            key=f"dataset_domain_{source_hash[:12]}",
                            help=(
                                "A registered dataset retains its original "
                                "statistical domain across future versions."
                            ),
                        )

                    header_row = st.number_input(
                        "Header row",
                        min_value=0,
                        max_value=50,
                        value=0,
                        step=1,
                        help=(
                            "Zero means the first worksheet or CSV row. "
                            "The number is zero-based."
                        ),
                    )

                    sheet_name = None
                    encoding_option = None
                    delimiter = None

                    if extension in [".xlsx", ".xlsm"]:

                        sheet_name = st.selectbox(
                            "Excel worksheet",
                            options=sheet_names,
                            key=f"import_sheet_{source_hash[:12]}",
                        )

                        st.caption(
                            "The selected worksheet will be read "
                            "using the specified header row."
                        )

                    else:

                        csv_col1, csv_col2 = st.columns(2)

                        with csv_col1:
                            encoding_option = st.selectbox(
                                "CSV encoding",
                                [
                                    "Auto-detect",
                                    "UTF-8",
                                    "Windows-1252",
                                    "Latin-1",
                                ],
                            )

                        with csv_col2:
                            delimiter = st.selectbox(
                                "CSV delimiter",
                                [
                                    "Automatic detection",
                                    "Comma (,)",
                                    "Semicolon (;)",
                                    "Tab",
                                    "Pipe (|)",
                                ],
                            )

                    preview_clicked = st.form_submit_button(
                        "Generate data preview",
                        type="secondary",
                    )

                    import_clicked = st.form_submit_button(
                        "Approve and import dataset",
                        type="primary",
                    )

                signature = build_import_signature(
                    filename=filename,
                    source_hash=source_hash,
                    extension=extension,
                    sheet_name=sheet_name,
                    header_row=int(header_row),
                    encoding_option=encoding_option,
                    delimiter=delimiter,
                )

                # ------------------------------------------------
                # GENERATE PREVIEW
                # ------------------------------------------------

                if preview_clicked:

                    try:

                        if extension == ".csv":

                            dataframe, used_encoding = read_csv_data(
                                file_bytes=file_bytes,
                                delimiter=delimiter,
                                encoding_option=encoding_option,
                                header_row=int(header_row),
                            )

                            import_method = (
                                f"CSV | {used_encoding} | {delimiter}"
                            )

                            additional_metadata = {
                                "encoding": used_encoding,
                                "delimiter": delimiter,
                                "header_row": int(header_row),
                            }

                        else:

                            dataframe = read_excel_data(
                                file_bytes=file_bytes,
                                sheet_name=sheet_name,
                                header_row=int(header_row),
                            )

                            import_method = (
                                f"Excel | Worksheet: {sheet_name}"
                            )

                            additional_metadata = {
                                "worksheet": sheet_name,
                                "header_row": int(header_row),
                            }

                        if dataframe.empty:
                            raise ValueError(
                                "The selected file or worksheet "
                                "contains no data rows."
                            )

                        dataframe, adjustments = (
                            normalise_column_names(dataframe)
                        )

                        if len(dataframe.columns) == 0:
                            raise ValueError(
                                "No usable columns were found."
                            )

                        st.session_state["import_preview"] = {
                            "signature": signature,
                            "dataset_name": dataset_name,
                            "statistical_domain": statistical_domain,
                            "dataframe": dataframe,
                            "filename": filename,
                            "import_method": import_method,
                            "adjustments": adjustments,
                            "additional_metadata": additional_metadata,
                        }

                        st.success(
                            "Preview generated. The active dataset "
                            "has not been changed."
                        )

                    except Exception:
                        error_reference = uuid.uuid4().hex[:10]

                        LOGGER.exception(
                            "Dataset preview generation failed. "
                            "Reference=%s",
                            error_reference,
                        )

                        st.session_state.pop(
                            "import_preview",
                            None,
                        )

                        st.error(
                            "Unable to generate the data preview. "
                            "Check the file and import configuration. "
                            f"Support reference: {error_reference}"
                        )

                # ------------------------------------------------
                # COMMIT APPROVED PREVIEW
                # ------------------------------------------------

                elif import_clicked:

                    saved_preview = st.session_state.get(
                        "import_preview"
                    )

                    if saved_preview is None:

                        st.error(
                            "Generate a preview before importing."
                        )

                    elif (
                        saved_preview.get("signature") != signature
                        or saved_preview.get("dataset_name") != dataset_name
                        or saved_preview.get("statistical_domain") != statistical_domain
                    ):

                        st.error(
                            "The file, import configuration, dataset name or "
                            "statistical domain has changed. Generate a new "
                            "preview before importing."
                        )

                    else:

                        try:
                            registration = import_dataset(
                                dataframe=saved_preview["dataframe"],
                                filename=filename,
                                file_bytes=file_bytes,
                                import_method=saved_preview["import_method"],
                                adjustments=saved_preview["adjustments"],
                                additional_metadata=saved_preview[
                                    "additional_metadata"
                                ],
                                dataset_name=dataset_name,
                                statistical_domain=statistical_domain,
                            )

                        except CatalogueError as exc:
                            LOGGER.exception(
                                "Catalogue rejected dataset registration."
                            )

                            st.error(
                                f"Dataset was not activated: {exc}"
                            )

                        except Exception:
                            error_reference = uuid.uuid4().hex[:10]

                            LOGGER.exception(
                                "Persistent dataset import failed. "
                                "Reference=%s",
                                error_reference,
                            )

                            st.error(
                                "The dataset could not be safely persisted. "
                                "The previously active dataset has been "
                                "preserved. Please retry the import. "
                                f"Support reference: {error_reference}"
                            )

                        else:
                            st.session_state.pop(
                                "import_preview",
                                None,
                            )

                            st.success(
                                "Dataset successfully persisted and activated "
                                f"as catalogue version "
                                f"v{registration['version_number']:04d}."
                            )

                # ------------------------------------------------
                # DISPLAY CURRENT PREVIEW
                # ------------------------------------------------

                saved_preview = st.session_state.get(
                    "import_preview"
                )

                if (
                    saved_preview is not None
                    and saved_preview.get("signature") == signature
                ):

                    preview_df = saved_preview["dataframe"]

                    st.divider()

                    st.markdown("### 4. Inspect the data preview")

                    diagnostics = inspect_import_dataframe(preview_df)

                    missing_count = diagnostics["missing_cells"]
                    duplicate_count = diagnostics["duplicate_rows"]

                    metric_columns = st.columns(4)

                    metric_columns[0].metric(
                        "Records",
                        f"{len(preview_df):,}",
                    )

                    metric_columns[1].metric(
                        "Variables",
                        f"{len(preview_df.columns):,}",
                    )

                    metric_columns[2].metric(
                        "Missing cells",
                        f"{missing_count:,}",
                    )

                    metric_columns[3].metric(
                        "Duplicate rows",
                        f"{duplicate_count:,}",
                    )

                    if diagnostics["empty_columns"]:
                        st.warning(
                            "Entirely empty columns detected: "
                            + ", ".join(diagnostics["empty_columns"])
                        )

                    if diagnostics["empty_rows"]:
                        st.warning(
                            f"{diagnostics['empty_rows']:,} entirely empty "
                            "data rows detected."
                        )

                    if diagnostics["all_values_missing"]:
                        st.warning(
                            "All data values are missing. Review this dataset "
                            "carefully before approving the import."
                        )

                    with st.container(border=True):

                        st.markdown("**Dataset preview**")

                        st.caption(
                            "First 20 records after applying "
                            "the selected parsing configuration."
                        )

                        st.dataframe(
                            preview_df.head(20),
                            width="stretch",
                            hide_index=True,
                            height=390,
                        )

                    st.markdown("**Variable profile**")

                    profile = build_column_profile(preview_df)

                    st.dataframe(
                        profile,
                        width="stretch",
                        hide_index=True,
                        height=380,
                    )

                    if saved_preview["adjustments"]:

                        with st.expander(
                            "Column-heading adjustments"
                        ):

                            for adjustment in saved_preview["adjustments"]:
                                st.write(f"- {adjustment}")

                    else:

                        st.caption(
                            "No column-heading adjustments were required."
                        )

                    st.warning(
                        "This is a preview only. The active dataset "
                        "will change only after you select "
                        "'Approve and import dataset'."
                    )

                elif saved_preview is not None:

                    st.warning(
                        "An earlier preview exists, but the current "
                        "file or import configuration differs. "
                        "Generate a new preview before importing."
                    )

    else:

        st.info(
            "Select a CSV or Excel file to begin the import workflow."
        )

    # ------------------------------------------------------------
    # CURRENTLY REGISTERED DATASET
    # ------------------------------------------------------------

    st.divider()

    render_section_heading(
        "Currently registered dataset",
        "The active dataset remains unchanged until a preview is approved.",
    )

    active_dataframe = get_current_dataset()
    active_metadata = get_current_metadata() or {}

    if active_dataframe is None:

        st.info(
            "No dataset is currently registered in this session."
        )

    else:

        with st.container(border=True):

            st.markdown(
                f"**{active_metadata.get('dataset_name', active_metadata.get('filename', 'Active dataset'))}**"
            )

            active_version = active_metadata.get("version_number")
            active_domain = active_metadata.get(
                "statistical_domain",
                "Unclassified",
            )

            if active_version is not None:
                st.caption(
                    f"Catalogue version v{active_version:04d} | "
                    f"Domain: {active_domain}"
                )

            active_columns = st.columns(3)

            active_columns[0].metric(
                "Records",
                f"{len(active_dataframe):,}",
            )

            active_columns[1].metric(
                "Variables",
                f"{len(active_dataframe.columns):,}",
            )

            active_missing = int(
                build_missing_value_mask(active_dataframe)
                .to_numpy()
                .sum()
            )

            active_columns[2].metric(
                "Missing cells",
                f"{active_missing:,}",
            )

            st.caption(
                f"Import method: "
                f"{active_metadata.get('import_method', 'Not recorded')}"
            )

            st.caption(
                f"Imported: "
                f"{active_metadata.get('imported_at', 'Not recorded')}"
            )

            with st.expander("Dataset integrity information"):

                st.write(
                    f"File size: "
                    f"{active_metadata.get('file_size_mb', 0):.3f} MB"
                )

                st.code(
                    active_metadata.get("sha256", "Not available"),
                    language="text",
                )

                adjustments = active_metadata.get(
                    "column_adjustments",
                    [],
                )

                st.write(
                    f"Column-heading adjustments: {len(adjustments)}"
                )

            st.markdown("**Registered dataset preview**")

            st.dataframe(
                active_dataframe.head(20),
                width="stretch",
                hide_index=True,
                height=360,
            )

            csv_data = active_dataframe.to_csv(
                index=False
            ).encode("utf-8-sig")

            st.download_button(
                "Download registered dataset as CSV",
                data=csv_data,
                file_name=(
                    f"{create_safe_filename(active_metadata.get('filename', 'dataset'))}"
                    "_export.csv"
                ),
                mime="text/csv",
            )

    st.caption(
        "Approved imports are stored in the local catalogue as "
        "immutable dataset versions. The active dataset is held "
        "in the current application session; use the catalogue "
        "browser above to restore a saved version."
    )


# ============================================================
# 7. DATA QUALITY PAGE
# ============================================================

def render_data_quality() -> None:
    """Render structural validation and dataset-specific diagnostics."""

    dataframe = get_current_dataset()
    metadata = get_current_metadata() or {}

    render_page_header(
        "Data Quality and Validation",
        "Assess structural integrity, classify missing values "
        "and investigate statistical anomalies.",
        eyebrow="Statistical quality management",
    )

    if dataframe is None:
        st.warning("Import a dataset before running structural validation.")
        return

    st.caption(
        f"Dataset under review: {metadata.get('filename', 'Active dataset')}"
    )

    st.caption(
        f"{len(dataframe):,} records | "
        f"{len(dataframe.columns):,} variables"
    )

    if st.button(
        "Run structural quality assessment",
        type="primary",
        key="run_quality_assessment_v3",
    ):

        expected_mask = pd.DataFrame(
            False,
            index=dataframe.index,
            columns=dataframe.columns,
            dtype=bool,
        )

        retail_rules_applied = False
        retail_rule_error = None
        retail_iqr_report = pd.DataFrame()

        # Apply subject-specific rules only to matching datasets.
        if is_retail_trade_derived_dataset(dataframe):

            try:
                expected_mask = (
                    build_retail_trade_expected_missing_mask(dataframe)
                )

                retail_iqr_report = build_retail_trade_iqr_report(
                    dataframe
                )

                retail_rules_applied = True

            except (ValueError, TypeError) as exc:

                retail_rule_error = str(exc)

        result = build_quality_report(
            dataframe=dataframe,
            column_adjustments=metadata.get(
                "column_adjustments",
                [],
            ),
        )

        # ----------------------------------------------------
        # CLASSIFY ACTUAL MISSING CELLS
        # ----------------------------------------------------

        actual_missing_mask = build_missing_value_mask(dataframe)

        expected_missing_mask = (
            actual_missing_mask & expected_mask
        )

        unexpected_missing_mask = (
            actual_missing_mask & ~expected_mask
        )

        expected_missing_cells = int(
            expected_missing_mask.to_numpy().sum()
        )

        unexpected_missing_cells = int(
            unexpected_missing_mask.to_numpy().sum()
        )

        result["expected_missing_cells"] = expected_missing_cells
        result["unexpected_missing_cells"] = unexpected_missing_cells

        # Add missing-value classification to variable-level report.
        missing_data = result["missing_by_column"].copy()

        missing_data["Expected Missing"] = (
            expected_missing_mask.sum(axis=0)
            .reindex(missing_data["Variable"])
            .to_numpy(dtype=int)
        )

        missing_data["Unexpected Missing"] = (
            unexpected_missing_mask.sum(axis=0)
            .reindex(missing_data["Variable"])
            .to_numpy(dtype=int)
        )

        if len(dataframe):
            missing_data["Expected Missing Percentage"] = (
                missing_data["Expected Missing"] / len(dataframe) * 100
            ).round(2)

            missing_data["Unexpected Missing Percentage"] = (
                missing_data["Unexpected Missing"] / len(dataframe) * 100
            ).round(2)
        else:
            missing_data["Expected Missing Percentage"] = 0.0
            missing_data["Unexpected Missing Percentage"] = 0.0

        result["missing_by_column"] = missing_data

        # ----------------------------------------------------
        # UPDATE MISSING-VALUE SEVERITY
        # ----------------------------------------------------

        checks = result["checks"].copy()

        missing_rows = checks.index[
            checks["Check"].eq("Missing values")
        ]

        if len(missing_rows) != 1:
            raise RuntimeError(
                "Expected exactly one Missing values validation check."
            )

        if unexpected_missing_cells:

            missing_status = "WARNING"

            missing_interpretation = (
                f"{unexpected_missing_cells:,} unexplained missing cells "
                f"and {expected_missing_cells:,} expected structural "
                "missing cells. Investigate the unexplained values."
            )

        elif expected_missing_cells:

            missing_status = "INFO"

            missing_interpretation = (
                f"All {expected_missing_cells:,} missing cells match "
                "the configured structural rules. No unexplained "
                "missing cells were detected."
            )

        else:

            missing_status = "PASS"

            missing_interpretation = (
                "No missing or blank cells detected."
            )

        checks.loc[missing_rows, "Status"] = missing_status

        checks.loc[
            missing_rows,
            "Interpretation",
        ] = missing_interpretation

        # Add an explicit validation warning if subject-specific
        # rules could not be applied to a matching dataset.
        if retail_rule_error:

            checks = pd.concat(
                [
                    checks,
                    pd.DataFrame([{
                        "Check": "Retail-trade rule application",
                        "Count": 1,
                        "Status": "WARNING",
                        "Interpretation": (
                            "Dataset-specific rules could not be applied: "
                            + retail_rule_error
                        ),
                    }]),
                ],
                ignore_index=True,
            )

        result["checks"] = checks

        # Recalculate severity counts after the classification update.
        statuses = checks["Status"]

        result["error_count"] = int(
            (statuses == "ERROR").sum()
        )

        result["actual_warning_count"] = int(
            (statuses == "WARNING").sum()
        )

        result["warning_count"] = (
            result["error_count"]
            + result["actual_warning_count"]
        )

        result["info_count"] = int(
            (statuses == "INFO").sum()
        )

        result["pass_count"] = int(
            (statuses == "PASS").sum()
        )

        result["attention_count"] = result["warning_count"]

        # Replace pooled diagnostics with dataset-specific results.
        result["retail_trade_rules_applied"] = retail_rules_applied
        result["retail_trade_rule_error"] = retail_rule_error
        result["retail_trade_iqr_report"] = retail_iqr_report

        result["outlier_cells"] = (
            int(retail_iqr_report["Potential Outliers"].sum())
            if not retail_iqr_report.empty
            else 0
        )

        st.session_state.quality_result = result
        st.session_state.validation_runs += 1

        LOGGER.info(
            "Quality assessment completed | records=%d | "
            "variables=%d | errors=%d | warnings=%d | "
            "information=%d | potential_outliers=%d",
            len(dataframe),
            len(dataframe.columns),
            result["error_count"],
            result["warning_count"],
            result["info_count"],
            result["outlier_cells"],
        )

    result = st.session_state.get("quality_result")

    if result is None:
        st.info(
            "No validation report exists for this dataset yet. "
            "Run the assessment to begin."
        )
        return

    st.divider()

    # --------------------------------------------------------
    # ASSESSMENT SUMMARY
    # --------------------------------------------------------

    render_section_heading(
        "Assessment summary",
        "Dataset dimensions, missingness and structural validation status.",
    )

    render_metric_row([
        {
            "label": "Records assessed",
            "value": f"{result['row_count']:,}",
        },
        {
            "label": "Variables assessed",
            "value": f"{result['column_count']:,}",
        },
        {
            "label": "Expected missing cells",
            "value": f"{result['expected_missing_cells']:,}",
        },
        {
            "label": "Unexpected missing cells",
            "value": f"{result['unexpected_missing_cells']:,}",
        },
    ])

    severity_columns = st.columns(3)

    severity_columns[0].metric("Errors", result["error_count"])
    severity_columns[1].metric("Warnings", result["actual_warning_count"])
    severity_columns[2].metric("Information", result["info_count"])

    if result["error_count"]:

        st.error(
            f"{result['error_count']} structural error checks "
            "require attention."
        )

    elif result["actual_warning_count"]:

        st.warning(
            f"{result['actual_warning_count']} validation warnings "
            "require investigation."
        )

    else:

        st.success(
            "No structural errors or unexplained missing-value warnings "
            "were identified."
        )

    if result["retail_trade_rules_applied"]:

        st.caption(
            "Stats SA retail-trade structural rules were successfully applied."
        )

    elif result.get("retail_trade_rule_error"):

        st.warning(
            "Retail-trade rules could not be applied. Missing cells "
            "remain classified as unexplained."
        )

    else:

        st.caption(
            "No dataset-specific missingness rules were applied. "
            "Missing cells are treated as unexplained."
        )

    st.caption(
        f"Validation completed: {result['report_time']} | "
        f"Checks passed: {result['pass_count']}"
    )

    st.divider()

    # --------------------------------------------------------
    # STRUCTURAL VALIDATION
    # --------------------------------------------------------

    render_section_heading(
        "Validation results",
        "Structural checks with severity classifications and explanations.",
    )

    st.dataframe(
        result["checks"],
        width="stretch",
        hide_index=True,
    )

    st.caption(
        "ERROR indicates a structural failure. WARNING indicates an "
        "unexplained condition requiring investigation. INFO describes "
        "an expected or diagnostic condition. PASS indicates that "
        "the check did not identify an issue."
    )

    st.divider()

    # --------------------------------------------------------
    # MISSINGNESS ANALYSIS
    # --------------------------------------------------------

    render_section_heading(
        "Missing-value analysis",
        "Separate structurally expected missingness from unexplained missingness.",
    )

    missing_data = result["missing_by_column"].copy()

    affected_variables = missing_data.loc[
        missing_data["Missing Values"] > 0
    ].copy()

    if not affected_variables.empty:

        chart_data = affected_variables.melt(
            id_vars=["Variable"],
            value_vars=[
                "Expected Missing",
                "Unexpected Missing",
            ],
            var_name="Missingness Classification",
            value_name="Missing Cells",
        )

        chart_data = chart_data.loc[
            chart_data["Missing Cells"] > 0
        ]

        if not chart_data.empty:

            figure = px.bar(
                chart_data,
                x="Missing Cells",
                y="Variable",
                color="Missingness Classification",
                orientation="h",
                barmode="stack",
                title="Missing cells by variable and classification",
                template="plotly_white",
            )

            figure.update_layout(
                height=max(350, len(affected_variables) * 45),
            )

            st.plotly_chart(
                figure,
                width="stretch",
            )

    else:

        st.success("No missing values were identified.")

    show_complete_variables = st.checkbox(
        "Include variables with zero missing values",
        value=False,
        key="quality_show_complete_variables_v3",
    )

    if not show_complete_variables:

        missing_data = missing_data.loc[
            missing_data["Missing Values"] > 0
        ]

    st.dataframe(
        missing_data,
        width="stretch",
        hide_index=True,
    )

    st.divider()

    # --------------------------------------------------------
    # VARIABLE PROFILE
    # --------------------------------------------------------

    with st.expander("Detailed variable profile"):

        st.dataframe(
            result["column_profile"],
            width="stretch",
            hide_index=True,
            height=450,
        )

    st.divider()

    # --------------------------------------------------------
    # DUPLICATE RECORDS
    # --------------------------------------------------------

    render_section_heading(
        "Duplicate-record analysis",
        "Exact full-row matches are identified without deleting observations.",
    )

    if result["duplicate_rows"]:

        st.warning(
            f"{result['duplicate_rows']:,} repeated rows were detected. "
            "The preview contains up to 100 records belonging to duplicate groups."
        )

        st.dataframe(
            result["duplicate_preview"],
            width="stretch",
            hide_index=True,
        )

    else:

        st.success("No exact duplicate records were detected.")

    st.divider()

    # --------------------------------------------------------
    # STATISTICAL DIAGNOSTICS
    # --------------------------------------------------------

    render_section_heading(
        "Statistical distribution diagnostics",
        "Retail-trade outlier screening is performed separately "
        "for each statistical series.",
    )

    if result["retail_trade_rules_applied"]:

        outlier_data = result["retail_trade_iqr_report"].copy()

        flagged_data = outlier_data.loc[
            outlier_data["Potential Outliers"] > 0
        ].copy()

        if not flagged_data.empty:

            st.metric(
                "Potential outlier observations",
                f"{result['outlier_cells']:,}",
            )

            st.dataframe(
                flagged_data,
                width="stretch",
                hide_index=True,
            )

        else:

            st.success(
                "No potential outliers were identified by the "
                "within-series IQR screening rule."
            )

        with st.expander("Complete within-series IQR diagnostics"):

            st.dataframe(
                outlier_data,
                width="stretch",
                hide_index=True,
            )

        st.info(
            "The 1.5 × IQR rule is an exploratory screening technique. "
            "An IQR flag is not proof of an incorrect observation. "
            "Seasonality, economic shocks, trends and base effects can "
            "produce legitimate extreme values. No observations are "
            "removed or modified."
        )

    else:

        st.info(
            "No dataset-specific statistical outlier diagnostic is "
            "configured for this dataset. Pooled IQR screening is "
            "deliberately not applied."
        )

    st.divider()

    # --------------------------------------------------------
    # EXPORT VALIDATION EVIDENCE
    # --------------------------------------------------------

    render_section_heading(
        "Export validation evidence",
        "Download the latest validation results for independent review.",
    )

    checks_csv = result["checks"].to_csv(
        index=False
    ).encode("utf-8-sig")

    missing_csv = result["missing_by_column"].to_csv(
        index=False
    ).encode("utf-8-sig")

    duplicate_csv = result["duplicate_preview"].to_csv(
        index=False
    ).encode("utf-8-sig")

    export_col1, export_col2 = st.columns(2)

    with export_col1:

        st.download_button(
            "Download validation checks",
            data=checks_csv,
            file_name="sastatflow_validation_checks.csv",
            mime="text/csv",
            key="quality_download_checks_v3",
        )

        st.download_button(
            "Download missing-value classification",
            data=missing_csv,
            file_name="sastatflow_missing_value_classification.csv",
            mime="text/csv",
            key="quality_download_missing_v3",
        )

    with export_col2:

        st.download_button(
            "Download duplicate-record preview",
            data=duplicate_csv,
            file_name="sastatflow_duplicate_record_preview.csv",
            mime="text/csv",
            key="quality_download_duplicates_v3",
        )

        if result["retail_trade_rules_applied"]:

            outlier_csv = result["retail_trade_iqr_report"].to_csv(
                index=False
            ).encode("utf-8-sig")

            st.download_button(
                "Download within-series IQR diagnostics",
                data=outlier_csv,
                file_name="sastatflow_retail_trade_iqr_diagnostics.csv",
                mime="text/csv",
                key="quality_download_iqr_v3",
            )

    with st.expander("Validation methodology and limitations"):

        st.markdown(
            """
            **Missing values:** null cells, empty strings and
            whitespace-only strings are counted as missing.

            **Expected missingness:** a dataset-specific rule can
            classify certain missing positions as structurally expected.
            The underlying missing cells are preserved.

            **Unexpected missingness:** missing cells not explained by
            the configured rules remain warnings requiring review.

            **Duplicate records:** exact full-row matches are counted.
            The count represents repeated rows beyond the first occurrence.

            **Infinite values:** positive and negative infinity in numeric
            variables are flagged.

            **Constant variables:** variables with one distinct observed
            value are informational diagnostics.

            **Within-series IQR diagnostics:** for the configured
            retail-trade dataset, each series is screened separately
            using 1.5 × IQR fences. These flags are not automatic
            rejection rules.

            No observations are automatically deleted, imputed or changed.
            General structural checks do not replace subject-specific
            statistical validation or source reconciliation.
            """
        )

    st.caption(
        "Validation reports describe the active dataset at the time "
        "the assessment was executed. Importing another dataset resets "
        "the current validation result."
    )
# ============================================================
# 8. DISTRIBUTIVE TRADE / DATA EXPLORER
# ============================================================

def render_distributive_trade() -> None:
    st.title("Distributive Trade Statistics")

    st.write(
        "Explore monthly distributive trade indicators through "
        "statistically controlled filters, time-series comparisons "
        "and descriptive analysis."
    )

    dataframe = get_current_dataset()

    if dataframe is None:
        st.warning(
            "Import a dataset before using the Distributive Trade workspace."
        )
        return

    # --------------------------------------------------------
    # RETAIL TRADE DATASET MODE
    # --------------------------------------------------------

    retail_required = {
        "reference_period",
        "series_code",
        "classification_type",
        "industry_category",
        "price_basis",
        "adjustment_status",
        "unit",
        "frequency",
        "value",
    }

    if retail_required.issubset(set(dataframe.columns)):
        st.success(
            "Retail Trade dataset schema detected. "
            "Statistical series will remain separate during analysis."
        )

        working = dataframe.copy(deep=True)

        # Interpret reference periods as monthly observations.
        period_text = working["reference_period"].astype("string")

        working["_period_date"] = pd.to_datetime(
            period_text.str.slice(0, 7) + "-01",
            errors="coerce",
        )

        if working["_period_date"].notna().sum() == 0:
            st.error(
                "The reference_period column does not contain "
                "recognisable monthly dates."
            )
            return

        # ----------------------------------------------------
        # DIMENSION FILTERS
        # ----------------------------------------------------

        def dimension_options(column):
            return sorted(
                working[column]
                .dropna()
                .astype(str)
                .unique()
                .tolist()
            )

        classification_options = dimension_options(
            "classification_type"
        )
        price_options = dimension_options("price_basis")
        adjustment_options = dimension_options("adjustment_status")

        if not classification_options or not price_options or not adjustment_options:
            st.error("Required statistical classification metadata is missing.")
            return

        class_default = (
            classification_options.index("Type of dealer")
            if "Type of dealer" in classification_options
            else 0
        )

        price_default = (
            price_options.index("At constant prices")
            if "At constant prices" in price_options
            else 0
        )

        adjustment_default = (
            adjustment_options.index("Seasonally adjusted values")
            if "Seasonally adjusted values" in adjustment_options
            else 0
        )

        st.subheader("Statistical dimensions")

        c1, c2, c3 = st.columns(3)

        with c1:
            classification_choice = st.selectbox(
                "Classification",
                classification_options,
                index=class_default,
                key="dist_trade_classification",
            )

        with c2:
            price_choice = st.selectbox(
                "Price basis",
                price_options,
                index=price_default,
                key="dist_trade_price_basis",
            )

        with c3:
            adjustment_choice = st.selectbox(
                "Adjustment status",
                adjustment_options,
                index=adjustment_default,
                key="dist_trade_adjustment",
            )

        filtered = working.loc[
            working["classification_type"].astype("string").eq(
                classification_choice
            )
            & working["price_basis"].astype("string").eq(price_choice)
            & working["adjustment_status"].astype("string").eq(
                adjustment_choice
            )
        ].copy()

        if filtered.empty:
            st.warning(
                "No records match this combination of statistical dimensions."
            )
            return

        industry_options = sorted(
            filtered["industry_category"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

        industry_choices = ["All industries"] + industry_options

        industry_choice = st.selectbox(
            "Industry category",
            industry_choices,
            key=f"dist_trade_industry_{classification_choice}",
        )

        if industry_choice != "All industries":
            filtered = filtered.loc[
                filtered["industry_category"].astype("string").eq(
                    industry_choice
                )
            ].copy()

        if filtered.empty:
            st.warning("No observations are available for this industry.")
            return

        available_series = sorted(
            filtered["series_code"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

        selection_key = (
            f"dist_trade_series_{classification_choice}_"
            f"{price_choice}_{adjustment_choice}_{industry_choice}"
        )

        selected_series = st.multiselect(
            "Statistical series",
            options=available_series,
            default=available_series,
            key=selection_key,
            help=(
                "Each selected series is plotted separately. "
                "Do not interpret the series as one combined total."
            ),
        )

        if not selected_series:
            st.warning("Select at least one statistical series.")
            return

        filtered = filtered.loc[
            filtered["series_code"].astype("string").isin(
                selected_series
            )
        ].copy()

        # ----------------------------------------------------
        # REFERENCE PERIOD FILTER
        # ----------------------------------------------------

        valid_dates = filtered["_period_date"].dropna()

        if valid_dates.empty:
            st.warning("No valid reference periods remain after filtering.")
            return

        minimum_date = valid_dates.min().date()
        maximum_date = valid_dates.max().date()

        date_key = (
            f"dist_trade_dates_{classification_choice}_"
            f"{price_choice}_{adjustment_choice}_{industry_choice}"
        )

        selected_dates = st.date_input(
            "Reference period",
            value=(minimum_date, maximum_date),
            min_value=minimum_date,
            max_value=maximum_date,
            key=date_key,
        )

        if isinstance(selected_dates, (tuple, list)):
            if len(selected_dates) == 0:
                start_date = minimum_date
                end_date = maximum_date
            elif len(selected_dates) == 1:
                start_date = selected_dates[0]
                end_date = selected_dates[0]
            else:
                start_date, end_date = selected_dates[:2]
        else:
            start_date = selected_dates
            end_date = selected_dates

        start_month = pd.Timestamp(start_date).to_period("M")
        end_month = pd.Timestamp(end_date).to_period("M")

        if start_month > end_month:
            start_month, end_month = end_month, start_month

        period_months = filtered["_period_date"].dt.to_period("M")

        filtered = filtered.loc[
            period_months.between(start_month, end_month)
        ].copy()

        if filtered.empty:
            st.warning(
                "No observations are available in the selected period."
            )
            return

        # ----------------------------------------------------
        # ANALYTICAL MEASURE
        # ----------------------------------------------------

        measure_definitions = {
            "Sales value (R million)": "value",
            "Month-on-month growth (%)": "mom_growth_pct",
            "Year-on-year growth (%)": "yoy_growth_pct",
        }

        available_measure_labels = [
            label
            for label, column in measure_definitions.items()
            if column in filtered.columns
            and pd.api.types.is_numeric_dtype(filtered[column])
        ]

        if not available_measure_labels:
            st.warning("No supported numeric retail measures were found.")
            return

        measure_label = st.selectbox(
            "Analytical indicator",
            available_measure_labels,
            index=(
                available_measure_labels.index("Sales value (R million)")
                if "Sales value (R million)" in available_measure_labels
                else 0
            ),
            key="dist_trade_measure",
        )

        measure = measure_definitions[measure_label]

        # ----------------------------------------------------
        # COVERAGE METRICS
        # ----------------------------------------------------

        valid_values = int(filtered[measure].notna().sum())
        missing_values = int(filtered[measure].isna().sum())
        number_of_series = int(filtered["series_code"].nunique())
        number_of_months = int(filtered["_period_date"].nunique())

        st.divider()
        st.subheader("Analysis overview")

        metric_columns = st.columns(4)

        metric_columns[0].metric(
            "Observations",
            f"{len(filtered):,}",
        )
        metric_columns[1].metric(
            "Series",
            f"{number_of_series:,}",
        )
        metric_columns[2].metric(
            "Months",
            f"{number_of_months:,}",
        )
        metric_columns[3].metric(
            "Missing indicator values",
            f"{missing_values:,}",
        )

        # ----------------------------------------------------
        # TIME-SERIES VISUALISATION
        # ----------------------------------------------------

        st.divider()
        st.subheader("Monthly statistical trends")

        plot_data = filtered.dropna(
            subset=["_period_date", measure]
        ).copy()

        if plot_data.empty:
            st.warning(
                "There are no valid observations for the selected "
                "indicator and filters."
            )
        else:
            figure = px.line(
                plot_data,
                x="_period_date",
                y=measure,
                color="series_code",
                markers=False,
                hover_data=[
                    "industry_category",
                    "reference_period",
                    "price_basis",
                    "adjustment_status",
                    "unit",
                ],
                labels={
                    "_period_date": "Reference period",
                    measure: measure_label,
                    "series_code": "Statistical series",
                },
                title=measure_label,
            )

            figure.update_layout(
                hovermode="x unified",
                legend_title_text="Statistical series",
                xaxis_title="Reference period",
                yaxis_title=measure_label,
            )

            st.plotly_chart(
                figure,
                width="stretch",
                key="dist_trade_time_series_chart",
            )

        # ----------------------------------------------------
        # LATEST AVAILABLE OBSERVATIONS
        # ----------------------------------------------------

        st.divider()
        st.subheader("Latest available observations")

        if not plot_data.empty:
            latest = (
                plot_data
                .sort_values("_period_date")
                .groupby("series_code", group_keys=False)
                .tail(1)
                .copy()
            )

            latest = latest[
                [
                    "series_code",
                    "industry_category",
                    "reference_period",
                    measure,
                ]
            ].rename(
                columns={
                    "series_code": "Series code",
                    "industry_category": "Industry",
                    "reference_period": "Latest reference period",
                    measure: measure_label,
                }
            )

            st.dataframe(
                latest.sort_values("Series code"),
                width="stretch",
                hide_index=True,
            )

            latest_csv = latest.to_csv(
                index=False
            ).encode("utf-8-sig")

            st.download_button(
                "Download latest observations",
                data=latest_csv,
                file_name="sastatflow_latest_retail_observations.csv",
                mime="text/csv",
                key="dist_trade_latest_download",
            )

            st.caption(
                "The latest reference period is shown separately for each "
                "series. Different series may have different latest periods."
            )

        # ----------------------------------------------------
        # WITHIN-SERIES DESCRIPTIVE COMPARISON
        # ----------------------------------------------------

        st.divider()
        st.subheader("Descriptive comparison by statistical series")

        summary = build_grouped_summary(
            filtered,
            measure=measure,
            group="series_code",
            aggregation="mean",
        )

        summary = summary.rename(
            columns={
                "Category": "Series code",
                "Result": "Mean within selected period",
                "Observation_Count": "Observations",
                "Valid_Count": "Valid observations",
                "Missing_Count": "Missing observations",
            }
        )

        industry_lookup = (
            filtered.drop_duplicates("series_code")
            .set_index("series_code")["industry_category"]
        )

        summary.insert(
            1,
            "Industry",
            summary["Series code"].map(industry_lookup),
        )

        coverage = filtered.groupby("series_code")[
            "reference_period"
        ].agg(
            First_period="min",
            Last_period="max",
        )

        summary["First period"] = summary["Series code"].map(
            coverage["First_period"]
        )

        summary["Last period"] = summary["Series code"].map(
            coverage["Last_period"]
        )

        st.dataframe(
            summary,
            width="stretch",
            hide_index=True,
        )

        st.caption(
            "The mean is calculated over time separately for each series. "
            "It is not a national total or a sum across industries."
        )

        summary_csv = summary.to_csv(
            index=False
        ).encode("utf-8-sig")

        st.download_button(
            "Download series comparison",
            data=summary_csv,
            file_name="sastatflow_retail_series_comparison.csv",
            mime="text/csv",
            key="dist_trade_summary_download",
        )

        # ----------------------------------------------------
        # FILTERED DATA EXPORT
        # ----------------------------------------------------

        st.divider()
        st.subheader("Filtered statistical data")

        export_data = filtered.drop(
            columns=["_period_date"],
            errors="ignore",
        )

        st.download_button(
            "Download filtered observations",
            data=export_data.to_csv(
                index=False
            ).encode("utf-8-sig"),
            file_name="sastatflow_distributive_trade_filtered.csv",
            mime="text/csv",
            key="dist_trade_filtered_download",
        )

        st.info(
            "Methodological note: price basis, adjustment status and "
            "classification are filtered independently. Series are not "
            "combined into an artificial aggregate. Missing observations "
            "remain visible in the coverage counts."
        )

        return

    # --------------------------------------------------------
    # GENERAL DATASET MODE
    # --------------------------------------------------------

    st.info(
        "This dataset does not match the retail-trade schema. "
        "The general statistical analysis tools are available instead."
    )

    measure_candidates = get_measure_candidates(dataframe)

    if not measure_candidates:
        st.warning("No suitable numeric variables were identified.")
        return

    selected_measure = st.selectbox(
        "Numerical variable",
        measure_candidates,
        key="generic_trade_measure",
    )

    classification = classify_measure(selected_measure)

    st.caption(
        f"Variable classification: {classification['role']}. "
        f"{classification['reason']}"
    )

    group_candidates = get_group_candidates(dataframe)

    group_choice = st.selectbox(
        "Group results by",
        ["No grouping"] + group_candidates,
        key="generic_trade_group",
    )

    if group_choice == "No grouping":
        profile = build_measure_profile(
            dataframe,
            selected_measure,
        )

        st.subheader("Descriptive statistical profile")

        profile_frame = pd.DataFrame([profile])

        st.dataframe(
            profile_frame,
            width="stretch",
            hide_index=True,
        )

        st.download_button(
            "Download statistical profile",
            data=profile_frame.to_csv(
                index=False
            ).encode("utf-8-sig"),
            file_name="sastatflow_measure_profile.csv",
            mime="text/csv",
            key="generic_trade_profile_download",
        )

        return

    aggregation_labels = {
        "Mean": "mean",
        "Median": "median",
        "Minimum": "min",
        "Maximum": "max",
        "Standard deviation": "std",
        "Valid observation count": "count",
    }

    if classification["role"] == "unverified_numeric_measure":
        aggregation_labels[
            "Sum (requires confirmation)"
        ] = "sum"

    aggregation_label = st.selectbox(
        "Statistical summary",
        list(aggregation_labels),
        key="generic_trade_aggregation",
    )

    confirm_additive = False

    if aggregation_labels[aggregation_label] == "sum":
        confirm_additive = st.checkbox(
            "I confirm that this variable is additive and that its "
            "units, scope and measurement basis are comparable.",
            key="generic_trade_sum_confirmation",
        )

    try:
        result = build_grouped_summary(
            dataframe,
            measure=selected_measure,
            group=group_choice,
            aggregation=aggregation_labels[aggregation_label],
            confirm_additive=confirm_additive,
        )
    except (ValueError, KeyError, TypeError) as exc:
        st.warning(str(exc))
        return

    st.subheader("Grouped statistical results")

    st.dataframe(
        result,
        width="stretch",
        hide_index=True,
    )

    if not result.empty:
        chart_data = result.head(20).set_index("Category")["Result"]

        st.caption(
            "The chart displays up to 20 groups ordered by the selected statistic."
        )

        st.bar_chart(chart_data)

    st.download_button(
        "Download grouped analysis",
        data=result.to_csv(
            index=False
        ).encode("utf-8-sig"),
        file_name="sastatflow_grouped_analysis.csv",
        mime="text/csv",
        key="generic_trade_results_download",
    )



# ============================================================
# 9. BUSINESS REGISTER MODULE
# ============================================================

def render_business_register() -> None:

    st.title("Business Register Management")

    st.write(
        "A planned module for enterprise record management, "
        "business profiling and classification."
    )

    st.subheader("Planned capabilities")

    capabilities = [
        "Enterprise identification and record management",
        "Business name and address fields",
        "Industry and activity classifications",
        "Enterprise group and ownership relationships",
        "Record completeness and consistency checks",
        "Duplicate business record detection",
        "Business register update history",
    ]

    for capability in capabilities:
        st.write(f"• {capability}")

    st.divider()

    st.info(
        "No enterprise register is currently implemented. "
        "Future demonstrations will use explicitly synthetic "
        "business records, not confidential Stats SA microdata."
    )


# ============================================================
# 10. CLASSIFICATION MODULE
# ============================================================

def render_classification() -> None:

    st.title("Industry Classification")

    st.write(
        "A planned module for the management and application "
        "of industry classification structures."
    )

    st.subheader("Planned capabilities")

    capabilities = [
        "Industry code lookup",
        "Classification descriptions",
        "Industry assignment and review",
        "Classification consistency checks",
        "Code version and effective-date management",
        "Mapping between classification versions",
    ]

    for capability in capabilities:
        st.write(f"• {capability}")

    st.warning(
        "Official classification codes have not yet been "
        "integrated. We will use an authoritative, versioned "
        "classification source before implementing code assignment."
    )


# ============================================================
# 11. STATISTICAL REPORTING
# ============================================================

def render_statistical_reporting() -> None:

    st.title("Statistical Reporting")

    st.write(
        "Generate downloadable dataset profiles and "
        "data quality reports."
    )

    dataframe = get_current_dataset()
    metadata = get_current_metadata()

    if dataframe is None:

        st.warning(
            "Import a dataset before generating a report."
        )
        return

    st.subheader("Dataset Summary")

    col1, col2, col3 = st.columns(3)

    col1.metric("Observations", f"{len(dataframe):,}")
    col2.metric("Variables", f"{len(dataframe.columns):,}")

    missing_count = int(
        build_missing_value_mask(dataframe)
        .to_numpy()
        .sum()
    )

    col3.metric("Missing Cells", f"{missing_count:,}")

    st.write(f"**Source file:** {metadata['filename']}")
    st.write(f"**Imported:** {metadata['imported_at']}")

    profile = build_column_profile(dataframe)

    st.subheader("Variable Profile")

    st.dataframe(
        profile,
        width="stretch",
        hide_index=True,
    )

    profile_csv = profile.to_csv(
        index=False
    ).encode("utf-8-sig")

    st.download_button(
        "Download dataset profile",
        data=profile_csv,
        file_name="sastatflow_dataset_profile.csv",
        mime="text/csv",
    )

    dataframe_csv = dataframe.to_csv(
        index=False
    ).encode("utf-8-sig")

    st.download_button(
        "Download current dataset",
        data=dataframe_csv,
        file_name=(
            f"{create_safe_filename(metadata['filename'])}_export.csv"
        ),
        mime="text/csv",
        key="reporting_download_dataset",
    )

    quality_result = st.session_state.quality_result

    if quality_result is not None:

        st.divider()

        st.subheader("Latest Quality Report")

        st.dataframe(
            quality_result["checks"],
            width="stretch",
            hide_index=True,
        )

        report_csv = quality_result["checks"].to_csv(
            index=False
        ).encode("utf-8-sig")

        st.download_button(
            "Download latest quality report",
            data=report_csv,
            file_name="sastatflow_quality_report.csv",
            mime="text/csv",
            key="reporting_download_quality",
        )

    else:

        st.info(
            "Run Data Quality checks to include validation "
            "results in your reporting workflow."
        )


# ============================================================
# 12. SIDEBAR AND APPLICATION ROUTING
# ============================================================

def main() -> None:

    st.sidebar.title("SAStatFlow")

    st.sidebar.caption(
        "Statistical Intelligence Platform"
    )

    st.sidebar.divider()

    selected_module = st.sidebar.radio(
        "System Navigation",
        PAGE_NAMES,
    )

    st.sidebar.divider()

    dataframe = get_current_dataset()
    metadata = get_current_metadata()

    if dataframe is None:

        st.sidebar.caption(
            "Dataset status: No dataset loaded"
        )

    else:

        st.sidebar.success("Dataset loaded")
        st.sidebar.caption(metadata["filename"])

    st.sidebar.divider()

    st.sidebar.caption(f"Version {APP_VERSION}")

    st.sidebar.caption(
        "Independent portfolio prototype"
    )

    if selected_module == "Dashboard":
        render_dashboard()

    elif selected_module == "Data Import":
        render_data_import()

    elif selected_module == "Data Quality":
        render_data_quality()

    elif selected_module == "Distributive Trade":
        render_distributive_trade()

    elif selected_module == "Retail Trade Intelligence":
        render_retail_trade_intelligence()

    elif selected_module == "Business Register":
        render_business_register()

    elif selected_module == "Classification":
        render_classification()

    elif selected_module == "Statistical Reporting":
        render_statistical_reporting()

    st.divider()

    st.caption(
        f"SAStatFlow v{APP_VERSION} | "
        "Independent Statistical Data Management Prototype"
    )


def run_app() -> None:
    try:
        main()

    except Exception:
        error_reference = uuid.uuid4().hex[:10]

        LOGGER.exception(
            "Unhandled application exception. Reference=%s",
            error_reference,
        )

        st.error(
            "An unexpected application error occurred. "
            "Please retry the operation. "
            f"Support reference: {error_reference}"
        )


if __name__ == "__main__":
    run_app()
