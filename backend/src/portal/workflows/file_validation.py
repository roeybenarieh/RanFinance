"""Validate allowed file formats before accepting them for scanning."""

from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from portal.errors import PortalError

MAX_FILE_BYTES = 20_000_000
MAX_ARCHIVE_BYTES = 100_000_000
MIME_TYPES = {
    ".pdf": "application/pdf",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def validate_file(filename: str | None, content: bytes) -> tuple[str, str]:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if (
        not name
        or len(name) > 255
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
    ):
        raise PortalError(422, "INVALID_FILE", "Invalid filename.")
    suffix = PurePosixPath(name).suffix.casefold()
    if suffix not in MIME_TYPES:
        raise PortalError(
            422, "INVALID_FILE", "Only PDF, XLSX, CSV, and DOCX files are allowed."
        )
    if not content:
        raise PortalError(422, "INVALID_FILE", "The file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise PortalError(413, "FILE_TOO_LARGE", "Files may not exceed 20 MB.")
    try:
        if suffix == ".pdf":
            if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-4096:]:
                raise ValueError("Invalid PDF")
        elif suffix == ".csv":
            if b"\x00" in content:
                raise ValueError("Invalid CSV")
            content.decode("utf-8-sig")
        else:
            with ZipFile(BytesIO(content)) as archive:
                entries = archive.infolist()
                names = {entry.filename for entry in entries}
                required = (
                    "xl/workbook.xml" if suffix == ".xlsx" else "word/document.xml"
                )
                if (
                    len(entries) > 5000
                    or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_BYTES
                    or "[Content_Types].xml" not in names
                    or required not in names
                    or any(
                        entry.filename.startswith("/")
                        or ".." in PurePosixPath(entry.filename).parts
                        or entry.filename.casefold().endswith("vbaproject.bin")
                        or entry.flag_bits & 1
                        for entry in entries
                    )
                ):
                    raise ValueError("Invalid office document")
    except (BadZipFile, UnicodeDecodeError, ValueError) as exc:
        raise PortalError(
            422, "INVALID_FILE", "The file does not match its format."
        ) from exc
    return name, MIME_TYPES[suffix]
