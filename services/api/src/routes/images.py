"""
abcd Forms API - Image Handling Routes

Endpoints for image management (presigned URLs, assignment, removal).
"""

import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any
from fastapi import APIRouter, HTTPException

from ..models import (
    GetPresignedUrlRequest,
    GetPresignedUrlResponse,
    AssignImageRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["images"])

# Thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=4)

# AWS client getter (will be set by main app)
_get_s3 = None


def set_s3_client_getter(s3_getter):
    """Set function to get S3 client."""
    global _get_s3
    _get_s3 = s3_getter


async def _run_in_executor(func, *args, **kwargs):
    """Run a blocking function in the thread pool executor."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(executor, lambda: func(*args, **kwargs))


def _parse_s3_uri(s3_uri: str) -> tuple:
    """Parse S3 URI into bucket and key."""
    if s3_uri.startswith("s3://"):
        parts = s3_uri[5:].split("/", 1)
        bucket = parts[0]
        key = parts[1] if len(parts) > 1 else ""
        return bucket, key
    return None, None


@router.post("/get-presigned-url", response_model=GetPresignedUrlResponse)
async def get_presigned_url(req: GetPresignedUrlRequest) -> GetPresignedUrlResponse:
    """
    Generate a presigned URL for downloading an S3 object.

    Used to get temporary URLs for extracted images.
    """
    try:
        bucket, key = _parse_s3_uri(req.s3_uri)
        if not bucket or not key:
            raise HTTPException(status_code=400, detail=f"Invalid S3 URI: {req.s3_uri}")

        s3 = _get_s3()

        url = await _run_in_executor(
            lambda: s3.s3_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": key},
                ExpiresIn=req.expires_in_seconds,
            )
        )

        return GetPresignedUrlResponse(
            url=url, expires_in_seconds=req.expires_in_seconds
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error generating presigned URL: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/assign-image")
async def assign_image_to_field(req: AssignImageRequest) -> Dict[str, Any]:
    """
    Assign an extracted image to a form field or insert as a new image field.

    This endpoint modifies the form JSON to add an image field or attach
    an image to an existing field.
    """
    try:
        form_json = req.form_json

        # Validate section exists
        sections = form_json.get("form_template", {}).get("sections", [])
        if req.section_index < 0 or req.section_index >= len(sections):
            raise HTTPException(
                status_code=400, detail=f"Invalid section_index: {req.section_index}"
            )

        section = sections[req.section_index]
        fields = section.get("fields", [])

        if req.insert_as_new_field:
            # Create a new image field
            if req.insert_after_sort_order is not None:
                new_sort_order = req.insert_after_sort_order + 1
                # Shift existing fields with higher sort_order
                for field in fields:
                    if field.get("sort_order", 0) >= new_sort_order:
                        field["sort_order"] = field.get("sort_order", 0) + 1
            else:
                # Add at the end
                max_sort_order = max(
                    (f.get("sort_order", 0) for f in fields), default=0
                )
                new_sort_order = max_sort_order + 1

            new_field = {
                "sort_order": new_sort_order,
                "name": None,
                "label": req.suggested_label or "Image",
                "type": "image",
                "required": False,
                "read_only": True,
                "info": "",
                "help_text": "",
                "help_tip": "",
                "settings": {
                    "image_id": req.image_id,
                    "s3_uri": req.s3_uri,
                    "alt_text": req.alt_text or req.suggested_label or "",
                    "width": req.width,
                    "height": req.height,
                },
                "options": [],
            }

            fields.append(new_field)
            section["fields"] = sorted(fields, key=lambda x: x.get("sort_order", 0))

            logger.info(
                f"Inserted new image field '{req.suggested_label}' in section {req.section_index}"
            )

        else:
            # Attach image to existing field
            if (
                req.field_index is None
                or req.field_index < 0
                or req.field_index >= len(fields)
            ):
                raise HTTPException(
                    status_code=400, detail=f"Invalid field_index: {req.field_index}"
                )

            field = fields[req.field_index]
            if field.get("settings") is None:
                field["settings"] = {}

            field["settings"]["attached_image"] = {
                "image_id": req.image_id,
                "s3_uri": req.s3_uri,
                "alt_text": req.alt_text or "",
                "width": req.width,
                "height": req.height,
            }

            logger.info(
                f"Attached image to field '{field.get('label')}' in section {req.section_index}"
            )

        return {
            "success": True,
            "form_json": form_json,
            "message": "Image assigned successfully",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error assigning image: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/remove-image")
async def remove_image_from_field(
    form_json: Dict[str, Any],
    section_index: int,
    field_index: int,
    remove_field: bool = False,
) -> Dict[str, Any]:
    """
    Remove an image from a form field or remove the entire image field.
    """
    try:
        sections = form_json.get("form_template", {}).get("sections", [])
        if section_index < 0 or section_index >= len(sections):
            raise HTTPException(
                status_code=400, detail=f"Invalid section_index: {section_index}"
            )

        section = sections[section_index]
        fields = section.get("fields", [])

        if field_index < 0 or field_index >= len(fields):
            raise HTTPException(
                status_code=400, detail=f"Invalid field_index: {field_index}"
            )

        field = fields[field_index]

        if remove_field:
            if field.get("type") != "image":
                raise HTTPException(
                    status_code=400,
                    detail="Cannot remove non-image field with remove_field=True",
                )
            fields.pop(field_index)
            logger.info(f"Removed image field at index {field_index}")
        else:
            if field.get("settings") and "attached_image" in field["settings"]:
                del field["settings"]["attached_image"]
                logger.info(f"Removed attached image from field '{field.get('label')}'")

        return {
            "success": True,
            "form_json": form_json,
            "message": "Image removed successfully",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error removing image: {e}")
        raise HTTPException(status_code=500, detail=str(e))
