"""
abcd Forms API - Image Service

Image extraction from uploaded files (PDF, DOCX) and Claude Vision analysis.
"""

import base64
import json
import logging
import tempfile
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Dict, Any, Optional

from ..models import FileData

logger = logging.getLogger(__name__)

# Thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=4)

# Claude model for image analysis (Haiku is faster and cheaper)
IMAGE_ANALYSIS_MODEL_ID = "anthropic.claude-3-haiku-20240307-v1:0"

# Import image extraction tools from the worker pipeline
try:
    from agents.form_generator.nodes.image_extractor import (
        extract_images_from_pdf,
        extract_images_from_docx,
    )

    IMAGE_TOOLS_AVAILABLE = True
except ImportError as e:
    logging.warning(f"Could not import image tools: {e}")
    IMAGE_TOOLS_AVAILABLE = False

# Bedrock client getter (will be set by main app)
_get_bedrock = None


def set_bedrock_getter(getter):
    """Set the function to get the Bedrock client."""
    global _get_bedrock
    _get_bedrock = getter


def extract_images_from_files_sync(files: List[FileData]) -> List[Dict[str, Any]]:
    """
    Extract images from uploaded files (synchronous).

    Returns list of extracted image metadata with base64-encoded image data.
    """
    if not IMAGE_TOOLS_AVAILABLE:
        logger.warning("Image tools not available, skipping extraction")
        return []

    extracted_images = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        images_dir = tmp_path / "images"
        images_dir.mkdir()

        for file_data in files:
            # Decode base64 content
            try:
                file_bytes = base64.b64decode(file_data.content_base64)
            except Exception as e:
                logger.warning(f"Failed to decode file {file_data.filename}: {e}")
                continue

            # Determine file extension
            ext = (
                file_data.filename.lower().split(".")[-1]
                if "." in file_data.filename
                else ""
            )
            if ext not in {"pdf", "docx"}:
                continue

            # Save to temp file
            temp_file = tmp_path / f"source.{ext}"
            temp_file.write_bytes(file_bytes)

            # Extract images
            try:
                if ext == "pdf":
                    images = extract_images_from_pdf(
                        str(temp_file), str(images_dir), dpi=150
                    )
                elif ext == "docx":
                    images = extract_images_from_docx(str(temp_file), str(images_dir))
                else:
                    images = []

                logger.info(f"Extracted {len(images)} images from {file_data.filename}")

                for img in images:
                    img_path = Path(img.get("local_path", ""))
                    if img_path.exists():
                        img_bytes = img_path.read_bytes()
                        img_b64 = base64.b64encode(img_bytes).decode()

                        img_ext = img_path.suffix.lower()
                        media_type = {
                            ".png": "image/png",
                            ".jpg": "image/jpeg",
                            ".jpeg": "image/jpeg",
                            ".gif": "image/gif",
                            ".webp": "image/webp",
                        }.get(img_ext, "image/png")

                        image_id = Path(img.get("filename", "")).stem
                        extracted_images.append(
                            {
                                "image_id": image_id,
                                "page": img.get("page"),
                                "width": img.get("width", 0),
                                "height": img.get("height", 0),
                                "bbox": img.get("bbox"),
                                "media_type": media_type,
                                "data_base64": img_b64,
                                "description": None,
                                "element_type": None,
                                "suggested_label": image_id,
                                "is_informational": True,
                            }
                        )
            except Exception as e:
                logger.warning(
                    f"Failed to extract images from {file_data.filename}: {e}"
                )
                continue

    return extracted_images


async def extract_images_from_files(files: List[FileData]) -> List[Dict[str, Any]]:
    """Extract images from files asynchronously."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        executor, lambda: extract_images_from_files_sync(files)
    )


def analyze_image_with_claude_sync(
    image_b64: str,
    media_type: str,
    form_fields: List[str],
    page_number: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Analyze a single image using Claude Vision to determine its purpose
    and which form field it should be attached to.

    Returns:
        Dictionary with analysis results
    """
    if _get_bedrock is None:
        return {"error": "Bedrock client not configured"}

    bedrock = _get_bedrock()

    # Build field list for matching
    field_list = (
        "\n".join(f"- {field}" for field in form_fields)
        if form_fields
        else "No fields available"
    )

    prompt = f"""Analyze this image extracted from a form document.

Context:
- Page: {page_number if page_number else 'Unknown'}
- Available form fields:
{field_list}

Please analyze the image and respond in JSON format:
{{
    "description": "Brief description of what this image shows (1-2 sentences)",
    "element_type": "One of: diagram, logo, signature_box, reference_image, instructional, decorative, photo, chart, form_header, icon, other",
    "suggested_label": "A short label suitable for the image field (e.g., 'Company Logo', 'Workflow Diagram')",
    "suggested_field_match": "The EXACT field name from the list above that this image best relates to, or null if none",
    "is_informational": true or false (true if users need to see this image to understand or fill the form)
}}

Respond ONLY with valid JSON, no other text."""

    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 1024,
        "temperature": 0.1,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_b64,
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    },
                ],
            }
        ],
    }

    try:
        response = bedrock.bedrock_runtime.invoke_model(
            modelId=IMAGE_ANALYSIS_MODEL_ID,
            body=json.dumps(body),
        )

        response_body = json.loads(response["body"].read())
        text_content = ""
        for block in response_body.get("content", []):
            if block.get("type") == "text":
                text_content += block.get("text", "")

        # Parse JSON response
        text_content = text_content.strip()
        if text_content.startswith("```json"):
            text_content = text_content[7:]
        if text_content.startswith("```"):
            text_content = text_content[3:]
        if text_content.endswith("```"):
            text_content = text_content[:-3]

        return json.loads(text_content.strip())

    except Exception as e:
        logger.error(f"Error analyzing image with Claude: {e}")
        return {
            "description": "Image analysis failed",
            "element_type": "other",
            "suggested_label": "Image",
            "suggested_field_match": None,
            "is_informational": True,
        }


def analyze_images_batch_sync(
    images: List[Dict[str, Any]],
    form_fields: List[str],
) -> List[Dict[str, Any]]:
    """
    Analyze multiple images and update them with Claude Vision analysis.
    """
    analyzed = []

    for img in images:
        analysis = analyze_image_with_claude_sync(
            image_b64=img.get("data_base64", ""),
            media_type=img.get("media_type", "image/png"),
            form_fields=form_fields,
            page_number=img.get("page"),
        )

        # Merge analysis into image metadata
        img_copy = img.copy()
        img_copy.update(
            {
                "description": analysis.get("description"),
                "element_type": analysis.get("element_type"),
                "suggested_label": analysis.get("suggested_label", img.get("image_id")),
                "suggested_field_match": analysis.get("suggested_field_match"),
                "is_informational": analysis.get("is_informational", True),
            }
        )
        analyzed.append(img_copy)

        logger.info(
            f"Analyzed image {img.get('image_id')}: {analysis.get('suggested_field_match')}"
        )

    return analyzed


async def analyze_images_with_claude(
    images: List[Dict[str, Any]],
    form_fields: List[str],
) -> List[Dict[str, Any]]:
    """Analyze images with Claude Vision asynchronously."""
    if not images:
        return []

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        executor, lambda: analyze_images_batch_sync(images, form_fields)
    )
