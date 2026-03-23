"""
Textract node (branches by file type; minimal, focused I/O).

Responsibilities:
- If validation_errors already exist, do nothing
- For PDFs: run StartDocumentAnalysis (async path via provider) and normalize
- For images (png/jpg/jpeg): run AnalyzeDocument (sync) and normalize
- For DOCX: not supported by Textract; require prior conversion to PDF

Notes:
- Prefer the async API for PDFs directly to avoid needless sync failures.
- DOCX→PDF conversion is handled earlier by the convert node.
"""

import logging

# Configure logging
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

from typing import Optional, Dict, Any
from agents.form_generator.state import FormGeneratorState
from common.providers.textract import get_textract_client
from common.providers.s3 import get_s3_client


def _file_ext(key: Optional[str]) -> Optional[str]:
    """
    Extract a lowercase file extension from the S3 object key.
    """
    if not key:
        return None
    lower = key.lower()
    if "." not in lower:
        return None
    return lower.rsplit(".", 1)[-1]


def _upload_original_textract_to_s3(
    state: FormGeneratorState, textract_data: Dict[str, Any]
) -> None:
    """
    Upload the original textract JSON to S3 immediately after extraction.
    """
    original_key = (
        f"{state.customer_id}/{state.user_id}/{state.job_id}/textract/original.json"
    )
    original_uri = f"s3://{state.s3_bucket}/{original_key}"

    s3_client = get_s3_client(bucket_name=state.s3_bucket)
    success = s3_client.upload_json(obj=textract_data, s3_key=original_key, indent=2)

    if success:
        logger.info(f"✓ Original textract uploaded to: {original_uri}")
        state.messages.append(f"Original textract uploaded to: {original_uri}")
    else:
        logger.error(f"✗ Failed to upload original textract to: {original_uri}")
        state.messages.append(f"Failed to upload original textract to: {original_uri}")


def textract_input(state: FormGeneratorState) -> FormGeneratorState:
    """
    Run AWS Textract depending on input type:
    - PDF: StartDocumentAnalysis (async, via provider wrapper)
    - PNG/JPG/JPEG: AnalyzeDocument (sync, via provider wrapper)
    - DOCX: not supported; requires prior conversion to PDF
    """

    logger.info("Textract Input: Starting Textract input for state")
    if state.validation_errors:
        logger.info("Textract Input: Validation errors found, returning state")
        return state

    bucket = state.s3_bucket
    key = state.s3_key
    if not bucket or not key:
        logger.error("Textract Input: Missing input for Textract (bucket/key).")
        state.validation_errors = "Missing input for Textract (bucket/key)."
        return state

    ext = _file_ext(key)
    if not ext:
        logger.error("Textract Input: Unable to determine file extension for Textract.")
        state.validation_errors = "Unable to determine file extension for Textract."
        return state

    client = get_textract_client()
    # Trace which object we're about to process
    state.messages.append(f"Textract using bucket={bucket}, key={key}, ext={ext}")

    if ext == "pdf":
        # PDFs: use async StartDocumentAnalysis directly for robustness on multi-page docs.
        try:
            logger.info(f"Textract using bucket={bucket}, key={key}, ext={ext}")
            normalized = client.extract_pdf_to_schema(bucket, key)
            state.textract_normalized = normalized
            # Upload original textract to S3 immediately
            _upload_original_textract_to_s3(state, normalized)
            page_count = len(normalized.get("pages", []))
            state.messages.append(
                f"Textract completed for PDF via StartDocumentAnalysis ({page_count} page(s))."
            )
            logger.info("=== TEXTRACT NODE COMPLETED SUCCESSFULLY, RETURNING STATE ===")
            return state
        except Exception as e:
            logger.error(f"Textract Input: Error starting Textract for PDF: {e}")
            state.validation_errors = f"Textract PDF error: {e}"
            return state

    if ext in {"png", "jpg", "jpeg"}:
        try:
            logger.info(f"Textract Input: Starting Textract for image .{ext}")
            normalized = client.analyze_image_to_schema(bucket, key)
            state.textract_normalized = normalized
            # Upload original textract to S3 immediately
            _upload_original_textract_to_s3(state, normalized)
            state.messages.append(f"Textract completed for image .{ext}.")
            return state
        except Exception as e:
            logger.error(
                f"Textract Input: Error starting Textract for image .{ext}: {e}"
            )
            state.validation_errors = f"Textract image error: {e}"
            return state

    if ext == "docx":
        logger.info(
            "Textract Input: DOCX is not supported by Textract. Convert to PDF first."
        )
        state.messages.append(
            "DOCX is not supported by Textract. Convert to PDF first."
        )
        return state

    logger.error(f"Textract Input: Textract not implemented for .{ext}")
    state.validation_errors = f"Textract not implemented for .{ext}"
    return state
