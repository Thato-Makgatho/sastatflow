from __future__ import annotations

import logging

import pytest

from src.app_config import (
    AppSettings,
    load_settings,
)

from src.logging_config import configure_logging

from src.startup import validate_runtime

from src.ingestion.upload_validation import (
    validate_upload_metadata,
)


# ============================================================
# APPLICATION CONFIGURATION TESTS
# ============================================================

def test_default_configuration_uses_50mb(tmp_path):

    settings = load_settings(
        environ={},
        project_root=tmp_path,
    )

    assert settings.max_upload_size_mb == 50
    assert settings.log_level == "INFO"
    assert settings.log_directory == tmp_path / "logs"


def test_environment_configuration_is_respected(tmp_path):

    settings = load_settings(
        environ={
            "SASTATFLOW_MAX_UPLOAD_MB": "64",
            "SASTATFLOW_LOG_LEVEL": "DEBUG",
            "SASTATFLOW_LOG_DIR": "custom_logs",
        },
        project_root=tmp_path,
    )

    assert settings.max_upload_size_mb == 64
    assert settings.log_level == "DEBUG"
    assert settings.log_directory == tmp_path / "custom_logs"


@pytest.mark.parametrize(
    "value",
    ["abc", "0", "-2", "2048"],
)
def test_invalid_upload_configuration_is_rejected(
    tmp_path,
    value,
):

    with pytest.raises(ValueError):
        load_settings(
            environ={
                "SASTATFLOW_MAX_UPLOAD_MB": value,
            },
            project_root=tmp_path,
        )


def test_invalid_log_level_is_rejected(tmp_path):

    with pytest.raises(ValueError):

        load_settings(
            environ={
                "SASTATFLOW_LOG_LEVEL": "INVALID",
            },
            project_root=tmp_path,
        )


# ============================================================
# UPLOAD VALIDATION TESTS
# ============================================================

def test_csv_upload_is_accepted():

    extension = validate_upload_metadata(
        "retail_data.csv",
        1024,
        50,
    )

    assert extension == ".csv"


@pytest.mark.parametrize(
    "filename",
    [
        "data.xlsx",
        "data.xlsm",
    ],
)
def test_excel_uploads_are_accepted(filename):

    extension = validate_upload_metadata(
        filename,
        1024,
        50,
    )

    assert extension in {".xlsx", ".xlsm"}


def test_uppercase_extension_is_accepted():

    assert validate_upload_metadata(
        "RETAIL_DATA.CSV",
        1024,
        50,
    ) == ".csv"


def test_unsupported_extension_is_rejected():

    with pytest.raises(ValueError, match="Unsupported"):

        validate_upload_metadata(
            "data.exe",
            1024,
            50,
        )


def test_empty_upload_is_rejected():

    with pytest.raises(ValueError, match="empty"):

        validate_upload_metadata(
            "data.csv",
            0,
            50,
        )


def test_oversized_upload_is_rejected():

    with pytest.raises(ValueError, match="50 MB"):

        validate_upload_metadata(
            "data.csv",
            51 * 1024 * 1024,
            50,
        )


@pytest.mark.parametrize(
    "filename",
    [
        "../data.csv",
        r"..\data.csv",
        "folder/data.csv",
        "folder\\data.csv",
        " folder.csv",
        "folder.csv ",
        "data|file.csv",
        "data:file.csv",
    ],
)
def test_invalid_filenames_are_rejected(filename):

    with pytest.raises(ValueError):

        validate_upload_metadata(
            filename,
            1024,
            50,
        )


def test_oversized_filename_is_rejected():

    with pytest.raises(ValueError, match="too long"):

        validate_upload_metadata(
            ("a" * 256) + ".csv",
            1024,
            50,
        )


def test_boolean_file_size_is_rejected():

    with pytest.raises(ValueError):

        validate_upload_metadata(
            "data.csv",
            True,
            50,
        )


def test_invalid_upload_limit_is_rejected():

    with pytest.raises(ValueError):

        validate_upload_metadata(
            "data.csv",
            1024,
            0,
        )


# ============================================================
# LOGGING TESTS
# ============================================================

def test_rotating_logging_writes_application_log(tmp_path):

    settings = AppSettings(
        max_upload_size_mb=50,
        log_level="INFO",
        log_directory=tmp_path / "logs",
    )

    logger = configure_logging(
        settings,
        logger_name="sastatflow.test_logging",
    )

    try:

        logger.info("phase7_test_message")

        for handler in logger.handlers:
            handler.flush()

        log_file = (
            settings.log_directory / "sastatflow.log"
        )

        assert log_file.exists()

        assert "phase7_test_message" in (
            log_file.read_text(encoding="utf-8")
        )

    finally:

        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()


def test_logging_configuration_does_not_duplicate_handlers(
    tmp_path,
):

    settings = AppSettings(
        max_upload_size_mb=50,
        log_level="INFO",
        log_directory=tmp_path / "logs",
    )

    logger = configure_logging(
        settings,
        logger_name="sastatflow.test_idempotence",
    )

    try:

        first_count = len(logger.handlers)

        configure_logging(
            settings,
            logger_name="sastatflow.test_idempotence",
        )

        assert len(logger.handlers) == first_count

    finally:

        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()


# ============================================================
# STARTUP VALIDATION TESTS
# ============================================================

def test_startup_validation_returns_runtime_information(
    tmp_path,
):

    settings = AppSettings(
        max_upload_size_mb=50,
        log_level="INFO",
        log_directory=tmp_path / "logs",
    )

    diagnostics = validate_runtime(settings)

    assert diagnostics["python"]
    assert diagnostics["platform"]

    assert diagnostics["max_upload_size_mb"] == 50

    assert "streamlit" in diagnostics["runtime_packages"]
    assert "pandas" in diagnostics["runtime_packages"]
    assert "numpy" in diagnostics["runtime_packages"]

    assert settings.log_directory.exists()

    assert not list(
        settings.log_directory.glob(
            ".startup_write_check_*"
        )
    )


def test_startup_validation_creates_log_directory(tmp_path):

    log_directory = tmp_path / "new_logs"

    settings = AppSettings(
        max_upload_size_mb=50,
        log_level="INFO",
        log_directory=log_directory,
    )

    validate_runtime(settings)

    assert log_directory.is_dir()
