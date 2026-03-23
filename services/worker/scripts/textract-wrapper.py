import time
from jsonschema import validate, ValidationError

from langchain_aws import ChatBedrockConverse  # from langchain-aws
from langchain_core.messages import SystemMessage, HumanMessage

import os
import sys
import json
import logging
from pathlib import Path
from dotenv import load_dotenv
import boto3

load_dotenv()  # Load environment variables from .env file

# Setup paths - add project root to sys.path
project_root = Path(__file__).parent
sys.path.append(str(project_root))
os.chdir(project_root)  # Change to project root for relative file paths

# Import providers and agents using absolute imports from project root

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


textract = boto3.client("textract")


def start_textract_pdf(bucket: str, key: str) -> str:
    # Use FORMS + TABLES to get key-value pairs and tables
    resp = textract.start_document_analysis(
        DocumentLocation={"S3Object": {"Bucket": bucket, "Name": key}},
        FeatureTypes=["FORMS", "TABLES"],
    )
    return resp["JobId"]


def poll_textract(job_id: str, sleep_s: int = 2, max_wait_s: int = 180) -> list[dict]:
    start = time.time()
    pages = []
    next_token = None

    while True:
        if time.time() - start > max_wait_s:
            raise TimeoutError("Textract job timed out waiting for completion.")

        kwargs = {"JobId": job_id}
        if next_token:
            kwargs["NextToken"] = next_token

        resp = textract.get_document_analysis(**kwargs)
        status = resp["JobStatus"]

        if status in ("IN_PROGRESS",):
            time.sleep(sleep_s)
            continue
        if status in ("FAILED", "PARTIAL_SUCCESS"):
            raise RuntimeError(
                f"Textract job ended with status={status}: {resp.get('StatusMessage')}"
            )

        pages.append(resp)
        next_token = resp.get("NextToken")
        if not next_token:
            break

    return pages


def normalize_textract(paginated_responses: list[dict]) -> dict:
    blocks = []
    for r in paginated_responses:
        blocks.extend(r.get("Blocks", []))

    pages = {}
    for b in blocks:
        page_no = b.get("Page", 1)
        pages.setdefault(page_no, {"lines": [], "words": [], "selections": []})

        if b["BlockType"] == "LINE":
            pages[page_no]["lines"].append(
                {
                    "text": b.get("Text", ""),
                    "confidence": b.get("Confidence"),
                    "bbox": b.get("Geometry", {}).get("BoundingBox"),
                }
            )
        elif b["BlockType"] == "WORD":
            pages[page_no]["words"].append(
                {
                    "text": b.get("Text", ""),
                    "confidence": b.get("Confidence"),
                    "bbox": b.get("Geometry", {}).get("BoundingBox"),
                }
            )
        elif b["BlockType"] == "SELECTION_ELEMENT":
            pages[page_no]["selections"].append(
                {
                    "status": b.get("SelectionStatus"),
                    "confidence": b.get("Confidence"),
                    "bbox": b.get("Geometry", {}).get("BoundingBox"),
                }
            )

    return {
        "textract_version": "document_analysis",
        "page_count": len(pages),
        "pages": [{"page": p, **pages[p]} for p in sorted(pages.keys())],
        "raw_block_count": len(blocks),
    }


def bedrock_map_to_schema(normalized: dict, json_schema: dict) -> dict:
    llm = ChatBedrockConverse(
        model="anthropic.claude-3-5-sonnet-20240620",
        temperature=0,
        max_tokens=4000,
        region_name="ap-southeast-2",
    )

    system = SystemMessage(
        content=(
            "You extract structured information from documents.\n"
            "Return ONLY valid JSON (no markdown, no commentary).\n"
            "If a field is unknown, use null or omit it (follow schema requirements).\n"
        )
    )

    user = HumanMessage(
        content=json.dumps(
            {
                "task": "Map extracted document elements into the target JSON schema.",
                "target_json_schema": json_schema,
                "textract_normalized_elements": normalized,
                "rules": [
                    "Output must strictly conform to target_json_schema.",
                    "Prefer exact text from lines/words; do not invent values.",
                    "If multiple candidates exist, choose the most confident/most plausible and keep evidence in a notes field if schema allows.",
                ],
            }
        )
    )

    resp = llm.invoke([system, user])
    return json.loads(resp.content)


def validate_or_repair(output_json: dict, json_schema: dict, normalized: dict) -> dict:
    try:
        validate(instance=output_json, schema=json_schema)
        return output_json
    except ValidationError as e:
        llm = ChatBedrockConverse(
            model="anthropic.claude-3-5-sonnet-20240620",
            temperature=0,
            max_tokens=2500,
            region_name="ap-southeast-2",
        )
        repair = llm.invoke(
            [
                SystemMessage(
                    content="Return ONLY valid JSON. Fix schema violations exactly."
                ),
                HumanMessage(
                    content=json.dumps(
                        {
                            "validation_error": str(e),
                            "target_json_schema": json_schema,
                            "previous_output_json": output_json,
                            "textract_normalized_elements": normalized,
                        }
                    )
                ),
            ]
        )
        repaired = json.loads(repair.content)
        validate(instance=repaired, schema=json_schema)
        return repaired


def extract_pdf_to_schema(bucket: str, key: str, json_schema: dict) -> dict:
    job_id = start_textract_pdf(bucket, key)
    responses = poll_textract(job_id)
    normalized = normalize_textract(responses)
    mapped = bedrock_map_to_schema(normalized, json_schema)
    final = validate_or_repair(mapped, json_schema, normalized)
    return final


def main():
    print("Starting Textract wrapper...")
    print("Reading file...")
    bucket = "abcd-s-mlops-customer-onboarding"
    key = "Customer1/forms/Site-Induction.pdf"

    json_schema_file_path = str(project_root / "schema/json-schema.json")
    print(f"Json schema file path: {json_schema_file_path}")

    json_schema = json.load(open(json_schema_file_path))
    final = extract_pdf_to_schema(bucket, key, json_schema)
    print(final)


if __name__ == "__main__":
    main()
