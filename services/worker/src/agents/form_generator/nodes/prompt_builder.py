import logging
from pathlib import Path
import json
from typing import Dict, Any, List

from agents.form_generator.state import FormGeneratorState
from common.providers.s3 import get_s3_client

logger = logging.getLogger(__name__)

logger = logging.getLogger(__name__)

system_message = """
You are a helpful AI assistant that can identify all the visual and textual elements in the given input file and generate 
a JSON file that represents the form including all the sections, texts, and fields with specific types and validations that is relevant to the form."""

user_message = """
Generate a Json file which represent the input file presented in Textract json format.
You must identify all the visual and textual elements in the file and generate a JSON file that represents the form including all the sections and fields with specific types and validations that is relevant to the form.
The Json file must be in the following JSON Schema format. 

JSON schema: 
{{{json_schema}}}

Instructions: 
 1- Analyze the textract provided data.
 2- Use json examples provided below to help you generate the Json file.
 3- Try to identify all visual and textual elemants including input types and values and validations
 4- Do not ignore any text or visual elements that are present in the input file.
 5- Generate a Json file that represents the form including all the sections and fields in the format that matches the provided above examples
 6- The Json file must be in the language of the input file
 7- Strictly follow the format of the provided examples
 8- Do not include any other information or comments in the Json file
 9- Do NOT include asterisks (*) or other required-field markers in the "label" text. If a field is mandatory, set "required": true instead. For example, use "label": "First Name" with "required": true, NOT "label": "First Name*".
"""


JSON_SCHEMA_FOLDER = "packages/common/schema"
JSON_SCHEMA_FILE_NAME = "json_schema_with_notifications.json"
JSON_SCHEMA_FILE_PATH = f"{JSON_SCHEMA_FOLDER}/{JSON_SCHEMA_FILE_NAME}"

JSON_EXAMPLES_FOLDER = "packages/common/schema/json_templates"
JSON_EXAMPLES_FILE_NAMES = [
    "template_document_BusinessCardOrderForm.json",
    # "template_document_LifeInsurance.json",
    # "template_document_IR330Tax.json",
]


def build_prompt(state: FormGeneratorState) -> FormGeneratorState:
    if state.validation_errors:
        return state
    # build the prompt for the bedrock client
    # Locate repo root by walking up until packages/common/schema exists
    repo_root = None
    probe = Path(__file__).resolve()
    for parent in probe.parents:
        if (parent / JSON_SCHEMA_FILE_PATH).exists():
            repo_root = parent
            break
    if repo_root is None:
        raise FileNotFoundError(
            f"Could not locate repo root with {JSON_SCHEMA_FILE_PATH}"
        )

    json_schema_file = str(repo_root / JSON_SCHEMA_FILE_PATH)
    json_example_files = [
        str(repo_root / JSON_EXAMPLES_FOLDER / file_name)
        for file_name in JSON_EXAMPLES_FILE_NAMES
    ]

    # Read schema and example templates from disk
    json_schema = read_json_schema_file(json_schema_file)
    json_examples = read_json_examples_files(json_example_files)
    textract_normalized = state.textract_normalized

    # Ensure we are using Textract output - required for form generation
    if textract_normalized is None:
        state.validation_errors = (
            state.validation_errors
            or "Form generation requires document text. "
            "If you uploaded a DOCX file, ensure LibreOffice is installed (e.g. run in Docker). "
            "Otherwise the document may be unsupported or Textract failed."
        )
        return state
    pages = textract_normalized.get("pages", [])
    if not pages:
        raise ValueError(
            "Textract output has no pages. Form generation requires valid Textract result. "
            "Check that textract_input completed successfully."
        )
    total_lines = sum(len(p.get("lines", [])) for p in pages)
    logger.info(
        f"Using Textract output: {len(pages)} page(s), {total_lines} text line(s), "
        f"images merged: {any('images' in p for p in pages)}"
    )

    user_message_formatted = user_message.format(json_schema=json_schema)

    images_section = ""
    if state.extracted_images and len(state.extracted_images) > 0:
        images_section = """
        \n## Images Found in Document:\n
        * For each image identified in textract images section, include a field with type \"label\"
        * where the \"info\" property contains a JSON escaped string including following HTML <p> <img src=S3_URL width=WIDTH height=HEIGHT/> </p>.
        * Example structure: {{"type":"label", "info": "\\u003Cp\\u003E \\u003Cimg src=\\u0022S3_URL\\u0022 width=\\u0022146\\u0022 height=\\u0022149\\u0022\\u003E \\u003C\\/p\\u003E", "label": "descriptive label"}}
        """

    # Build prompt and get compressed textract
    prompt, compressed_textract = _build_prompt(
        system_message + "\n" + user_message_formatted + images_section,
        textract_normalized,
        json_examples,
        budget_chars=150_000,
    )

    state.built_prompt = prompt
    state.messages.append("prompt is built successfully using _build_prompt function")
    if images_section:
        state.messages.append(
            f"Included {len(state.extracted_images)} image references in prompt"
        )
        # Upload compressed textract to S3
    state = _upload_compressed_textract_to_s3(state, compressed_textract)

    return state


