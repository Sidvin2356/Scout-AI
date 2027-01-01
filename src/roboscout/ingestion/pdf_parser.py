"""Local PDF text extraction for resume.pdf."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from pypdf import PdfReader

from roboscout.security.hashing import compute_file_sha256


def extract_text_from_pdf(pdf_path: Path | str) -> Tuple[str, str]:
    """Extract plain text and SHA-256 hash from a local PDF file.

    Returns:
        (extracted_text, sha256_hex)
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"Resume PDF not found at: {path}")

    sha256 = compute_file_sha256(path) or ""
    reader = PdfReader(str(path))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        content = page.extract_text() or ""
        cleaned = content.strip()
        if cleaned:
            pages.append(f"--- Page {idx} ---\n{cleaned}")
    full_text = "\n\n".join(pages).strip()
    if not full_text:
        raise ValueError(f"No readable text could be extracted from {path}")
    return full_text, sha256
