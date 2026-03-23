"""
Input normalizer node (pure state shaping, no I/O).

Responsibilities:
- Assume initializer has already ensured we have `s3_bucket` and `s3_key`
- Detect and validate input file type from the S3 key
- Annotate the state with simple guidance via messages (e.g., DOCX needs conversion)

Out of scope here:
- No S3 operations, no conversions, no Textract/API calls
- Keep this node fast, deterministic, and idempotent
"""

from typing import Optional
from agents.form_generator.state import FormGeneratorState


def _file_ext(key: Optional[str]) -> Optional[str]:
    """
    Extract a lowercase file extension from an object key/path.
    Returns None if not present.
    """
    if not key:
        return None
    lower = key.lower()
    if "." not in lower:
        return None
    return lower.rsplit(".", 1)[-1]


def normalize_input(state: FormGeneratorState) -> FormGeneratorState:
    """
    Validate presence and type of the input artifact and prepare simple hints.

    - Verifies `s3_bucket` and `s3_key` exist (set by initializer)
    - Detects and validates the file extension against a supported set
    - For DOCX, records a note that a later node must convert to PDF
    - For supported non-DOCX, records readiness for Textract

    This function intentionally performs no side effects or network I/O.
    """
    bucket = state.s3_bucket
    key = state.s3_key

    # Guard: initializer should have populated these; if not, fail fast.
    if not bucket or not key:
        state.validation_errors = (
            "Missing input: provide s3_bucket+s3_key or original_form_s3_uri"
        )
        return state

    # Supported input types for the current pipeline
    ext = _file_ext(key)
    supported = {"pdf", "png", "jpeg", "jpg", "docx"}
    if not ext or ext not in supported:
        state.validation_errors = f"Unsupported input type: .{ext if ext else 'unknown'} (supported: PDF, PNG, JPEG, DOCX)"
        return state

    # Defer DOCX -> PDF conversion to a later node
    if ext == "docx":
        state.messages.append(
            "Input is DOCX; requires conversion to PDF before Textract."
        )
        state.docx_conversion_required = True
        return state

    # For PDF/PNG/JPEG we are good to proceed into the Textract node
    state.messages.append(f"Input detected: .{ext}. Ready for Textract.")
    state.docx_conversion_required = False
    return state