def read_json_schema_file(file_path: str) -> Dict[str, Any]:
    """
    Read a JSON schema file from disk and return the contents as a json object.
    """
    with open(file_path, "r") as file:
        return json.load(file)


def read_json_examples_files(file_paths: list[str]) -> list[Dict[str, Any]]:
    """
    Read multiple JSON example files and return the contents as a list of json objects.
    """
    contents: list[Dict[str, Any]] = []
    for fp in file_paths:
        with open(fp, "r") as f:
            contents.append(json.load(f))
    return contents


def compress_textract(
    textract: Dict[str, Any], max_chars: int = 80_000, decimal_places: int = 2
) -> Dict[str, Any]:
    pages_in = textract.get("pages", [])
    pages_out: List[Dict[str, Any]] = []

    def round_bbox(bbox: Dict[str, Any], decimal_places: int = 2) -> Dict[str, float]:
        return {
            "Width": round(float(bbox.get("Width", 0.0)), decimal_places),
            "Height": round(float(bbox.get("Height", 0.0)), decimal_places),
            "Left": round(float(bbox.get("Left", 0.0)), decimal_places),
            "Top": round(float(bbox.get("Top", 0.0)), decimal_places),
        }

    for p in pages_in:
        lines = p.get("lines", [])
        # Keep text and bbox (rounded to 2 decimals); drop confidence and other fields
        compact_lines: List[Dict[str, Any]] = []
        for l in lines:
            text = l.get("text", "")
            if not text:
                continue
            bbox = l.get("bbox")
            compact_entry: Dict[str, Any] = {"text": text}
            if isinstance(bbox, dict):
                compact_entry["bbox"] = round_bbox(bbox, decimal_places=decimal_places)
            compact_lines.append(compact_entry)

        # Include images if present (from merged result)
        page_data: Dict[str, Any] = {
            "page": p.get("page", 1),
            "lines": compact_lines,
        }

        # Add images array if present
        if "images" in p and len(p["images"]) > 0:
            compact_images: List[Dict[str, Any]] = []
            for img in p["images"]:
                compact_img = {
                    "type": img.get("type", "IMAGE"),
                    "bbox": round_bbox(img["bbox"], decimal_places=decimal_places),
                    "filename": img.get("filename", ""),
                    "width": img.get("width"),
                    "height": img.get("height"),
                    "s3_url": img.get("filename", ""),
                }
                compact_images.append(compact_img)
            page_data["images"] = compact_images

        pages_out.append(page_data)

        result = {"page_count": len(pages_out), "pages": pages_out}
        if len(json.dumps(result)) > max_chars:
            pages_out.pop()  # back off last page if over budget
            break

    return {
        "textract_version": textract.get("textract_version", "document_analysis"),
        "page_count": len(pages_out),
        "pages": pages_out,
    }


def _build_prompt(
    base_instructions: str,
    textract: Dict[str, Any],
    example_json: Dict[str, Any] | None,
    budget_chars=150_000,
) -> tuple[str, Dict[str, Any]]:
    compact = compress_textract(
        textract, max_chars=int(budget_chars * 0.8), decimal_places=2
    )  # leave room for instructions/example
    parts = [base_instructions.strip()]
    if example_json:
        parts.append("Example (shortened):")
        parts.append(
            json.dumps(example_json, ensure_ascii=False)[: int(budget_chars * 0.2)]
        )
    parts.append("Textract (compressed):")
    parts.append(json.dumps(compact, ensure_ascii=False))
    prompt = "\n\n".join(parts)
    return prompt[:budget_chars], compact


def _upload_compressed_textract_to_s3(
    state: FormGeneratorState, compressed_textract: Dict[str, Any]
) -> FormGeneratorState:
    """
    Upload the compressed textract JSON to S3.
    Updates state.textract_json_s3_uri with the S3 location.
    """
    compressed_key = (
        f"{state.customer_id}/{state.user_id}/{state.job_id}/textract/compressed.json"
    )
    compressed_uri = f"s3://{state.s3_bucket}/{compressed_key}"

    s3_client = get_s3_client(bucket_name=state.s3_bucket)
    success = s3_client.upload_json(
        obj=compressed_textract, s3_key=compressed_key, indent=2
    )

    if success:
        state.textract_json_s3_uri = compressed_uri
        logger.info(f"✓ Compressed textract uploaded to: {compressed_uri}")
        state.messages.append(f"Compressed textract uploaded to: {compressed_uri}")
    else:
        logger.error(f"✗ Failed to upload compressed textract to: {compressed_uri}")
        state.messages.append(
            f"Failed to upload compressed textract to: {compressed_uri}"
        )
    return state
