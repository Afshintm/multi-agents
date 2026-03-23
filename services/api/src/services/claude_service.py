"""
abcd Forms API - Claude Service

Claude/Bedrock integration for form generation and refinement.
"""

import copy
import json
import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Dict, Any

from ..models import FileData
from .image_service import extract_images_from_files

logger = logging.getLogger(__name__)

# Thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=4)


# ═══════════════════════════════════════════════════════════════════════════════
# Prompts
# ═══════════════════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """You are a helpful AI assistant that generates JSON forms from documents.
You analyze document images or PDFs and extract all form fields, sections, and structure into a specific JSON format.
Always output valid JSON that matches the required schema exactly."""

# Paths to schema and templates
_schema_path = (
    Path(__file__).parent.parent.parent.parent
    / "packages"
    / "common"
    / "schema"
    / "json_schema.json"
)
_templates_path = (
    Path(__file__).parent.parent.parent.parent
    / "packages"
    / "common"
    / "schema"
    / "json_templates"
)


def load_example_templates(limit: int = 2) -> List[Dict[str, Any]]:
    """Load example form templates from the schema directory."""
    examples = []
    if _templates_path.exists():
        template_files = list(_templates_path.glob("*.json"))[:limit]
        for f in template_files:
            try:
                with open(f) as fp:
                    examples.append(json.load(fp))
            except Exception:
                pass
    return examples


def format_examples_for_prompt(examples: List[Dict[str, Any]]) -> str:
    """Format example templates for inclusion in prompt."""
    if not examples:
        return ""
    formatted = []
    for i, ex in enumerate(examples, 1):
        # Only include relevant parts to save tokens
        subset = {
            "title": ex.get("title"),
            "category": ex.get("category"),
            "description": ex.get("description"),
            "form_template": ex.get("form_template"),
        }
        formatted.append(f"Example {i}:\n{json.dumps(subset, indent=2)}")
    return "\n\n".join(formatted)


def build_generation_prompt(examples_json: str = "") -> str:
    """Build the prompt for form generation."""
    return f"""Analyze the document(s) provided and generate a JSON form representation.

IMPORTANT: Your response must be ONLY valid JSON, no markdown code blocks or explanations.

The JSON must follow this structure:
{{
  "title": "Form Title",
  "category": {{"title": "Category Name"}},
  "description": "Form description or null",
  "form_template": {{
    "title": "Form Title",
    "description": null,
    "sections": [
      {{
        "title": "Section Title",
        "sort_order": 1,
        "fields": [
          {{
            "sort_order": 1,
            "label": "Field Label",
            "type": "single_text",
            "required": true,
            "read_only": false,
            "help_text": "",
            "help_tip": "",
            "info": null,
            "name": null,
            "settings": null,
            "options": []
          }}
        ]
      }}
    ]
  }}
}}

Field types: single_text, textArea, number, email, name, address, radio, checkbox, file, label, link, date, expiry_date, image

