"""
abcd Forms API - Request/Response Models

Pydantic models for API endpoints.
"""

from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel


class JobStatus(str, Enum):
    """Status of an async job."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


# ═══════════════════════════════════════════════════════════════════════════════
# S3 Upload Models
# ═══════════════════════════════════════════════════════════════════════════════


class PresignRequest(BaseModel):
    """Request for a presigned S3 upload URL."""

    customer_id: str
    user_id: str
    key: str
    content_type: str = "application/pdf"
    expires_in_seconds: int = 900


class PresignResponse(BaseModel):
    """Response containing presigned S3 upload URL."""

    url: str
    method: str = "PUT"
    headers: dict
    bucket: str
    key: str


# ═══════════════════════════════════════════════════════════════════════════════
# Async Job Models
# ═══════════════════════════════════════════════════════════════════════════════


class StartJobRequest(BaseModel):
    """Request to start an async form generation job."""

    customer_id: str
    user_id: str
    key: str
    job_id: Optional[str] = None
    bucket: Optional[str] = None
    content_type: Optional[str] = None
    job_type: str = "new"  # "new" or "refinement"
    user_prompt: Optional[str] = None  # For refinement


class StartJobResponse(BaseModel):
    """Response after starting an async job."""

    job_id: str
    status: JobStatus
    queue_message_id: Optional[str] = None
    bucket: str
    key: str


class SubmitJobWithFileResponse(BaseModel):
    """Response after submitting job with file upload."""

    job_id: str
    status: JobStatus
    queue_message_id: Optional[str] = None
    bucket: str
    key: str
    s3_uri: str


class JobStatusResponse(BaseModel):
    """Response containing job status."""

    job_id: str
    status: JobStatus
    created_at: Optional[int] = None
    updated_at: Optional[int] = None
    result_key: Optional[str] = None
    error_reason: Optional[str] = None


# ═══════════════════════════════════════════════════════════════════════════════
# Direct Mode Models
# ═══════════════════════════════════════════════════════════════════════════════


class FileData(BaseModel):
    """File data for direct upload."""

    filename: str
    content_base64: str
    content_type: str


class GenerateRequest(BaseModel):
    """Request for direct (sync) form generation."""

    customer_id: str = "default"
    user_id: str = "default"
    files: List[FileData]


class RefineRequest(BaseModel):
    """Request for direct (sync) form refinement."""

    customer_id: str = "default"
    user_id: str = "default"
    current_form: Dict[str, Any]
    user_prompt: str


class FormResponse(BaseModel):
    """Response containing generated/refined form."""

    success: bool
    form: Optional[Dict[str, Any]] = None
    message: str = ""
    error: Optional[str] = None
    extracted_images: Optional[List[Dict[str, Any]]] = None


# ═══════════════════════════════════════════════════════════════════════════════
# Image Handling Models
# ═══════════════════════════════════════════════════════════════════════════════


class ExtractedImageResponse(BaseModel):
    """Metadata for an extracted image."""

    image_id: str
    presigned_url: Optional[str] = None
    s3_uri: Optional[str] = None
    page: Optional[int] = None
    width: int = 0
    height: int = 0
    description: Optional[str] = None
    element_type: Optional[str] = None
    suggested_label: Optional[str] = None
    suggested_field_match: Optional[str] = None
    is_informational: bool = True


class GetPresignedUrlRequest(BaseModel):
    """Request to get presigned URL for an S3 object."""

    s3_uri: str
    expires_in_seconds: int = 3600


class GetPresignedUrlResponse(BaseModel):
    """Response with presigned URL."""

    url: str
    expires_in_seconds: int


class AssignImageRequest(BaseModel):
    """Request to assign an image to a form field."""

    form_json: Dict[str, Any]
    image_id: str
    s3_uri: str
    section_index: int
    field_index: Optional[int] = None  # None if inserting as new field
    insert_as_new_field: bool = False
    insert_after_sort_order: Optional[int] = None
    suggested_label: Optional[str] = None
    alt_text: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
