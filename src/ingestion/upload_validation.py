from __future__ import annotations

from pathlib import PureWindowsPath


SUPPORTED_EXTENSIONS = {
    ".csv",
    ".xlsx",
    ".xlsm",
}


def validate_upload_metadata(
    filename: str,
    size_bytes: int,
    max_upload_size_mb: int,
) -> str:
    """Validate upload metadata before reading file contents."""

    if not isinstance(filename, str) or not filename:
        raise ValueError(
            "A valid filename is required."
        )

    if len(filename) > 255:
        raise ValueError(
            "The filename is too long."
        )

    if filename.strip() != filename:
        raise ValueError(
            "The filename cannot begin or end with whitespace."
        )

    invalid_characters = '<>:"|?*'

    if (
        "/" in filename
        or "\\" in filename
        or any(
            ord(character) < 32 or ord(character) == 127
            for character in filename
        )
        or any(
            character in invalid_characters
            for character in filename
        )
    ):
        raise ValueError(
            "The filename contains invalid characters."
        )

    if filename in {".", ".."}:
        raise ValueError(
            "The filename is invalid."
        )

    if isinstance(size_bytes, bool) or not isinstance(
        size_bytes,
        int,
    ):
        raise ValueError(
            "The uploaded file size is invalid."
        )

    if size_bytes <= 0:
        raise ValueError(
            "The selected file is empty."
        )

    if (
        isinstance(max_upload_size_mb, bool)
        or not isinstance(max_upload_size_mb, int)
        or max_upload_size_mb < 1
    ):
        raise ValueError(
            "The configured upload limit is invalid."
        )

    extension = PureWindowsPath(
        filename
    ).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            "Unsupported file format. "
            "Select CSV, XLSX or XLSM."
        )

    maximum_bytes = (
        max_upload_size_mb * 1024 * 1024
    )

    if size_bytes > maximum_bytes:
        raise ValueError(
            f"The file exceeds the {max_upload_size_mb} MB upload limit."
        )

    return extension
