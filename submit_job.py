#!/usr/bin/env python3
"""
Submit a form generation job: upload file to S3, create DynamoDB record, send SQS message.

Flow:
  1. Upload input file to s3://{bucket}/{customer_id}/{user_id}/{job_id}/original/{filename}
  2. Create DynamoDB record with status "pending"
  3. Send SQS message for worker to process

Prerequisites:
  - AWS auth (make auth)
  - Env: SQS_QUEUE_URL, UPLOAD_BUCKET (or mlops-customers-forms-tests), JOBS_TABLE_NAME (or abcd-forms-jobs)

Usage:
  poetry run python submit_job.py <file_path> --customer-id Customer1 --user-id user1 [--job-id my-job-1]
"""
import argparse
import os
import sys
import time
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT / "packages"))

BUCKET = os.getenv("UPLOAD_BUCKET", "mlops-customers-forms-tests")
TABLE = os.getenv("JOBS_TABLE_NAME", os.getenv("DYNAMODB_TABLE_NAME", "d-mlops-customer-forms-jobs-status-db"))
QUEUE_URL = os.getenv("SQS_QUEUE_URL")
REGION = os.getenv("AWS_REGION", "ap-southeast-2")


def main():
    parser = argparse.ArgumentParser(description="Submit form generation job to SQS")
    parser.add_argument("file_path", type=Path, help="Local path to PDF/DOCX file")
    parser.add_argument("--customer-id", required=True, help="Customer ID")
    parser.add_argument("--user-id", required=True, help="User ID")
    parser.add_argument("--job-id", help="Job ID (default: uuid)")
    parser.add_argument("--job-type", default="new", choices=["new", "refinement"])
    args = parser.parse_args()

    if not args.file_path.exists():
        print(f"ERROR: File not found: {args.file_path}")
        sys.exit(1)
    if not QUEUE_URL:
        print("ERROR: SQS_QUEUE_URL env var is required")
        sys.exit(1)

    job_id = args.job_id or str(uuid.uuid4())
    filename = args.file_path.name
    s3_key = f"{args.customer_id}/{args.user_id}/{job_id}/original/{filename}"
    original_uri = f"s3://{BUCKET}/{s3_key}"

    from common.providers.s3 import get_s3_client
    from common.providers.sqs import get_sqs_client
    from common.providers.dynamoDb import get_dynamodb_client

    # 1. Upload to S3
    print(f"Uploading {args.file_path} to s3://{BUCKET}/{s3_key} ...")
    s3 = get_s3_client(bucket_name=BUCKET, region_name=REGION)
    if not s3.upload_file(str(args.file_path), s3_key):
        print("ERROR: S3 upload failed")
        sys.exit(1)
    print("Upload OK.")

    # 2. Create DynamoDB record (pending) - matches sqs_worker format
    now = int(time.time())
    ddb = get_dynamodb_client(table_name=TABLE, region_name=REGION)
    item = {
        "job_id": job_id,
        "customer_id": args.customer_id,
        "user_id": args.user_id,
        "parent_job_id": "",
        "type": args.job_type,
        "status": "pending",
        "updatedAt": now,
        "createdAt": now,
        "artifacts": {"original": original_uri},
        "msg_version": 1,
    }
    ddb.put_item(item)
    print(f"DynamoDB record created (status=pending) for job_id={job_id}")

    # 3. Send SQS message
    message_body = {
        "msg_version": 1,
        "job_id": job_id,
        "customer_id": args.customer_id,
        "user_id": args.user_id,
        "job_type": args.job_type,
        "original_form_s3_uri": original_uri,
        "s3_bucket": BUCKET,
        "s3_key": s3_key,
        "original_file_name": filename,
        "content_type": "application/pdf"
        if filename.lower().endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    sqs = get_sqs_client(queue_url=QUEUE_URL, region_name=REGION)
    msg_id = sqs.send_message_json(
        payload=message_body,
        message_attributes={
            "customer_id": {"DataType": "String", "StringValue": args.customer_id},
            "user_id": {"DataType": "String", "StringValue": args.user_id},
            "job_id": {"DataType": "String", "StringValue": job_id},
        },
    )
    print(f"SQS message sent (MessageId={msg_id})")
    print(f"\nJob submitted: job_id={job_id}")
    print(f"Check status: GET /jobs/{job_id} or run worker to process.")


if __name__ == "__main__":
    main()
