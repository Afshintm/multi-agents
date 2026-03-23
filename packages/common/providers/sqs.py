from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from botocore.config import Config

DEFAULT_REGION = "ap-southeast-2"
DEFAULT_PROFILE = "default"

logger = logging.getLogger(__name__)


# Strongly typed message shape for safer downstream handling.
@dataclass
class ReceivedMessage:
    message_id: str
    receipt_handle: str
    body: str
    attributes: Dict[str, Any]
    message_attributes: Dict[str, Any]

    def body_json(self) -> Dict[str, Any]:
        return json.loads(self.body)


class SQSClient:
    def __init__(
        self,
        queue_url: str,
        region_name: Optional[str] = None,
        profile_name: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
    ) -> None:
        self.queue_url = queue_url
        self.region_name = region_name or os.getenv("AWS_REGION") or DEFAULT_REGION

        profile_from_env = os.getenv("AWS_PROFILE")
        self.profile_name = profile_name or (
            profile_from_env if profile_from_env else None
        )

        use_irsa = os.getenv("AWS_WEB_IDENTITY_TOKEN_FILE") and os.getenv(
            "AWS_ROLE_ARN"
        )

        logger.info(
            f"Initializing SQSClient for queue: {queue_url}, region: {self.region_name}, "
            f"auth: {self.profile_name or 'IRSA' if use_irsa else 'default-chain'}"
        )

        try:
            # Consistent retries/timeouts via botocore Config.
            self._config = Config(
                retries={"max_attempts": 5, "mode": "standard"},
                connect_timeout=10,
                read_timeout=30,
                user_agent_extra="abcd-mlops-forms/1.0",
            )

            if aws_access_key_id and aws_secret_access_key:
                self.session = boto3.Session(
                    aws_access_key_id=aws_access_key_id,
                    aws_secret_access_key=aws_secret_access_key,
                    aws_session_token=aws_session_token,
                    region_name=self.region_name,
                )
                logger.info("Using direct AWS credentials")
            elif use_irsa:
                self.session = boto3.Session(region_name=self.region_name)
                logger.info(f"Using IRSA with role: {os.getenv('AWS_ROLE_ARN')}")
            elif self.profile_name:
                self.session = boto3.Session(
                    profile_name=self.profile_name, region_name=self.region_name
                )
                logger.info(f"Using AWS profile: {self.profile_name}")
            else:
                self.session = boto3.Session(region_name=self.region_name)
                logger.info("Using default AWS credential chain")

            self.client = self.session.client("sqs", config=self._config)
            self.is_fifo = self._queue_is_fifo(queue_url)
            self._validate_queue_url_region(queue_url, self.region_name)
            logger.info("✓ SQS client initialized successfully")
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            error_message = e.response["Error"]["Message"]
            logger.error(f"AWS ClientError: {error_code} - {error_message}")
            raise
        except BotoCoreError as e:
            logger.error(f"BotoCoreError: {str(e)}")
            raise

    # Validate queue URL format and region consistency.
    def _validate_queue_url_region(self, queue_url: str, region_name: str) -> None:
        try:
            host = queue_url.split("//", 1)[1].split("/", 1)[0]
            parts = host.split(".")
            # Expect format: sqs.<region>.amazonaws.com
            if (
                len(parts) >= 4
                and parts[0] == "sqs"
                and parts[2] == "amazonaws"
                and parts[1] != region_name
            ):
                logger.warning(
                    f"Queue URL region '{parts[1]}' does not match configured region '{region_name}'"
                )
        except Exception:
            # Best-effort validation only
            pass

    def _queue_is_fifo(self, queue_url: str) -> bool:
        return queue_url.rstrip().endswith(".fifo")

    def send_message(
        self,
        body: str,
        delay_seconds: Optional[int] = None,
        message_group_id: Optional[str] = None,
        message_deduplication_id: Optional[str] = None,
        message_attributes: Optional[Dict[str, Any]] = None,
    ) -> str:
        # Enforce FIFO requirements when applicable.
        if self.is_fifo and not message_group_id:
            raise ValueError("FIFO queue requires message_group_id")
        params: Dict[str, Any] = {
            "QueueUrl": self.queue_url,
            "MessageBody": body,
        }
        if delay_seconds is not None:
            params["DelaySeconds"] = delay_seconds
        if message_attributes:
            params["MessageAttributes"] = message_attributes
        # FIFO queue support (optional)
        if message_group_id:
            params["MessageGroupId"] = message_group_id
        if message_deduplication_id:
            params["MessageDeduplicationId"] = message_deduplication_id

        response = self.client.send_message(**params)
        return response["MessageId"]

    def send_message_json(
        self,
        payload: Dict[str, Any],
        delay_seconds: Optional[int] = None,
        message_group_id: Optional[str] = None,
        message_deduplication_id: Optional[str] = None,
        message_attributes: Optional[Dict[str, Any]] = None,
    ) -> str:
        body = json.dumps(payload)
        return self.send_message(
            body=body,
            delay_seconds=delay_seconds,
            message_group_id=message_group_id,
            message_deduplication_id=message_deduplication_id,
            message_attributes={
                **(message_attributes or {}),
                "content-type": {
                    "DataType": "String",
                    "StringValue": "application/json",
                },
            },
        )

    # Batch send for efficiency (max 10).
    def send_message_batch_json(
        self,
        payloads: List[Dict[str, Any]],
        message_group_id: Optional[str] = None,
        deduplication_id_for: Optional[Callable[[Dict[str, Any]], str]] = None,
    ) -> List[str]:
        if self.is_fifo and not message_group_id:
            raise ValueError("FIFO queue requires message_group_id for batch sends")
        if not payloads:
            return []
        entries: List[Dict[str, Any]] = []
        for idx, payload in enumerate(payloads[:10]):
            entry: Dict[str, Any] = {
                "Id": str(idx),
                "MessageBody": json.dumps(payload),
                "MessageAttributes": {
                    "content-type": {
                        "DataType": "String",
                        "StringValue": "application/json",
                    }
                },
            }
            if self.is_fifo:
                entry["MessageGroupId"] = message_group_id  # required
                if deduplication_id_for:
                    entry["MessageDeduplicationId"] = deduplication_id_for(payload)
            entries.append(entry)
        resp = self.client.send_message_batch(QueueUrl=self.queue_url, Entries=entries)
        failed = resp.get("Failed", [])
        if failed:
            raise RuntimeError(
                f"SQS batch send failed for {len(failed)} entries: {failed}"
            )
        return [s["MessageId"] for s in resp.get("Successful", [])]

    def receive_messages(
        self,
        max_number: int = 1,
        wait_time_seconds: int = 20,
        visibility_timeout: Optional[int] = 60,
        message_attribute_names: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {
            "QueueUrl": self.queue_url,
            "MaxNumberOfMessages": max(1, min(max_number, 10)),
            "WaitTimeSeconds": max(0, min(wait_time_seconds, 20)),
        }
        if visibility_timeout is not None:
            params["VisibilityTimeout"] = visibility_timeout
        params["MessageAttributeNames"] = message_attribute_names or ["All"]
        params["AttributeNames"] = ["All"]

        resp = self.client.receive_message(**params)
        return resp.get("Messages", [])

    # Typed receive for safer handling.
    def receive_messages_typed(
        self,
        max_number: int = 1,
        wait_time_seconds: int = 20,
        visibility_timeout: Optional[int] = 60,
    ) -> List[ReceivedMessage]:
        raw = self.receive_messages(
            max_number=max_number,
            wait_time_seconds=wait_time_seconds,
            visibility_timeout=visibility_timeout,
            message_attribute_names=["All"],
        )
        typed: List[ReceivedMessage] = []
        for m in raw:
            typed.append(
                ReceivedMessage(
                    message_id=m.get("MessageId", ""),
                    receipt_handle=m["ReceiptHandle"],
                    body=m.get("Body", ""),
                    attributes=m.get("Attributes", {}),
                    message_attributes=m.get("MessageAttributes", {}),
                )
            )
        return typed

    # JSON receive helper.
    def receive_messages_json(
        self,
        max_number: int = 1,
        wait_time_seconds: int = 20,
        visibility_timeout: Optional[int] = 60,
    ) -> List[Tuple[ReceivedMessage, Dict[str, Any]]]:
        results: List[Tuple[ReceivedMessage, Dict[str, Any]]] = []
        for rm in self.receive_messages_typed(
            max_number, wait_time_seconds, visibility_timeout
        ):
            try:
                results.append((rm, rm.body_json()))
            except json.JSONDecodeError:
                # Skip non-JSON bodies; caller can decide behavior
                logger.warning(f"Non-JSON message received: {rm.message_id}")
        return results

    def delete_message(self, receipt_handle: str) -> None:
        self.client.delete_message(
            QueueUrl=self.queue_url, ReceiptHandle=receipt_handle
        )

    def change_message_visibility(
        self, receipt_handle: str, visibility_timeout: int
    ) -> None:
        self.client.change_message_visibility(
            QueueUrl=self.queue_url,
            ReceiptHandle=receipt_handle,
            VisibilityTimeout=visibility_timeout,
        )

    # Batch delete for efficiency (max 10).
    def delete_message_batch(self, receipt_handles: List[str]) -> None:
        if not receipt_handles:
            return
        entries = [
            {"Id": str(i), "ReceiptHandle": rh}
            for i, rh in enumerate(receipt_handles[:10])
        ]
        resp = self.client.delete_message_batch(
            QueueUrl=self.queue_url, Entries=entries
        )
        failed = resp.get("Failed", [])
        if failed:
            raise RuntimeError(
                f"SQS batch delete failed for {len(failed)} entries: {failed}"
            )

    def get_queue_attributes(
        self, attributes: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"QueueUrl": self.queue_url}
        if attributes:
            params["AttributeNames"] = attributes
        else:
            params["AttributeNames"] = ["All"]
        resp = self.client.get_queue_attributes(**params)
        return resp.get("Attributes", {})

    def purge(self) -> None:
        self.client.purge_queue(QueueUrl=self.queue_url)

    # Context manager to auto-ack on success.
    def process_message(self, received: ReceivedMessage):
        """
        Usage:
            for rm in client.receive_messages_typed():
                with client.process_message(rm):
                    ... do work ...
        On success, deletes the message. On exception, leaves it for redrive.
        """

        class _Processor:
            def __enter__(_self):
                return received

            def __exit__(_self, exc_type, exc, tb):
                if exc_type is None:
                    try:
                        self.delete_message(received.receipt_handle)
                    except Exception as delete_error:
                        logger.error(
                            f"Failed to delete message {received.message_id}: {delete_error}"
                        )
                # Do not suppress exceptions
                return False

        return _Processor()

    def __repr__(self) -> str:
        return f"SQSClient(queue_url={self.queue_url}, region_name={self.region_name}, profile_name={self.profile_name})"


def get_sqs_client(
    queue_url: str,
    region_name: Optional[str] = None,
    profile_name: Optional[str] = None,
) -> SQSClient:
    return SQSClient(
        queue_url=queue_url, region_name=region_name, profile_name=profile_name
    )
