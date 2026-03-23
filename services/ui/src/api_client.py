"""
API Client for abcd Forms Backend

Handles communication with the FastAPI backend for form generation and refinement.
Supports both direct mode (sync) and async mode (job-based).
"""

import os
import base64
import logging
import requests
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# Configuration
# ═══════════════════════════════════════════════════════════════════════════════

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
REQUEST_TIMEOUT = int(
    os.getenv("API_TIMEOUT", "600")
)  # 10 minutes for full pipeline (Textract + images + Claude)


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class FormResult:
    """Result from form generation/refinement."""

    success: bool
    form: Optional[Dict[str, Any]] = None
    message: str = ""
    error: Optional[str] = None
    extracted_images: Optional[List[Dict[str, Any]]] = None


@dataclass
class JobInfo:
    """Information about an async job."""

    job_id: str
    status: JobStatus
    created_at: Optional[int] = None
    updated_at: Optional[int] = None
    result_key: Optional[str] = None
    error_reason: Optional[str] = None


# ═══════════════════════════════════════════════════════════════════════════════
# API Client
# ═══════════════════════════════════════════════════════════════════════════════


class FormsAPIClient:
    """Client for the abcd Forms API."""

    def __init__(self, base_url: str = API_BASE_URL, timeout: int = REQUEST_TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def health_check(self) -> Dict[str, Any]:
        """Check API health and get mode info."""
        try:
            response = requests.get(f"{self.base_url}/health", timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            logger.error(f"Health check failed: {e}")
            return {"status": "error", "error": str(e)}

    def get_config(self) -> Dict[str, Any]:
        """Get API configuration."""
        try:
            response = requests.get(f"{self.base_url}/config", timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            logger.error(f"Config fetch failed: {e}")
            return {"error": str(e)}

    # ─────────────────────────────────────────────────────────────────────────
    # Direct Mode (Synchronous)
    # ─────────────────────────────────────────────────────────────────────────

    def generate_form(
        self,
        files: List[Tuple[str, bytes]],
        username: str = "default",
        customer: str = "default",
    ) -> FormResult:
        """
        Generate a form from files (DIRECT MODE - synchronous).

        Args:
            files: List of (filename, file_bytes) tuples
            username: Username from JWT token (used for S3 path)
            customer: Customer name from session (used for S3 path)

        Returns:
            FormResult with generated form or error
        """
        try:
            # Prepare file data
            file_data = []
            for filename, file_bytes in files:
                content_type = self._get_content_type(filename)
                content_base64 = base64.b64encode(file_bytes).decode("utf-8")
                file_data.append(
                    {
                        "filename": filename,
                        "content_base64": content_base64,
                        "content_type": content_type,
                    }
                )

            payload = {
                "username": username,
                "customer": customer,
                # Keep backward compatibility with API
                "customer_id": customer,
                "user_id": username,
                "files": file_data,
            }

            logger.info(
                f"Sending {len(files)} file(s) to API for generation "
                f"(user: {username}, customer: {customer})..."
            )

            response = requests.post(
                f"{self.base_url}/generate",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()

            data = response.json()

            return FormResult(
                success=data.get("success", False),
                form=data.get("form"),
                message=data.get("message", ""),
                error=data.get("error"),
                extracted_images=data.get("extracted_images"),
            )

        except requests.Timeout:
            logger.error("Request timed out")
            return FormResult(
                success=False,
                error="Request timed out. The document may be too large or complex.",
                message="Please try with a smaller document.",
            )
        except requests.RequestException as e:
            logger.error(f"API request failed: {e}")
            return FormResult(
                success=False,
                error=str(e),
                message="Failed to connect to the API.",
            )
        except Exception as e:
            logger.exception(f"Unexpected error: {e}")
            return FormResult(
                success=False,
                error=str(e),
                message="An unexpected error occurred.",
            )

    def refine_form(
        self,
        current_form: Dict[str, Any],
        user_prompt: str,
        username: str = "default",
        customer: str = "default",
    ) -> FormResult:
        """
        Refine an existing form based on user request (DIRECT MODE - synchronous).

        Args:
            current_form: The current form JSON
            user_prompt: The user's modification request
            username: Username from JWT token (used for S3 path)
            customer: Customer name from session (used for S3 path)

        Returns:
            FormResult with refined form or error
        """
        try:
            payload = {
                "username": username,
                "customer": customer,
                # Keep backward compatibility with API
                "customer_id": customer,
                "user_id": username,
                "current_form": current_form,
                "user_prompt": user_prompt,
            }

            logger.info(
                f"Sending refinement request (user: {username}, customer: {customer}): "
                f"{user_prompt[:50]}..."
            )

            response = requests.post(
                f"{self.base_url}/refine",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()

            data = response.json()

            return FormResult(
                success=data.get("success", False),
                form=data.get("form"),
                message=data.get("message", ""),
                error=data.get("error"),
            )

        except requests.Timeout:
            logger.error("Refinement request timed out")
            return FormResult(
                success=False,
                error="Request timed out.",
                message="Please try again.",
            )
        except requests.RequestException as e:
            logger.error(f"API request failed: {e}")
            return FormResult(
                success=False,
                error=str(e),
                message="Failed to connect to the API.",
            )
        except Exception as e:
            logger.exception(f"Unexpected error: {e}")
            return FormResult(
                success=False,
                error=str(e),
                message="An unexpected error occurred.",
            )

    # ─────────────────────────────────────────────────────────────────────────
    # Async Mode (Job-based)
    # ─────────────────────────────────────────────────────────────────────────

    def get_upload_url(
        self,
        customer_id: str,
        user_id: str,
        key: str,
        content_type: str = "application/pdf",
    ) -> Optional[Dict[str, Any]]:
        """Get a pre-signed URL for uploading a file to S3."""
        try:
            payload = {
                "customer_id": customer_id,
                "user_id": user_id,
                "key": key,
                "content_type": content_type,
            }

            response = requests.post(
                f"{self.base_url}/upload-url",
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            return response.json()

        except requests.RequestException as e:
            logger.error(f"Failed to get upload URL: {e}")
            return None

    def start_job(
        self,
        customer_id: str,
        user_id: str,
        key: str,
        content_type: str = "application/pdf",
        job_type: str = "new",
        user_prompt: Optional[str] = None,
    ) -> Optional[str]:
        """Start an async job and return the job ID."""
        try:
            payload = {
                "customer_id": customer_id,
                "user_id": user_id,
                "key": key,
                "content_type": content_type,
                "job_type": job_type,
                "user_prompt": user_prompt,
            }

            response = requests.post(
                f"{self.base_url}/jobs",
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
            return data.get("job_id")

        except requests.RequestException as e:
            logger.error(f"Failed to start job: {e}")
            return None

    def get_job_status(self, job_id: str) -> Optional[JobInfo]:
        """Get the status of an async job."""
        try:
            response = requests.get(
                f"{self.base_url}/jobs/{job_id}",
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()

            return JobInfo(
                job_id=data.get("job_id", job_id),
                status=JobStatus(data.get("status", "pending")),
                created_at=data.get("created_at"),
                updated_at=data.get("updated_at"),
                result_key=data.get("result_key"),
                error_reason=data.get("error_reason"),
            )

        except requests.RequestException as e:
            logger.error(f"Failed to get job status: {e}")
            return None

    def get_job_result(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get the result of a completed job."""
        try:
            response = requests.get(
                f"{self.base_url}/jobs/{job_id}/result",
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()

            # If we get a download URL, fetch the actual JSON
            if "result_url" in data:
                result_response = requests.get(data["result_url"], timeout=30)
                result_response.raise_for_status()
                return result_response.json()

            return data

        except requests.RequestException as e:
            logger.error(f"Failed to get job result: {e}")
            return None

    # ─────────────────────────────────────────────────────────────────────────
    # Image Handling
    # ─────────────────────────────────────────────────────────────────────────

    def get_presigned_url(
        self, s3_uri: str, expires_in_seconds: int = 3600
    ) -> Optional[str]:
        """
        Get a presigned URL for an S3 object.

        Args:
            s3_uri: S3 URI (s3://bucket/key)
            expires_in_seconds: URL expiration time

        Returns:
            Presigned URL or None on error
        """
        try:
            response = requests.post(
                f"{self.base_url}/get-presigned-url",
                json={
                    "s3_uri": s3_uri,
                    "expires_in_seconds": expires_in_seconds,
                },
                timeout=30,
            )
            response.raise_for_status()
            return response.json().get("url")
        except requests.RequestException as e:
            logger.error(f"Failed to get presigned URL: {e}")
            return None

    def assign_image_to_field(
        self,
        form_json: Dict[str, Any],
        image_id: str,
        s3_uri: str,
        section_index: int,
        field_index: Optional[int] = None,
        insert_as_new_field: bool = False,
        insert_after_sort_order: Optional[int] = None,
        suggested_label: Optional[str] = None,
        alt_text: Optional[str] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Assign an image to a form field or insert as new image field.

        Returns:
            Updated form JSON or None on error
        """
        try:
            response = requests.post(
                f"{self.base_url}/assign-image",
                json={
                    "form_json": form_json,
                    "image_id": image_id,
                    "s3_uri": s3_uri,
                    "section_index": section_index,
                    "field_index": field_index,
                    "insert_as_new_field": insert_as_new_field,
                    "insert_after_sort_order": insert_after_sort_order,
                    "suggested_label": suggested_label,
                    "alt_text": alt_text,
                    "width": width,
                    "height": height,
                },
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()
            if result.get("success"):
                return result.get("form_json")
            return None
        except requests.RequestException as e:
            logger.error(f"Failed to assign image: {e}")
            return None

    def remove_image_from_field(
        self,
        form_json: Dict[str, Any],
        section_index: int,
        field_index: int,
        remove_field: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Remove an image from a form field.

        Returns:
            Updated form JSON or None on error
        """
        try:
            response = requests.post(
                f"{self.base_url}/remove-image",
                json={
                    "form_json": form_json,
                    "section_index": section_index,
                    "field_index": field_index,
                    "remove_field": remove_field,
                },
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()
            if result.get("success"):
                return result.get("form_json")
            return None
        except requests.RequestException as e:
            logger.error(f"Failed to remove image: {e}")
            return None

    # ─────────────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _get_content_type(filename: str) -> str:
        """Get MIME type from filename."""
        suffix = filename.lower().split(".")[-1] if "." in filename else ""
        content_types = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "gif": "image/gif",
            "webp": "image/webp",
        }
        return content_types.get(suffix, "application/octet-stream")


# ═══════════════════════════════════════════════════════════════════════════════
# Convenience functions
# ═══════════════════════════════════════════════════════════════════════════════

# Default client instance
_default_client: Optional[FormsAPIClient] = None


def get_client() -> FormsAPIClient:
    """Get or create the default API client."""
    global _default_client
    if _default_client is None:
        _default_client = FormsAPIClient()
    return _default_client


def generate_form(
    files: List[Tuple[str, bytes]],
    username: str = "default",
    customer: str = "default",
) -> FormResult:
    """Generate a form from files using the default client."""
    return get_client().generate_form(files, username=username, customer=customer)


def refine_form(
    current_form: Dict[str, Any],
    user_prompt: str,
    username: str = "default",
    customer: str = "default",
) -> FormResult:
    """Refine a form using the default client."""
    return get_client().refine_form(
        current_form, user_prompt, username=username, customer=customer
    )


def get_presigned_url(s3_uri: str, expires_in_seconds: int = 3600) -> Optional[str]:
    """Get presigned URL using the default client."""
    return get_client().get_presigned_url(s3_uri, expires_in_seconds)


def assign_image_to_field(
    form_json: Dict[str, Any],
    image_id: str,
    s3_uri: str,
    section_index: int,
    **kwargs,
) -> Optional[Dict[str, Any]]:
    """Assign image to field using the default client."""
    return get_client().assign_image_to_field(
        form_json, image_id, s3_uri, section_index, **kwargs
    )
