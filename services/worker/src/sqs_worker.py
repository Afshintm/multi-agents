"""SQS Worker - Processes form generation jobs from SQS queue."""

import os
import sys
import json
import time
import logging
import ast
from typing import Optional, Any
from pydantic import BaseModel, Field, ValidationError, model_validator

from common.providers.dynamoDb import get_dynamodb_client
from common.providers.sqs import get_sqs_client
from agents.form_generator.graph import run_form_generator_agent

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


class JobMessage(BaseModel):
    """Job message from SQS. Accepts both snake_case (worker) and camelCase (API) formats."""

    msg_version: int = 1
    customer_id: str
    user_id: str
    job_id: str
    parent_job_id: Optional[str] = None
    original_form_s3_uri: str
    s3_bucket: str
    s3_key: str
    original_file_name: str
    job_type: str = Field(default="new", pattern="^(new|refinement)$")
    last_generated_json_s3_uri: Optional[str] = None
    user_prompt: Optional[str] = None
    content_type: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_payload(cls, data: Any) -> Any:
        """Accept camelCase (API) or snake_case (worker) and derive s3 fields from URI if missing."""
        if not isinstance(data, dict):
            return data
        d = dict(data)

        # Normalize camelCase -> snake_case
        aliases = {
            "msgVersion": "msg_version",
            "jobId": "job_id",
            "customerId": "customer_id",
            "userId": "user_id",
            "parentJobId": "parent_job_id",
            "jobType": "job_type",
            "lastGeneratedJsonS3Uri": "last_generated_json_s3_uri",
            "userPrompt": "user_prompt",
            "contentType": "content_type",
        }
        for camel, snake in aliases.items():
            if camel in d and snake not in d:
                d[snake] = d.pop(camel)

        # Derive s3_bucket, s3_key, original_file_name from original_form_s3_uri when missing
        uri = d.get("original_form_s3_uri")
        if uri and isinstance(uri, str) and uri.startswith("s3://"):
            if not d.get("s3_bucket") or not d.get("s3_key"):
                parts = uri[5:].split("/", 1)  # Skip "s3://"
                d["s3_bucket"] = d.get("s3_bucket") or (parts[0] if parts else "")
                d["s3_key"] = d.get("s3_key") or (parts[1] if len(parts) > 1 else "")
            if not d.get("original_file_name") and d.get("s3_key"):
                d["original_file_name"] = d["s3_key"].split("/")[-1]
            elif not d.get("original_file_name"):
                d["original_file_name"] = "document.pdf"

        return d