Date field rules:
- Use "date" for any date input field (e.g. Date of Birth, start date, meeting date, today's date, completion date).
- Use "expiry_date" only when the field specifically asks for an expiry/expiration date (e.g. visa expiry, licence expiry, card expiry).
- NEVER use "single_text" for date fields. If the original form shows a date as a text box or separate DD/MM/YYYY boxes, still use "date".

Label rules:
- Do NOT include asterisks (*) or other required-field markers in the "label" text. Use "required": true instead.

For radio/checkbox fields, include options: [{{"value": "Option 1"}}, {{"value": "Option 2"}}]

{f"Reference examples:{chr(10)}{examples_json}" if examples_json else ""}

Extract ALL visible fields, labels, and sections from the document. Do not skip any content."""


def build_refinement_prompt(form: Dict[str, Any], prompt: str) -> str:
    """Build the prompt for delta-based form refinement.

    Instead of asking the model to regenerate the entire form (which can exceed
    output token limits for large forms), we ask it to return only the changes.
    """
    sections = form.get("form_template", {}).get("sections", [])
    section_index = []
    for i, s in enumerate(sections):
        fields = s.get("fields", [])
        field_labels = [f.get("label", "?") for f in fields]
        preview = ", ".join(field_labels[:5])
        if len(field_labels) > 5:
            preview += f", ... (+{len(field_labels) - 5} more)"
        section_index.append(
            f'  [{i}] "{s.get("title", "Untitled")}" — {len(fields)} fields: {preview}'
        )

    return f"""You have an existing form. Here is its structure:

Title: {form.get("title", "Untitled")}
Category: {form.get("category", {}).get("title", "N/A")}
Description: {form.get("description", "N/A")}
Sections:
{chr(10).join(section_index)}

Full form JSON:
{json.dumps(form, indent=2)}

User request: {prompt}

RESPOND WITH ONLY a JSON object describing the changes. Do NOT return the full form.
Use this format:
{{
  "top_level": {{"title": "New Title"}},
  "sections": {{
    "2": {{ ... complete replacement for section at index 2 ... }}
  }},
  "delete_sections": [5],
  "add_sections": [{{ ... new section object ... }}]
}}

Rules:
- "top_level": include ONLY changed top-level fields (title, category, description). Omit if nothing changed.
- "sections": map of section index (as string) to the COMPLETE updated section. Only include sections you modified.
- "delete_sections": list of section indices to remove. Omit if none.
- "add_sections": list of new sections to append. Omit if none.
- Omit any key that has no changes.
- Your response must be ONLY valid JSON. No markdown, no explanations."""


# ═══════════════════════════════════════════════════════════════════════════════
# Claude Integration
# ═══════════════════════════════════════════════════════════════════════════════

# Bedrock client getter (will be set by main app)
_get_bedrock = None


def set_bedrock_getter(getter):
    """Set the function to get the Bedrock client."""
    global _get_bedrock
    _get_bedrock = getter


def _invoke_claude_sync(
    messages: List[Dict[str, Any]],
    system: str = SYSTEM_PROMPT,
    max_tokens: int = 32768,
    temperature: float = 0.1,
    model_id: str | None = None,
) -> str:
    """Invoke Claude via Bedrock (blocking call)."""
    if _get_bedrock is None:
        raise RuntimeError(
            "Bedrock client not configured. Call set_bedrock_getter first."
        )

    bedrock = _get_bedrock()
    effective_model = model_id or bedrock.effective_model_id

    logger.info(f"Invoking Bedrock: model={effective_model}, max_tokens={max_tokens}")

    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": max_tokens,
        "temperature": temperature,
        "system": system,
        "messages": messages,
    }

    import time as _time

    _start = _time.time()
    response = bedrock.bedrock_runtime.invoke_model(
        modelId=effective_model,
        body=json.dumps(body),
    )

    response_body = json.loads(response["body"].read())
    _elapsed = _time.time() - _start

    stop_reason = response_body.get("stop_reason", "unknown")
    usage = response_body.get("usage", {})
    logger.info(
        f"Bedrock response: model={effective_model}, stop={stop_reason}, "
        f"in={usage.get('input_tokens', '?')}, out={usage.get('output_tokens', '?')}, "
        f"time={_elapsed:.1f}s"
    )

    if stop_reason == "max_tokens":
        logger.warning(
            f"Response truncated (hit max_tokens={max_tokens}). "
            f"Output may be incomplete."
        )

    text_content = ""
    for block in response_body.get("content", []):
        if block.get("type") == "text":
            text_content += block.get("text", "")

    return text_content


async def invoke_claude(
    messages: List[Dict[str, Any]],
    system: str = SYSTEM_PROMPT,
    max_tokens: int = 32768,
    temperature: float = 0.1,
    model_id: str | None = None,
) -> str:
    """Invoke Claude via Bedrock asynchronously."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        executor,
        lambda: _invoke_claude_sync(
            messages, system, max_tokens, temperature, model_id
        ),
    )


def parse_claude_json_response(response_text: str) -> Dict[str, Any]:
    """Parse Claude's response as JSON, handling markdown code blocks."""
    text = response_text.strip()

    # Remove markdown code blocks if present
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    return json.loads(text)


# ═══════════════════════════════════════════════════════════════════════════════
# Form Generation/Refinement
# ═══════════════════════════════════════════════════════════════════════════════


