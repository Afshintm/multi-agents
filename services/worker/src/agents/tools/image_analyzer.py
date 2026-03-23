"""
Image analysis using Claude Vision via AWS Bedrock.

Analyzes extracted images to determine their purpose, description,
and suggested placement in forms.
"""

import base64
import json
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)


# Model to use for image analysis (Haiku is faster and cheaper for this task)
IMAGE_ANALYSIS_MODEL_ID = "anthropic.claude-3-haiku-20240307-v1:0"


def analyze_image_with_claude(
    bedrock_runtime,
    image_path: str,
    page_number: Optional[int] = None,
    form_fields: Optional[List[str]] = None,
    model_id: str = IMAGE_ANALYSIS_MODEL_ID,
) -> Dict[str, Any]:
    """
    Analyze a single image using Claude Vision.

    Args:
        bedrock_runtime: Boto3 bedrock-runtime client
        image_path: Path to the image file
        page_number: Page number where image was found (for context)
        form_fields: List of form field labels for matching suggestions
        model_id: Claude model to use for analysis

    Returns:
        Dictionary with analysis results:
        - description: Brief description of the image
        - element_type: Type of form element (diagram, logo, etc.)
        - suggested_label: Suggested label for the image field
        - suggested_field_match: Which form field this relates to (if any)
        - is_informational: Whether users need to see this image
    """
    # Read and encode image
    image_path = Path(image_path)
    image_bytes = image_path.read_bytes()
    image_b64 = base64.b64encode(image_bytes).decode()

    # Determine media type
    ext = image_path.suffix.lower()
    media_type_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
    }
    media_type = media_type_map.get(ext, "image/png")

    # Build field list for matching
    field_list = ""
    if form_fields:
        field_list = "\n".join(f"- {field}" for field in form_fields)

    # Build prompt
    prompt = f"""Analyze this image extracted from a form document.

Context:
- Page: {page_number if page_number else 'Unknown'}
{f'- Available form fields:{chr(10)}{field_list}' if field_list else ''}

Please analyze the image and respond in JSON format:
{{
    "description": "Brief description of what this image shows (1-2 sentences)",
    "element_type": "One of: diagram, logo, signature_box, reference_image, instructional, decorative, photo, chart, form_header, icon, other",
    "suggested_label": "A short label suitable for the image field (e.g., 'Company Logo', 'Workflow Diagram')",
    "suggested_field_match": "If this image relates to a specific form field from the list above, which one? Otherwise null",
    "is_informational": true or false (true if users need to see this image to understand or fill the form, false for decorative elements like logos or borders)
}}

Only respond with the JSON object, no other text."""

    # Build request body for Claude with vision
    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 500,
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
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    }

    try:
        logger.info(f"Analyzing image: {image_path.name}")

        response = bedrock_runtime.invoke_model(
            modelId=model_id,
            body=json.dumps(body),
        )

        response_body = json.loads(response["body"].read())
        content = response_body.get("content", [{}])[0].get("text", "")

        # Parse JSON response
        try:
            # Handle potential markdown code blocks
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]

            analysis = json.loads(content.strip())
            logger.info(
                f"Analysis complete: {analysis.get('element_type', 'unknown')} - {analysis.get('suggested_label', 'no label')}"
            )
            return analysis

        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse Claude response as JSON: {e}")
            logger.debug(f"Raw response: {content}")
            return {
                "description": content[:200] if content else "Image from form",
                "element_type": "other",
                "suggested_label": "Image",
                "suggested_field_match": None,
                "is_informational": True,
            }

    except Exception as e:
        logger.error(f"Error analyzing image {image_path}: {e}")
        return {
            "description": "Could not analyze image",
            "element_type": "other",
            "suggested_label": "Image",
            "suggested_field_match": None,
            "is_informational": True,
        }


def analyze_images_batch(
    bedrock_runtime,
    images: List[Dict[str, Any]],
    form_json: Optional[Dict[str, Any]] = None,
    model_id: str = IMAGE_ANALYSIS_MODEL_ID,
) -> List[Dict[str, Any]]:
    """
    Analyze multiple images and add analysis results to each.

    Args:
        bedrock_runtime: Boto3 bedrock-runtime client
        images: List of image metadata dicts with 'local_path' key
        form_json: Optional form JSON to extract field labels for matching
        model_id: Claude model to use for analysis

    Returns:
        List of images with analysis fields added
    """
    # Extract form field labels for matching suggestions
    form_fields = []
    if form_json:
        for section in form_json.get("form_template", {}).get("sections", []):
            section_title = section.get("title", "Untitled Section")
            for field in section.get("fields", []):
                label = field.get("label", "Untitled")
                form_fields.append(f"{section_title} > {label}")

    analyzed_images = []

    for img in images:
        local_path = img.get("local_path")
        if not local_path or not Path(local_path).exists():
            logger.warning(f"Image file not found: {local_path}")
            analyzed_images.append(img)
            continue

        # Analyze the image
        analysis = analyze_image_with_claude(
            bedrock_runtime=bedrock_runtime,
            image_path=local_path,
            page_number=img.get("page"),
            form_fields=form_fields if form_fields else None,
            model_id=model_id,
        )

        # Merge analysis into image metadata
        analyzed_image = {**img, **analysis}
        analyzed_images.append(analyzed_image)

    logger.info(f"Analyzed {len(analyzed_images)} images")
    return analyzed_images


def get_field_labels_from_form(form_json: Dict[str, Any]) -> List[str]:
    """
    Extract field labels from form JSON for image matching.

    Args:
        form_json: Form JSON structure

    Returns:
        List of "Section > Field Label" strings
    """
    fields = []
    for section in form_json.get("form_template", {}).get("sections", []):
        section_title = section.get("title", "Untitled Section")
        for field in section.get("fields", []):
            label = field.get("label", "Untitled")
            fields.append(f"{section_title} > {label}")
    return fields
