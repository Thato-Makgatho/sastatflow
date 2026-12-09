from __future__ import annotations

import os
import platform
import sys
import uuid

from importlib.metadata import (
    PackageNotFoundError,
    version,
)

from src.app_config import AppSettings


REQUIRED_RUNTIME_PACKAGES = (
    "streamlit",
    "pandas",
    "numpy",
    "plotly",
    "openpyxl",
    "xlsxwriter",
)


def validate_runtime(settings: AppSettings) -> dict:
    """Validate essential runtime requirements and log access."""

    if sys.version_info < (3, 10):
        raise RuntimeError(
            "SAStatFlow requires Python 3.10 or later."
        )

    if settings.max_upload_size_mb < 1:
        raise RuntimeError(
            "The maximum upload size must be positive."
        )

    packages = {}

    for package in REQUIRED_RUNTIME_PACKAGES:

        try:
            packages[package] = version(package)

        except PackageNotFoundError as exc:
            raise RuntimeError(
                f"Required runtime package is missing: {package}"
            ) from exc

    try:
        settings.log_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        probe = (
            settings.log_directory
            / f".startup_write_check_{uuid.uuid4().hex}"
        )

        probe.write_text(
            "SAStatFlow startup check",
            encoding="utf-8",
        )

    except OSError as exc:
        raise RuntimeError(
            "The application log directory is not writable."
        ) from exc

    finally:
        if "probe" in locals():
            try:
                probe.unlink(missing_ok=True)
            except OSError:
                pass

    return {
        "python": platform.python_version(),
        "platform": platform.system(),
        "runtime_packages": packages,
        "log_directory": str(settings.log_directory),
        "max_upload_size_mb": settings.max_upload_size_mb,
    }
