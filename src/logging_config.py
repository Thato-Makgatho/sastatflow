from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.app_config import AppSettings


def configure_logging(
    settings: AppSettings,
    logger_name: str = "sastatflow",
) -> logging.Logger:
    """Configure idempotent rotating application logging."""

    settings.log_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    log_file = (
        settings.log_directory / "sastatflow.log"
    ).resolve()

    logger = logging.getLogger(logger_name)

    logger.setLevel(
        getattr(logging, settings.log_level)
    )

    logger.propagate = False

    existing_handler = None

    for handler in list(logger.handlers):

        if not getattr(
            handler,
            "_sastatflow_managed",
            False,
        ):
            continue

        handler_file = Path(
            handler.baseFilename
        ).resolve()

        if handler_file == log_file:
            existing_handler = handler
        else:
            logger.removeHandler(handler)
            handler.close()

    if existing_handler is None:

        handler = RotatingFileHandler(
            log_file,
            maxBytes=2 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
            delay=True,
        )

        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)s | "
                "%(name)s | %(message)s"
            )
        )

        handler._sastatflow_managed = True
        logger.addHandler(handler)

    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Retrieve a named SAStatFlow logger."""

    if not name:
        return logging.getLogger("sastatflow")

    return logging.getLogger(
        f"sastatflow.{name}"
    )
