from io import BytesIO
from subprocess import TimeoutExpired

import pytest
from fastapi import HTTPException, UploadFile

from app.main import upload_pdf
from app.validation import MAX_BYTES


@pytest.mark.parametrize("data,status", [
    (b"", 400),
    (b"x" * (MAX_BYTES + 1), 413),
    (b"renamed text file", 415),
    (b"%PDF-1.4 truncated", 400),
    (b"%PDF-1.4 broken %%EOF", 400),
])
def test_invalid_upload(data, status):
    with pytest.raises(HTTPException) as error:
        upload_pdf(UploadFile(BytesIO(data), size=len(data), filename="test.pdf"))
    assert error.value.status_code == status


def test_timeout(monkeypatch):
    def stall(*args, **kwargs):
        raise TimeoutExpired("parser", 10)

    monkeypatch.setattr("app.validation.subprocess.run", stall)
    with pytest.raises(HTTPException, match="exceeded"):
        upload_pdf(UploadFile(BytesIO(b"%PDF-1.4 %%EOF")))
