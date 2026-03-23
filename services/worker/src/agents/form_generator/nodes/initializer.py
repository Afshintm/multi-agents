"""
Initializer node (gatekeeper, no I/O).

Responsibilities:
- Ensure a valid input location exists (either original_form_s3_uri or s3_bucket+s3_key)
- If only original_form_s3_uri is provided, parse and populate s3_bucket/s3_key
- Normalize the messages container
- Fail fast by setting validation_errors when inputs are missing/invalid

Deliberately avoids:
- Any network calls or heavy logic
- Any S3/Textract/Bedrock operations
"""

from typing import Tuple
from agents.form_generator.state import FormGeneratorState


def _parse_s3_uri(s3_uri: str) -> Tuple[str, str]:
    """
    Lightweight S3 URI parser to avoid extra dependencies here.
    Expected format: s3://bucket/key...
    """
    if not s3_uri.startswith("s3://"):
        raise ValueError("S3 URI must start with s3://")
    bucket_and_key = s3_uri[5:]
    parts = bucket_and_key.split("/", 1)
    if len(parts) != 2 or not parts[0]:
        raise ValueError("Invalid S3 URI; expected s3://bucket/key")
    return parts[0], parts[1]


def initialize(state: FormGeneratorState) -> FormGeneratorState:
    """
    Minimal initializer:
    - Ensures messages is a list
    - Hydrates s3_bucket/s3_key from original_form_s3_uri when needed
    - Adds a simple validation note for missing input
    """
    # Normalize messages container
    if not isinstance(state.messages, list):
        state.messages = []

    # Populate s3_bucket/s3_key from original_form_s3_uri if not already provided
    if (not state.s3_bucket or not state.s3_key) and state.original_form_s3_uri:
        try:
            bucket, key = _parse_s3_uri(state.original_form_s3_uri)
            state.s3_bucket = bucket
            state.s3_key = key
            state.messages.append(f"Initialized S3 input from URI: s3://{bucket}/{key}")
        except Exception as e:
            state.validation_errors = f"Invalid original_form_s3_uri: {e}"
            state.messages.append("Failed to parse original_form_s3_uri")
            return state

    # Basic presence check
    if not state.s3_bucket or not state.s3_key:
        state.validation_errors = (
            "Missing input: provide s3_bucket+s3_key or original_form_s3_uri"
        )
        state.messages.append("Initializer detected missing input location.")
        return state

    state.messages.append("Initializer completed.")
    return state
