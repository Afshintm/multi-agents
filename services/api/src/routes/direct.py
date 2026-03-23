"""
abcd Forms API - Direct Mode Routes

Synchronous form generation/refinement endpoints.
Form generation uses the worker pipeline (Textract + image extraction + Claude).
"""

import asyncio
import json
import logging
from typing import Dict, Any, List
from fastapi import APIRouter, HTTPException

from ..models import GenerateRequest, RefineRequest, FormResponse
from ..services.claude_service import refine_form
from ..services.worker_pipeline_service import upload_files_and_run_pipeline
from ..config import settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["direct"])


def _file_data_to_tuples(files: List) -> List[tuple]:
    """Convert FileData list to (filename, bytes) tuples."""
    result = []
    for f in files:
        import base64

        content = base64.b64decode(f.content_base64) if f.content_base64 else b""
        result.append((f.filename, content))
    return result


def _images_for_ui_response(
    extracted_images: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Ensure extracted_images include presigned_url for UI display.
    Worker pipeline already maps to UI format; add data_url alias for compatibility.
    """
    result = []
    for img in extracted_images:
        out = dict(img)
        # UI uses data_url or presigned_url for display
        if out.get("presigned_url") and not out.get("data_url"):
            out["data_url"] = out["presigned_url"]
        result.append(out)
    return result


@router.post("/generate", response_model=FormResponse)
async def generate_form_endpoint(req: GenerateRequest) -> FormResponse:
    """
    Generate a form from uploaded files (DIRECT MODE).

    Uses the worker pipeline: upload to S3 → Textract → image extraction → Claude.
    Images are extracted from PDFs, merged into the prompt, and Claude embeds them
    as label fields with presigned S3 URLs.
    """
    try:
        if not req.files:
            raise HTTPException(status_code=400, detail="No files provided")

        if not settings.s3_bucket:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket not configured (UPLOAD_BUCKET). Required for form generation.",
            )

        files_tuples = _file_data_to_tuples(req.files)
        customer_id = req.customer_id or "default"
        user_id = req.user_id or "default"

        # Run worker pipeline in thread pool (blocking)
        form_json, extracted_images, error = await asyncio.to_thread(
            upload_files_and_run_pipeline,
            files=files_tuples,
            bucket=settings.s3_bucket,
            customer_id=customer_id,
            user_id=user_id,
        )

        if error:
            return FormResponse(
                success=False,
                error=error,
                message=error,
            )

        if not form_json:
            return FormResponse(
                success=False,
                error="Form generation produced no output",
                message="The pipeline completed but no valid form JSON was generated.",
            )

        images_for_response = _images_for_ui_response(extracted_images)

        title = (
            form_json.get("title", "Untitled")
            if isinstance(form_json, dict)
            else "Untitled"
        )
        return FormResponse(
            success=True,
            form=form_json,
            message=f"Successfully generated form: {title}",
            extracted_images=images_for_response if images_for_response else None,
        )
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse form JSON: {e}")
        return FormResponse(
            success=False,
            error=f"Failed to parse AI response as valid JSON: {str(e)}",
            message="The AI returned an invalid response. Please try again.",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error generating form: {e}")
        return FormResponse(
            success=False,
            error=str(e),
            message="Failed to generate form",
        )


@router.post("/refine", response_model=FormResponse)
async def refine_form_endpoint(req: RefineRequest) -> FormResponse:
    """
    Refine an existing form based on user request (DIRECT MODE).

    The Bedrock call runs in a thread pool to not block the event loop.
    """
    try:
        if not req.current_form:
            raise HTTPException(status_code=400, detail="No current form provided")
        if not req.user_prompt:
            raise HTTPException(status_code=400, detail="No user prompt provided")

        updated_form = await refine_form(req.current_form, req.user_prompt)

        return FormResponse(
            success=True,
            form=updated_form,
            message=f"Form updated based on: {req.user_prompt[:50]}...",
        )
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude response as JSON: {e}")
        return FormResponse(
            success=False,
            error=f"Failed to parse AI response as valid JSON: {str(e)}",
            message="The AI returned an invalid response. Please try again.",
        )
    except Exception as e:
        logger.exception(f"Error refining form: {e}")
        return FormResponse(
            success=False,
            error=str(e),
            message="Failed to refine form",
        )