class SQSWorker:
    def __init__(self) -> None:
        self.queue_url = os.getenv("SQS_QUEUE_URL")
        if not self.queue_url:
            raise RuntimeError("SQS_QUEUE_URL is not set")
        self.region = os.getenv("AWS_REGION", "ap-southeast-2")
        self.table_name = os.getenv("DYNAMODB_TABLE_NAME") or os.getenv(
            "JOBS_TABLE_NAME", "d-mlops-customer-forms-jobs-status-db"
        )

        # Initialize SQSClient and DynamoDBClient from common providers
        self.sqs = get_sqs_client(queue_url=self.queue_url, region_name=self.region)
        self.ddb = get_dynamodb_client(
            table_name=self.table_name, region_name=self.region
        )

    def _upsert_job(
        self, msg: JobMessage, status: str, extra: Optional[dict] = None
    ) -> None:
        now = int(time.time())
        item = {
            "job_id": msg.job_id,
            "customer_id": msg.customer_id,
            "user_id": msg.user_id,
            "parent_job_id": msg.parent_job_id or "",
            "type": msg.job_type,
            "status": status,
            "updatedAt": now,
            "createdAt": now,
            "artifacts": {
                "original": msg.original_form_s3_uri,
            },
            "msg_version": msg.msg_version,
        }
        if extra:
            item.update(extra)
        # If exists, Dynamo will overwrite; for MVP this is fine
        self.ddb.put_item(item)

    def _set_status(
        self, job_id: str, status: str, extra: Optional[dict] = None
    ) -> None:
        # Simple read-modify-write for MVP
        current = self.ddb.get_item({"job_id": job_id}).get("Item") or {}
        current["status"] = status
        current["updatedAt"] = int(time.time())
        if extra:
            current.update(extra)
        self.ddb.put_item(current)

    def _parse_body(self, body: str) -> JobMessage:
        try:
            # body is a stringified dictionary
            payload = json.loads(body)
            logger.info(f"Payload as json: {payload}")
        except json.JSONDecodeError:
            # API may have sent str(dict). Fallback to literal_eval.
            # body is a stringified dictionary
            payload = ast.literal_eval(body)
            logger.info(f"Payload as literal eval: {payload}")
        return JobMessage(**payload)

    def _process_one(self, raw_message: dict) -> None:
        receipt_handle = raw_message["ReceiptHandle"]
        body = raw_message["Body"]
        try:
            msg = self._parse_body(body)
            logger.info(f"Message parsed: {msg}")
        except (ValidationError, ValueError, SyntaxError) as e:
            logger.error(f"Rejecting message (invalid schema): {e}")
            # discard invalid messages
            self.sqs.delete_message(receipt_handle=receipt_handle)
            return

        # Idempotency check
        existing = self.ddb.get_item({"job_id": msg.job_id}).get("Item")
        if existing and existing.get("status") == "completed":
            logger.info(f"Job {msg.job_id} already completed. Acking and skipping.")
            self.sqs.delete_message(receipt_handle=receipt_handle)
            return

        try:
            # Initialize or move to processing
            if not existing:
                self._upsert_job(msg, "processing")
            else:
                self._set_status(msg.job_id, "processing")

            # Run the pipeline
            final_state = run_form_generator_agent(
                customer_id=msg.customer_id,
                user_id=msg.user_id,
                job_id=msg.job_id,
                parent_job_id=msg.parent_job_id,
                original_form_s3_uri=msg.original_form_s3_uri,
                s3_bucket=msg.s3_bucket,
                s3_key=msg.s3_key,
                original_file_name=msg.original_file_name,
                last_generated_json_s3_uri=msg.last_generated_json_s3_uri,
                user_prompt=msg.user_prompt,
            )

            # LangGraph returns state as dict; support both dict and object attr access
            def _get(k: str, default=None):
                if isinstance(final_state, dict):
                    return final_state.get(k, default)
                return getattr(final_state, k, default)

            # Build artifacts: original, images (EA-336), output
            artifacts = {"artifacts": {"original": msg.original_form_s3_uri}}
            # EA-336: images metadata from image_extractor node
            images_meta_key = _get("images_metadata_s3_key")
            if images_meta_key:
                artifacts["artifacts"][
                    "images_metadata"
                ] = f"s3://{msg.s3_bucket}/{images_meta_key}"
            # Images folder path for reference
            images_folder = f"{msg.customer_id}/{msg.user_id}/{msg.job_id}/images"
            artifacts["artifacts"][
                "images_folder"
            ] = f"s3://{msg.s3_bucket}/{images_folder}"
            # Output JSON - set when pipeline persists to S3
            output_uri = _get("last_generated_json_s3_uri")
            if output_uri:
                artifacts["artifacts"]["output_json"] = (
                    output_uri
                    if output_uri.startswith("s3://")
                    else f"s3://{msg.s3_bucket}/{output_uri}"
                )

            # Mark job as completed with artifacts
            self._set_status(msg.job_id, "completed", extra=artifacts)

            # Ack
            self.sqs.delete_message(receipt_handle=receipt_handle)
            logger.info(f"Job {msg.job_id} completed (MVP skeleton).")

        except Exception as e:
            logger.exception(f"Job {msg.job_id} failed: {e}")
            self._set_status(msg.job_id, "failed", extra={"error_reason": str(e)})
            # Let SQS redrive to DLQ per queue policy; do not delete here.

    def run(self) -> None:
        """
        Process a single SQS message and exit.

        This is designed for KEDA ScaledJobs in Kubernetes:
        - KEDA creates one pod per SQS message
        - Pod processes ONE message and exits cleanly (exit code 0)
        - Kubernetes marks the job as 'Completed'
        - Pod is cleaned up after ttlSecondsAfterFinished (30 min)
        - KEDA scales pods based on SQS queue length

        This approach ensures:
        - Clean pod lifecycle (no Error states or CrashLoopBackOff)
        - Proper resource cleanup
        - Better observability (each pod = one job)
        - Kubernetes Job pattern compliance
        """
        try:
            logger.info(f"Polling SQS: {self.queue_url}")

            # Poll once for a message (long polling for 20 seconds)
            messages = self.sqs.receive_messages(
                max_number=1,
                wait_time_seconds=20,
                visibility_timeout=60,
            )

            if messages:
                for m in messages:
                    self._process_one(m)
                logger.info("Message processed successfully. Exiting with success.")
            else:
                logger.info("No messages found in queue. Exiting with success.")
                # Exit cleanly so Kubernetes marks the Job as 'Completed' (not Error)
                sys.exit(0)
        except Exception as e:
            logger.exception(f"Error in running sqs worker: {e}")
            sys.exit(1)


if __name__ == "__main__":
    worker = SQSWorker()
    worker.run()
