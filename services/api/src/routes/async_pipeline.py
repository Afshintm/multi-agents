"""
abcd Forms API - Async Pipeline Routes

SQS + Worker pipeline endpoints for async form generation.
"""

import time
import uuid
import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from ..models import (
    PresignRequest,
    PresignResponse,
    StartJobRequest,
    StartJobResponse,
    SubmitJobWithFileResponse,
    JobStatusResponse,
    JobStatus,
)
from ..config import settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["async"])

# Thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=4)

# AWS client getters (will be set by main app)
_get_s3 = None
_get_sqs = None
_get_dynamodb = None


def set_aws_client_getters(s3_getter, sqs_getter, dynamodb_getter):
    """Set functions to get AWS clients."""
    global _get_s3, _get_sqs, _get_dynamodb
    _get_s3 = s3_getter
    _get_sqs = sqs_getter
    _get_dynamodb = dynamodb_getter


async def _run_in_executor(func, *args, **kwargs):
    """Run a blocking function in the thread pool executor."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(executor, lambda: func(*args, **kwargs))


@router.post("/upload-url", response_model=PresignResponse)
async def get_presigned_upload_url(req: PresignRequest) -> PresignResponse:
    """Get a pre-signed S3 URL for file upload."""
    try:
        settings.validate_async()
        s3 = _get_s3()

        url = await _run_in_executor(
            lambda: s3.generate_presigned_upload_url(
                key=req.key,
                content_type=req.content_type,
                expires_in_seconds=req.expires_in_seconds,
            )
        )

        headers = {"Content-Type": req.content_type}
        return PresignResponse(
            url=url, headers=headers, bucket=settings.s3_bucket, key=req.key
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _create_dynamodb_job_record(
    dynamo, job_id, customer_id, user_id, job_type, original_uri
):
    """Create DynamoDB record with status pending (matches sqs_worker format)."""
    now = int(time.time())
    item = {
        "job_id": job_id,
        "customer_id": customer_id,
        "user_id": user_id,
        "parent_job_id": "",
        "type": job_type,
        "status": "pending",
        "updatedAt": now,
        "createdAt": now,
        "artifacts": {"original": original_uri},
        "msg_version": 1,
    }
    dynamo.put_item(item)


@router.post("/jobs/upload", response_model=SubmitJobWithFileResponse)
async def submit_job_with_file(
    file: UploadFile = File(...),
    customer_id: str = Form(...),
    user_id: str = Form(...),
    job_id: Optional[str] = Form(None),
    job_type: str = Form("new"),
) -> SubmitJobWithFileResponse:
    """Upload file to S3, create DynamoDB record (pending), send SQS message.
    All-in-one: upload to customer_id/user_id/job_id/original/filename.
    """
    try:
        settings.validate_async()
        s3 = _get_s3()
        sqs = _get_sqs()
        dynamo = _get_dynamodb()
        jid = job_id or str(uuid.uuid4())
        bucket = settings.s3_bucket

        s3_key = (
            f"{customer_id}/{user_id}/{jid}/original/{file.filename or 'document.pdf'}"
        )
        original_uri = f"s3://{bucket}/{s3_key}"

        # 1. Upload file to S3
        content = await file.read()
        content_type = file.content_type or "application/pdf"
        ok = await _run_in_executor(
            lambda: s3.upload_file_object(content, s3_key, content_type=content_type)
        )
        if not ok:
            raise HTTPException(status_code=500, detail="S3 upload failed")

        # 2. Create DynamoDB record (pending)
        await _run_in_executor(
            _create_dynamodb_job_record,
            dynamo,
            jid,
            customer_id,
            user_id,
            job_type,
            original_uri,
        )

        # 3. Send SQS message
        message_body = {
            "msg_version": 1,
            "job_id": jid,
            "customer_id": customer_id,
            "user_id": user_id,
            "job_type": job_type,
            "original_form_s3_uri": original_uri,
            "s3_bucket": bucket,
            "s3_key": s3_key,
            "original_file_name": file.filename or "document.pdf",
            "content_type": content_type,
        }
        message_id = await _run_in_executor(
            lambda: sqs.send_message_json(
                payload=message_body,
                message_attributes={
                    "customer_id": {"DataType": "String", "StringValue": customer_id},
                    "user_id": {"DataType": "String", "StringValue": user_id},
                    "job_id": {"DataType": "String", "StringValue": jid},
                },
            )
        )

        return SubmitJobWithFileResponse(
            job_id=jid,
            status=JobStatus.PENDING,
            queue_message_id=message_id,
            bucket=bucket,
            key=s3_key,
            s3_uri=original_uri,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Submit job with file failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/jobs", response_model=StartJobResponse)
async def start_job(req: StartJobRequest) -> StartJobResponse:
    """Start an async form generation job (queued via SQS).
    Expects file already uploaded to S3 at req.key (customer_id/user_id/job_id/original/filename).
    Creates DynamoDB record (pending) then sends SQS message for worker to process.
    """
    try:
        settings.validate_async()
        sqs = _get_sqs()
        dynamo = _get_dynamodb()
        job_id = req.job_id or str(uuid.uuid4())
        bucket = req.bucket or settings.s3_bucket

        original_uri = f"s3://{bucket}/{req.key}"
        original_file_name = req.key.split("/")[-1] if "/" in req.key else req.key

        # Create DynamoDB record (pending) before SQS - worker will update to processing/completed
        await _run_in_executor(
            _create_dynamodb_job_record,
            dynamo,
            job_id,
            req.customer_id,
            req.user_id,
            req.job_type,
            original_uri,
        )

        message_body = {
            "msg_version": 1,
            "job_id": job_id,
            "customer_id": req.customer_id,
            "user_id": req.user_id,
            "job_type": req.job_type,
            "original_form_s3_uri": original_uri,
            "s3_bucket": bucket,
            "s3_key": req.key,
            "original_file_name": original_file_name,
            "content_type": req.content_type or "application/pdf",
            "user_prompt": req.user_prompt,
        }

        message_id = await _run_in_executor(
            lambda: sqs.send_message_json(
                payload=message_body,
                message_attributes={
                    "customer_id": {
                        "DataType": "String",
                        "StringValue": req.customer_id,
                    },
                    "user_id": {"DataType": "String", "StringValue": req.user_id},
                    "job_id": {"DataType": "String", "StringValue": job_id},
                },
            )
        )

        return StartJobResponse(
            job_id=job_id,
            status=JobStatus.PENDING,
            queue_message_id=message_id,
            bucket=bucket,
            key=req.key,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str) -> JobStatusResponse:
    """Get the status of an async job."""
    try:
        settings.validate_async()
        dynamo = _get_dynamodb()

        response = await _run_in_executor(
            lambda: dynamo.get_item(key={"job_id": job_id})
        )
        item = response.get("Item")

        if not item:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        return JobStatusResponse(
            job_id=job_id,
            status=JobStatus(item.get("status", "pending")),
            created_at=item.get("createdAt"),
            updated_at=item.get("updatedAt"),
            result_key=item.get("artifacts", {}).get("output_json"),
            error_reason=item.get("error_reason"),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error getting job status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/jobs/{job_id}/result")
async def get_job_result(job_id: str) -> dict:
    """Get the result of a completed job."""
    try:
        settings.validate_async()
        dynamo = _get_dynamodb()
        s3 = _get_s3()

        response = await _run_in_executor(
            lambda: dynamo.get_item(key={"job_id": job_id})
        )
        item = response.get("Item")

        if not item:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        status = item.get("status")
        if status != "completed":
            raise HTTPException(
                status_code=400,
                detail=f"Job {job_id} is not completed (status: {status})",
            )

        result_uri = item.get("artifacts", {}).get("output_json")
        if not result_uri:
            raise HTTPException(status_code=404, detail="Result not found")

        # Parse S3 URI and generate pre-signed download URL
        if result_uri.startswith("s3://"):
            bucket, key = s3.parse_s3_uri(result_uri)

            download_url = await _run_in_executor(
                lambda: s3.generate_presigned_download_url(
                    key=key, expires_in_seconds=900
                )
            )

            return {
                "job_id": job_id,
                "result_url": download_url,
                "bucket": bucket,
                "key": key,
            }
        else:
            raise HTTPException(status_code=500, detail="Invalid result URI format")

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error getting job result: {e}")
        raise HTTPException(status_code=500, detail=str(e))
