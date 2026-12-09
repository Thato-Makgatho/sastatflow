from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppSettings:
    """Validated application-wide configuration."""

    max_upload_size_mb: int
    log_level: str
    log_directory: Path


def load_settings(
    environ: Mapping[str, str] | None = None,
    project_root: Path | None = None,
) -> AppSettings:
    """Load and validate SAStatFlow application settings."""

    env = os.environ if environ is None else environ

    root = (
        Path(project_root).expanduser().resolve()
        if project_root is not None
        else Path(__file__).resolve().parents[1]
    )

    raw_size = env.get("SASTATFLOW_MAX_UPLOAD_MB", "50")

    try:
        max_size = int(raw_size)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "SASTATFLOW_MAX_UPLOAD_MB must be an integer."
        ) from exc

    if not 1 <= max_size <= 1024:
        raise ValueError(
            "Maximum upload size must be between 1 and 1024 MB."
        )

    log_level = str(
        env.get("SASTATFLOW_LOG_LEVEL", "INFO")
    ).strip().upper()

    allowed_levels = {
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    }

    if log_level not in allowed_levels:
        raise ValueError(
            f"Unsupported logging level: {log_level}"
        )

    configured_directory = env.get("SASTATFLOW_LOG_DIR")

    if configured_directory:
        log_directory = Path(
            configured_directory
        ).expanduser()

        if not log_directory.is_absolute():
            log_directory = root / log_directory
    else:
        log_directory = root / "logs"

    return AppSettings(
        max_upload_size_mb=max_size,
        log_level=log_level,
        log_directory=log_directory.resolve(),
    )
