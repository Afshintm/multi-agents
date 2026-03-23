"""
Conversion node (DOCX -> PDF), best-effort, isolated responsibility.

Responsibilities:
- If input is .docx: download from S3, convert to PDF, upload PDF to S3
- Update state.s3_key and state.original_form_s3_uri to point to the new PDF
- Append concise messages; fail gracefully when converters are unavailable

Converters tried (in order):
- LibreOffice (soffice --headless) if available
- docx2pdf (if installed and supported on the host)

Out of scope:
- Non-DOCX inputs (no-op)
- Textract calls
"""

from __future__ import annotations

import subprocess
import shutil
from pathlib import Path
from typing import Optional

import logging

# Configure logging
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

from agents.form_generator.state import FormGeneratorState
from common.providers import S3Client, get_s3_client


def _file_ext(key: Optional[str]) -> Optional[str]:
    if not key:
        return None
    lower = key.lower()
    if "." not in lower:
        return None
    return lower.rsplit(".", 1)[-1]


def _convert_with_soffice(input_docx: Path, output_dir: Path) -> Optional[Path]:
    """
    Try converting using LibreOffice headless.
    Returns the output PDF path if successful, else None.
    """
    if not shutil.which("soffice"):
        return None
    try:
        subprocess.run(
            [
                "soffice",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(output_dir),
                str(input_docx),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        pdf_path = output_dir / (input_docx.stem + ".pdf")
        return pdf_path if pdf_path.exists() else None
    except Exception:
        return None


def convert_input(state: FormGeneratorState) -> FormGeneratorState:
    """
    If input is DOCX, convert to PDF and update state to point to the PDF.
    Otherwise no-op.
    """
    if state.validation_errors:
        return state

    bucket = state.s3_bucket
    key = state.s3_key
    original_file_name = state.original_file_name

    if not bucket or not key:
        logger.error("Convert Input: Missing input for conversion (bucket/key).")
        state.validation_errors = "Missing input for conversion (bucket/key)."
        return state

    ext = _file_ext(key)
    if ext != "docx":
        logger.error(f"Convert Input: Input is not DOCX (ext={ext}).")
        state.messages.append("Convert node: no-op (input is not DOCX).")
        return state

    s3 = get_s3_client(bucket_name=bucket)
    # download from s3 key to a the root of repository/ downloaded folder.it also must work in worker container
    local_docx = Path("downloaded", original_file_name)
    s3.download_file(key, str(local_docx))
    logger.info(f"Convert Input: Downloaded DOCX from S3: {key} to {local_docx}")

    # Try converters
    output_pdf = _convert_with_soffice(local_docx, Path("downloaded"))

    if output_pdf is None or not output_pdf.exists():
        logger.error(
            "Convert Input: DOCX→PDF conversion failed: no converter available or conversion error (e.g. run in Docker or install LibreOffice for DOCX)."
        )
        state.validation_errors = (
            "DOCX conversion failed: no converter available. Use Docker (API image has LibreOffice) or upload a PDF/PNG when running locally."
        )
        return state

    original_file_name_without_extension = original_file_name.split(".")[0]
    key_folder = key.split("/")[:-1]
    key_folder_str = "/".join(key_folder)
    new_key = f"{key_folder_str}/{original_file_name_without_extension}.pdf"

    # Upload PDF to S3
    uploaded = s3.upload_file(str(output_pdf), new_key)
    if not uploaded:
        logger.error(f"Convert Input: Failed to upload converted PDF to S3: {new_key}.")
        state.validation_errors = "Failed to upload converted PDF to S3."
        return state
    logger.info(f"Convert Input: Uploaded converted PDF {output_pdf} to S3: {new_key}.")
    state.messages.append(
        f"DOCX converted to PDF and uploaded to s3://{bucket}/{new_key}."
    )
    state.s3_key = new_key
    state.original_form_s3_uri = S3Client.build_s3_uri(bucket, new_key)
    state.docx_conversion_required = False  # Reset flag after successful conversion
    return state
