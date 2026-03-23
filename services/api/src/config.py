"""
abcd Forms API - Configuration

Settings, feature flags, and configuration management.
"""

import os
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# Feature Flags
# ═══════════════════════════════════════════════════════════════════════════════

# When False: Direct Claude calls (synchronous, faster for dev)
# When True: SQS + Worker pipeline (async, production-ready)
USE_ASYNC_PIPELINE = os.getenv("USE_ASYNC_PIPELINE", "false").lower() == "true"


# ═══════════════════════════════════════════════════════════════════════════════
# Settings
# ═══════════════════════════════════════════════════════════════════════════════


class Settings(BaseModel):
    """Application settings loaded from environment variables."""

    aws_region: str = Field(
        default_factory=lambda: os.getenv("AWS_REGION", "ap-southeast-2")
    )
    aws_profile: str = Field(default_factory=lambda: os.getenv("AWS_PROFILE", ""))
    s3_bucket: str = Field(
        default_factory=lambda: os.getenv(
            "UPLOAD_BUCKET", "mlops-customers-forms-tests"
        )
    )
    sqs_queue_url: str = Field(default_factory=lambda: os.getenv("JOBS_QUEUE_URL", ""))
    dynamodb_table: str = Field(
        default_factory=lambda: os.getenv(
            "JOBS_TABLE_NAME", "d-mlops-customer-forms-jobs-status-db"
        )
    )
    bedrock_model_id: str = Field(
        default_factory=lambda: os.getenv(
            "FORM_GENERATOR_AGENT_BEDROCK_INFERENCE_PROFILE_ID",
            os.getenv(
                "FORM_GENERATOR_AGENT_BEDROCK_MODEL_ID",
                "au.anthropic.claude-sonnet-4-5-20250929-v1:0",
            ),
        )
    )
    refinement_model_id: str = Field(
        default_factory=lambda: os.getenv(
            "VALIDATION_AGENT_BEDROCK_INFERENCE_PROFILE_ID",
            os.getenv(
                "VALIDATION_AGENT_BEDROCK_MODEL_ID",
                "au.anthropic.claude-haiku-4-5-20251001-v1:0",
            ),
        )
    )

    def validate_async(self) -> None:
        """Validate settings required for async pipeline."""
        if not self.s3_bucket:
            raise ValueError("UPLOAD_BUCKET env var is required for async mode")
        if not self.sqs_queue_url:
            raise ValueError("JOBS_QUEUE_URL env var is required for async mode")
        if not self.dynamodb_table:
            raise ValueError("JOBS_TABLE_NAME env var is required for async mode")


# Global settings instance
settings = Settings()