async def generate_form_from_files(files: List[FileData]) -> tuple:
    """
    Generate a form JSON from uploaded files using Claude.

    Returns:
        Tuple of (form_json, extracted_images)
    """
    logger.info(f"Generating form from {len(files)} file(s)")

    # Extract images in parallel with form generation prep
    extracted_images = await extract_images_from_files(files)
    logger.info(f"Extracted {len(extracted_images)} images from files")

    # Build message content with files
    content = []

    for file_data in files:
        media_type = file_data.content_type

        if media_type == "application/pdf":
            content.append(
                {
                    "type": "document",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": file_data.content_base64,
                    },
                }
            )
        else:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": file_data.content_base64,
                    },
                }
            )

        logger.info(f"Added file: {file_data.filename} ({media_type})")

    # Load examples for few-shot prompting
    examples = load_example_templates(limit=2)
    examples_json = format_examples_for_prompt(examples)

    # Add prompt
    content.append(
        {
            "type": "text",
            "text": build_generation_prompt(examples_json),
        }
    )

    messages = [{"role": "user", "content": content}]

    response_text = await invoke_claude(messages)
    form_json = parse_claude_json_response(response_text)

    logger.info(f"Successfully generated form: {form_json.get('title', 'Untitled')}")
    return form_json, extracted_images


def _apply_delta(
    original_form: Dict[str, Any], delta: Dict[str, Any]
) -> Dict[str, Any]:
    """Apply a delta/patch response to the original form."""
    result = copy.deepcopy(original_form)

    if "top_level" in delta:
        for key, value in delta["top_level"].items():
            result[key] = value

    sections = result.get("form_template", {}).get("sections", [])

    if "sections" in delta:
        for idx_str, section_data in delta["sections"].items():
            idx = int(idx_str)
            if 0 <= idx < len(sections):
                sections[idx] = section_data
            else:
                logger.warning(
                    f"Section index {idx} out of range (0-{len(sections)-1}), appending instead"
                )
                sections.append(section_data)

    if "delete_sections" in delta:
        for idx in sorted(delta["delete_sections"], reverse=True):
            if 0 <= idx < len(sections):
                logger.info(
                    f"Deleting section {idx}: {sections[idx].get('title', '?')}"
                )
                sections.pop(idx)

    if "add_sections" in delta:
        for section in delta["add_sections"]:
            sections.append(section)

    for i, s in enumerate(sections):
        s["sort_order"] = i + 1

    return result


def _is_full_form(response: Dict[str, Any]) -> bool:
    """Check whether the model returned a full form instead of a delta."""
    return "form_template" in response and "sections" in response.get(
        "form_template", {}
    )


async def refine_form(current_form: Dict[str, Any], user_prompt: str) -> Dict[str, Any]:
    """Refine an existing form based on user request using delta-based editing.

    Instead of regenerating the entire form (which can exceed output token limits
    for large forms), we ask the model to return only the changes and apply them.
    Falls back to treating the response as a complete form if the model ignores
    the delta instruction.

    Uses Haiku 4.5 for speed — the delta output is small and the task is
    straightforward. Both Haiku and Sonnet share the same 200K input window.
    """
    from ..config import settings

    max_tokens = 8192
    refinement_model = settings.refinement_model_id

    logger.info(
        f"Refining form (delta mode, model={refinement_model}): "
        f"form_size={len(json.dumps(current_form))} chars, "
        f"max_tokens={max_tokens}: {user_prompt[:100]}..."
    )

    prompt = build_refinement_prompt(current_form, user_prompt)
    messages = [{"role": "user", "content": prompt}]

    response_text = await invoke_claude(
        messages, max_tokens=max_tokens, model_id=refinement_model
    )
    response_json = parse_claude_json_response(response_text)

    if _is_full_form(response_json):
        logger.info("Model returned full form instead of delta — using as-is")
        return response_json

    logger.info(f"Applying delta: keys={list(response_json.keys())}")
    updated_form = _apply_delta(current_form, response_json)

    logger.info(
        f"Form refined successfully via delta. Response was {len(response_text)} chars"
    )
    return updated_form
