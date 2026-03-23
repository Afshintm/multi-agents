"""
abcd Forms API - Worker Pipeline Service

Invokes the form generator worker pipeline (Textract + image extraction + Claude)
for synchronous form generation. Uploads files to S3 and runs the pipeline in-process.
"""

import json
import logging
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)

executor = ThreadPoolExecutor(max_workers=2)

# Lazy init for worker - we add paths on first use
_worker_initialized = False


def _ensure_worker_paths() -> None:
    """Add worker and packages to sys.path for importing run_form_generator_agent."""
    global _worker_initialized
    if _worker_initialized:
        return

    # Resolve project root: walk up from this file until we find packages/common
    # __file__ = services/api/src/services/worker_pipeline_service.py
    current = Path(__file__).resolve().parent
    project_root = None
    for _ in range(8):  # max 8 levels up
        if (current / "packages" / "common").exists():
            project_root = current
            break
        if (current / "packages").exists() and (
            current / "services" / "worker"
        ).exists():
            project_root = current
            break
        current = current.parent

    if not project_root:
        raise RuntimeError(
            "Could not find project root (packages/common or services/worker)"
        )

    worker_src = project_root / "services" / "worker" / "src"
    packages_dir = project_root / "packages"

    for path in [str(worker_src), str(project_root), str(packages_dir)]:
        if path not in sys.path:
            sys.path.insert(0, path)

    _worker_initialized = True


def _map_extracted_images_for_response(
    images: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """
    Map worker's extracted_images format to API/UI format.

    Worker format: filename, s3_url, s3_key, page, bbox, width, height, image_index
    UI format: image_id, presigned_url/data_url, suggested_label, is_informational, page, width, height
    """
    if not images:
        return []

    result = []
    for img in images:
        filename = img.get("filename", "unknown")
        # Use filename stem as image_id (e.g. page1_img0)
        image_id = Path(filename).stem if filename else f"img_{len(result)}"
        result.append(
            {
                "image_id": image_id,
                "presigned_url": img.get("s3_url"),
                "s3_uri": img.get("s3_uri"),
                "page": img.get("page"),
                "width": img.get("width", 0),
                "height": img.get("height", 0),
                "description": None,
                "element_type": None,
                "suggested_label": image_id.replace("_", " ").title(),
                "suggested_field_match": None,
                "is_informational": True,
            }
        )
    return result


def _parse_form_json(llm_response: Optional[str]) -> Optional[Dict[str, Any]]:
    """Parse llm_response string into form JSON."""
    if not llm_response or not llm_response.strip():
        return None

    text = llm_response.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        parsed = json.loads(text)
        # LLM sometimes wraps the form object in an array
        if (
            isinstance(parsed, list)
            and len(parsed) == 1
            and isinstance(parsed[0], dict)
        ):
            parsed = parsed[0]
        if not isinstance(parsed, dict):
            logger.warning(f"Expected dict from LLM, got {type(parsed).__name__}")
            return None
        return parsed
    except json.JSONDecodeError as e:
        logger.warning(f"Failed to parse form JSON: {e}")
        return None


def run_form_generation_sync(
    bucket: str,
    s3_key: str,
    original_filename: str,
    customer_id: str = "default",
    user_id: str = "default",
    job_id: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Run the form generator pipeline synchronously.

    Args:
        bucket: S3 bucket name
        s3_key: S3 key of the uploaded file (PDF or DOCX)
        original_filename: Original file name (e.g. document.pdf)
        customer_id: Customer identifier
        user_id: User identifier
        job_id: Optional job ID (generated if not provided)

    Returns:
        Tuple of (form_json, extracted_images, error_message)
    """
    import os

    _ensure_worker_paths()

    from agents.form_generator.graph import run_form_generator_agent

    job_id = job_id or str(uuid.uuid4())
    original_form_s3_uri = f"s3://{bucket}/{s3_key}"

    orig_cwd = os.getcwd()
    try:
        final_state = run_form_generator_agent(
            customer_id=customer_id,
            user_id=user_id,
            job_id=job_id,
            original_form_s3_uri=original_form_s3_uri,
            s3_bucket=bucket,
            s3_key=s3_key,
            original_file_name=original_filename,
        )

        # LangGraph may return dict or state object
        val_errors = (
            final_state.get("validation_errors")
            if isinstance(final_state, dict)
            else getattr(final_state, "validation_errors", None)
        )
        llm_resp = (
            final_state.get("llm_response")
            if isinstance(final_state, dict)
            else getattr(final_state, "llm_response", None)
        )
        ext_imgs = (
            final_state.get("extracted_images")
            if isinstance(final_state, dict)
            else getattr(final_state, "extracted_images", None)
        )

        if val_errors:
            return None, [], str(val_errors)

        form_json = _parse_form_json(llm_resp)
        extracted_images = _map_extracted_images_for_response(ext_imgs)

        return form_json, extracted_images, None

    except Exception as e:
        logger.exception(f"Form generation failed: {e}")
        return None, [], str(e)
    finally:
        os.chdir(orig_cwd)


def upload_files_and_run_pipeline(
    files: List[Tuple[str, bytes]],
    bucket: str,
    customer_id: str = "default",
    user_id: str = "default",
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Upload files to S3 and run the form generator pipeline.

    Supports single PDF or DOCX file. Multiple files: use the first one.

    Returns:
        Tuple of (form_json, extracted_images, error_message)
    """
    import tempfile

    if not files:
        return None, [], "No files provided"

    filename, file_bytes = files[0]
    job_id = str(uuid.uuid4())
    s3_key = f"{customer_id}/{user_id}/{job_id}/original/{filename}"

    # Get S3 client and upload
    from common.providers import get_s3_client

    s3 = get_s3_client(bucket_name=bucket)

    with tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        success = s3.upload_file(tmp_path, s3_key)
        if not success:
            return None, [], "Failed to upload file to S3"
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    return run_form_generation_sync(
        bucket=bucket,
        s3_key=s3_key,
        original_filename=filename,
        customer_id=customer_id,
        user_id=user_id,
        job_id=job_id,
    )
