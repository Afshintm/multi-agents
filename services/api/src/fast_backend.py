"""
abcd MLOps Forms - FastAPI Backend

Main application entry point.

Endpoints:
- POST /upload-url      - Get pre-signed S3 URL for file upload
- POST /jobs            - Start a new form generation job
- GET  /jobs/{job_id}   - Get job status
- POST /generate        - Direct form generation (sync Claude, async endpoint)
- POST /refine          - Direct form refinement (sync Claude, async endpoint)
- GET  /health          - Health check

Feature Flags:
- USE_ASYNC_PIPELINE: When True, uses SQS + Worker. When False, uses direct Claude calls.
"""

import sys
import logging
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Add packages/common to path for providers import
_packages_path = Path(__file__).parent.parent.parent.parent / "packages"
if _packages_path.exists():
    sys.path.insert(0, str(_packages_path))

# Local imports
from .config import settings, USE_ASYNC_PIPELINE
from .routes import direct_router, async_router, images_router
from .services.claude_service import set_bedrock_getter
from .services.image_service import set_bedrock_getter as set_image_bedrock_getter
from .routes.async_pipeline import set_aws_client_getters
from .routes.images import set_s3_client_getter

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=4)

# ═══════════════════════════════════════════════════════════════════════════════
# AWS Providers Import
# ═══════════════════════════════════════════════════════════════════════════════

try:
    from common.providers import (
        get_s3_client,
        get_sqs_client,
        get_dynamodb_client,
        BedrockClient,
        S3Client,
        SQSClient,
        DynamoDBClient,
    )

    PROVIDERS_AVAILABLE = True
except ImportError as e:
    logging.warning(f"Could not import from common.providers: {e}")
    PROVIDERS_AVAILABLE = False
    S3Client = None  # type: ignore
    SQSClient = None  # type: ignore
    DynamoDBClient = None  # type: ignore
    BedrockClient = None  # type: ignore


# ═══════════════════════════════════════════════════════════════════════════════
# AWS Clients (Lazy Initialization)
# ═══════════════════════════════════════════════════════════════════════════════

_s3_client = None
_sqs_client = None
_dynamodb_client = None
_bedrock_client = None


def get_s3() -> "S3Client":
    """Get or create S3 client."""
    global _s3_client
    if _s3_client is None:
        if PROVIDERS_AVAILABLE and settings.s3_bucket:
            _s3_client = get_s3_client(
                bucket_name=settings.s3_bucket,
                region_name=settings.aws_region,
                profile_name=settings.aws_profile or None,
            )
            logger.info(f"✓ S3 client initialized for bucket: {settings.s3_bucket}")
        else:
            raise ValueError(
                "S3 client not available - check UPLOAD_BUCKET env var and providers"
            )
    return _s3_client


def get_sqs() -> "SQSClient":
    """Get or create SQS client."""
    global _sqs_client
    if _sqs_client is None:
        if PROVIDERS_AVAILABLE and settings.sqs_queue_url:
            _sqs_client = get_sqs_client(
                queue_url=settings.sqs_queue_url,
                region_name=settings.aws_region,
                profile_name=settings.aws_profile or None,
            )
            logger.info(
                f"✓ SQS client initialized for queue: {settings.sqs_queue_url[:50]}..."
            )
        else:
            raise ValueError(
                "SQS client not available - check JOBS_QUEUE_URL env var and providers"
            )
    return _sqs_client


def get_dynamodb() -> "DynamoDBClient":
    """Get or create DynamoDB client."""
    global _dynamodb_client
    if _dynamodb_client is None:
        if PROVIDERS_AVAILABLE and settings.dynamodb_table:
            _dynamodb_client = get_dynamodb_client(
                table_name=settings.dynamodb_table,
                region_name=settings.aws_region,
                profile_name=settings.aws_profile or None,
            )
            logger.info(
                f"✓ DynamoDB client initialized for table: {settings.dynamodb_table}"
            )
        else:
            raise ValueError(
                "DynamoDB client not available - check JOBS_TABLE_NAME env var and providers"
            )
    return _dynamodb_client


def get_bedrock() -> "BedrockClient":
    """Get or create Bedrock client."""
    global _bedrock_client
    if _bedrock_client is None:
        if PROVIDERS_AVAILABLE:
            _bedrock_client = BedrockClient.get_instance(
                region_name=settings.aws_region,
                profile_name=settings.aws_profile or None,
                model_id=settings.bedrock_model_id,
            )
            logger.info(
                f"✓ Bedrock client initialized with model: {settings.bedrock_model_id}"
            )
        else:
            raise ValueError("Bedrock client not available - check providers")
    return _bedrock_client


# ═══════════════════════════════════════════════════════════════════════════════
# Configure Services with Client Getters
# ═══════════════════════════════════════════════════════════════════════════════

# Set up Claude service with Bedrock client
set_bedrock_getter(get_bedrock)

# Set up image service with Bedrock client (for Claude Vision analysis)
set_image_bedrock_getter(get_bedrock)

# Set up async pipeline routes with AWS clients
set_aws_client_getters(get_s3, get_sqs, get_dynamodb)

# Set up images routes with S3 client
set_s3_client_getter(get_s3)


# ═══════════════════════════════════════════════════════════════════════════════
# FastAPI Application
# ═══════════════════════════════════════════════════════════════════════════════

app = FastAPI(
    title="abcd Forms API",
    description="AI-powered form generation from documents",
    version="1.0.0",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(direct_router)
app.include_router(async_router)
app.include_router(images_router)


# ═══════════════════════════════════════════════════════════════════════════════
# Core Endpoints
# ═══════════════════════════════════════════════════════════════════════════════


@app.get("/health")
async def health() -> dict:
    """Health check endpoint."""
    return {
        "status": "ok",
        "mode": "async" if USE_ASYNC_PIPELINE else "direct",
        "model": settings.bedrock_model_id,
    }


@app.get("/config")
async def get_config() -> dict:
    """Get current configuration (for debugging)."""
    return {
        "use_async_pipeline": USE_ASYNC_PIPELINE,
        "aws_region": settings.aws_region,
        "bedrock_model_id": settings.bedrock_model_id,
        "s3_bucket": settings.s3_bucket or "(not configured)",
        "sqs_queue_url": (
            settings.sqs_queue_url[:50] + "..."
            if settings.sqs_queue_url
            else "(not configured)"
        ),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Startup/Shutdown Events
# ═══════════════════════════════════════════════════════════════════════════════


@app.on_event("startup")
async def startup_event():
    """Initialize resources on startup."""
    logger.info(
        f"Starting abcd Forms API (mode: {'async' if USE_ASYNC_PIPELINE else 'direct'})"
    )
    logger.info(f"Bedrock model: {settings.bedrock_model_id}")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup resources on shutdown."""
    executor.shutdown(wait=True)
    logger.info("abcd Forms API shutdown complete")
