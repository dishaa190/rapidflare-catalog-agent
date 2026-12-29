"""Validate uploaded datasheets before passing them to ingestion."""

import subprocess
import sys
from pathlib import Path

from fastapi import HTTPException, UploadFile

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 50
TIMEOUT_SECONDS = 10


def validate_pdf(file: UploadFile) -> None:
    """Reject unsupported uploads and leave the stream ready for extraction."""
    # Reject empty and oversized uploads before invoking the PDF parser.
    size = file.size if file.size is not None else file.file.seek(0, 2)
    if size == 0:
        raise HTTPException(400, "File is empty")
    if size > MAX_BYTES:
        raise HTTPException(413, "PDF exceeds 5 MiB")

    # Rewind so extraction can read the same stream after validation.
    file.file.seek(0)
    data = file.file.read(size)
    file.file.seek(0)

    # Check the actual bytes because filenames and MIME types can be misleading.
    if not data.startswith(b"%PDF-"):
        raise HTTPException(415, "Expected a PDF file")
    if b"%%EOF" not in data[-1024:]:
        raise HTTPException(400, "PDF is incomplete or corrupted")

    # A separate process lets us stop a stalled parser after the time limit.
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve())],
            input=data, stdout=subprocess.PIPE, timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(422, "PDF validation exceeded 10 seconds") from None

    if result.returncode:
        raise HTTPException(400, "PDF is corrupted or unreadable")
    error = result.stdout.decode().strip()
    if error:
        raise HTTPException(413 if error.startswith("Too many pages") else 422, error)


def _inspect_pdf() -> str:
    """Run in the child process. An empty message means validation passed."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    from io import BytesIO

    has_text = False
    try:
        # Visit every page to catch later errors, stopping at the first excess page.
        for number, page in enumerate(extract_pages(BytesIO(sys.stdin.buffer.read())), 1):
            if number > MAX_PAGES:
                return f"Too many pages (maximum {MAX_PAGES})"
            # A non-empty PDF can contain only blank pages or scanned images.
            if any(isinstance(item, LTTextContainer) and item.get_text().strip()
                   for item in page):
                has_text = True
    except PDFPasswordIncorrect:
        return "PDF requires a password"
    return "" if has_text else "PDF contains no extractable text"


if __name__ == "__main__":
    print(_inspect_pdf())
