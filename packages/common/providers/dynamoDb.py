# DynamoDB client utilities for data storage and retrieval.

import os
import logging
from typing import Optional, Dict, Any
import boto3
from botocore.exceptions import ClientError, BotoCoreError

DEFAULT_REGION = "ap-southeast-2"
DEFAULT_PROFILE = "default"

# Configure logging
logger = logging.getLogger(__name__)


class DynamoDBClient:
    def __init__(
        self,
        table_name: str,
        region_name: Optional[str] = DEFAULT_REGION,
        profile_name: Optional[str] = DEFAULT_PROFILE,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
    ):
        self.table_name = table_name
        self.region_name = region_name or os.getenv("AWS_REGION") or DEFAULT_REGION
        # Set profile from parameter or environment (only if explicitly set and not empty)
        profile_from_env = os.getenv("AWS_PROFILE")
        self.profile_name = profile_name or (
            profile_from_env if profile_from_env else None
        )

        # Detect IRSA (IAM Roles for Service Accounts) in Kubernetes
        use_irsa = os.getenv("AWS_WEB_IDENTITY_TOKEN_FILE") and os.getenv(
            "AWS_ROLE_ARN"
        )

        logger.info(
            f"Initializing DynamoDBClient for table: {self.table_name}, region: {self.region_name}, "
            f"auth: {self.profile_name or 'IRSA' if use_irsa else 'default-chain'}"
        )

        try:
            # Create boto3 session
            if aws_access_key_id and aws_secret_access_key:
                # Use direct credentials
                self.session = boto3.Session(
                    aws_access_key_id=aws_access_key_id,
                    aws_secret_access_key=aws_secret_access_key,
                    aws_session_token=aws_session_token,
                    region_name=self.region_name,
                )
                logger.info("Using direct AWS credentials")
            elif use_irsa:
                # Use IRSA (Kubernetes service account credentials)
                self.session = boto3.Session(region_name=self.region_name)
                logger.info(f"Using IRSA with role: {os.getenv('AWS_ROLE_ARN')}")
            elif self.profile_name:
                # Use profile-based credentials (SSO or configured profile)
                self.session = boto3.Session(
                    profile_name=self.profile_name, region_name=self.region_name
                )
                logger.info(f"Using AWS profile: {self.profile_name}")
            else:
                # Use default credential chain (environment variables, EC2 instance profile, etc.)
                self.session = boto3.Session(region_name=self.region_name)
                logger.info("Using default AWS credential chain")

            # Ensure both client and resource use the SAME session and region
            self.dynamodb_client = self.session.client("dynamodb")
            self.dynamodb_resource = self.session.resource("dynamodb")
            logger.info("✓ DynamoDB client initialized successfully")

        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            error_message = e.response["Error"]["Message"]
            logger.error(f"AWS ClientError: {error_code} - {error_message}")

            if error_code == "ExpiredToken":
                logger.error("AWS credentials expired. Please run: make auth")
            raise

        except BotoCoreError as e:
            logger.error(f"BotoCoreError: {str(e)}")
            raise

    def _verify_table_access(self) -> None:
        """Verify access to the DynamoDB table."""
        try:
            self.dynamodb_client.describe_table(TableName=self.table_name)
            logger.info(f"✓ Verified access to table: {self.table_name}")
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            if error_code == "404":
                logger.warning(f"Table '{self.table_name}' not found")
            else:
                logger.warning(f"Could not verify table access: {e}")

    def get_table(self):
        # Use the resource bound to the configured session/region
        return self.dynamodb_resource.Table(self.table_name)

    def put_item(self, item: Dict[str, Any]):
        return self.get_table().put_item(Item=item)

    def get_item(self, key: Dict[str, Any]):
        return self.get_table().get_item(Key=key)

    def delete_item(self, key: Dict[str, Any]):
        return self.get_table().delete_item(Key=key)

    def __repr__(self) -> str:
        return f"DynamoDBClient(table_name={self.table_name}, region_name={self.region_name}, profile_name={self.profile_name})"


def get_dynamodb_client(
    table_name: str,
    region_name: Optional[str] = None,
    profile_name: Optional[str] = None,
):
    return DynamoDBClient(
        table_name=table_name, region_name=region_name, profile_name=profile_name
    )
