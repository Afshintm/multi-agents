"""
Output Saver Node - Persists generated form JSON to S3

Responsibilities:
- Parse llm_response JSON (strip markdown fences if present)
- Upload form JSON to S3 at {customer}/{user}/{job}/output/{original_filename}.json
- Set last_generated_json_s3_uri in state for SQS worker artifacts
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from agents.form_generator.state import FormGeneratorState
from common.form_to_html import form_json_to_html
from common.providers.s3 import get_s3_client

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def _parse_form_json(llm_response: Optional[str]) -> Optional[dict]:
    """
    Parse llm_response string into form JSON dict.
    Strips markdown code fences (```json ... ```) if present.
    """
    if not llm_response or not llm_response.strip():
        return None

    text = llm_response.strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        parsed = json.loads(text)
        if (
            isinstance(parsed, list)
            and len(parsed) == 1
            and isinstance(parsed[0], dict)
        ):
            parsed = parsed[0]
        if not isinstance(parsed, dict):
            logger.warning(f"Output saver: Expected dict, got {type(parsed).__name__}")
            return None
        return parsed
    except json.JSONDecodeError as e:
        logger.warning(f"Output saver: Failed to parse form JSON: {e}")
        return None


def save_output(state: FormGeneratorState) -> FormGeneratorState:
    """
    Save generated form JSON to S3.
    Sets last_generated_json_s3_uri in state for downstream artifact handling.
    """
    if state.validation_errors:
        logger.info("Output saver: Validation errors present, skipping save")
        return state

    if not state.llm_response or not state.llm_response.strip():
        logger.info("Output saver: No LLM response to save")
        return state

    parsed = _parse_form_json(state.llm_response)
    if not parsed:
        state.validation_errors = "Output saver: Failed to parse form JSON"
        state.messages.append("❌ Could not parse generated form JSON")
        return state

    stem = (
        Path(state.original_file_name).stem if state.original_file_name else "template"
    )
    output_key = (
        f"{state.customer_id}/{state.user_id}/{state.job_id}/output/{stem}-output.json"
    )

    try:
        s3_client = get_s3_client(bucket_name=state.s3_bucket)
        success = s3_client.upload_json(obj=parsed, s3_key=output_key, indent=2)

        if not success:
            state.validation_errors = "Output saver: S3 upload failed"
            state.messages.append("❌ Failed to upload form JSON to S3")
            logger.error(f"Output saver: S3 upload failed for {output_key}")
            return state

        state.last_generated_json_s3_uri = f"s3://{state.s3_bucket}/{output_key}"
        state.messages.append(f"✓ Saved form JSON to S3: {output_key}")
        logger.info(
            f"Output saver: Saved form JSON to s3://{state.s3_bucket}/{output_key}"
        )

        try:
            html_content = form_json_to_html(parsed)
            html_key = output_key.replace(".json", ".html")
            html_ok = s3_client.upload_file_content(
                content=html_content,
                s3_key=html_key,
                content_type="text/html",
            )
            if html_ok:
                state.messages.append(f"✓ Saved form HTML to S3: {html_key}")
                logger.info(
                    f"Output saver: Saved HTML to s3://{state.s3_bucket}/{html_key}"
                )
            else:
                logger.warning(f"Output saver: HTML upload failed for {html_key}")
        except Exception as html_err:
            logger.warning(f"Output saver: HTML generation/upload failed: {html_err}")

        return state

    except Exception as e:
        state.validation_errors = f"Output saver error: {str(e)}"
        state.messages.append(f"❌ Output save error: {e}")
        logger.exception(f"Output saver: Error saving to S3: {e}")
        return state
