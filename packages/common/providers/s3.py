"""
AWS S3 client utilities for data storage and retrieval.

This module provides a wrapper for AWS S3 operations including:
- File upload/download
- Bucket operations
- Data archival
"""

import os
import json
import logging
from typing import List, Optional, Dict, Any, Tuple, Iterable
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from pathlib import Path
from botocore.config import Config
from .env_provider import get_default_region, get_default_profile

# Configure logging
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# Default configuration
DEFAULT_REGION = get_default_region()
DEFAULT_PROFILE = get_default_profile()


class S3Client:
    """
    Wrapper for AWS S3 operations.

    Provides access to:
    - File upload and download
    - Bucket management
    - Batch operations
    - Data archival

    Example:
        >>> client = S3Client(bucket_name="my-bucket", profile_name="default")
        >>> client.upload_file("data.csv", "data/data.csv")
        >>> client.download_file("data/data.csv", "local_data.csv")
    """

    def __init__(
        self,
        bucket_name: str,
        region_name: Optional[str] = None,
        profile_name: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
    ):
        """
        Initialize S3 client with AWS credentials.

        Args:
            bucket_name: S3 bucket name to use
            region_name: AWS region name (default: from env or DEFAULT_REGION)
            profile_name: AWS profile name (default: from env or default)
            aws_access_key_id: AWS access key (optional, for direct credentials)
            aws_secret_access_key: AWS secret key (optional, for direct credentials)
            aws_session_token: AWS session token (optional, for temporary credentials)

        Raises:
            ClientError: If AWS credentials are invalid or bucket not accessible
            BotoCoreError: If there's an error initializing boto3 client
        """
        self.bucket_name = bucket_name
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
            f"Initializing S3Client for bucket: {bucket_name}, region: {self.region_name}, "
            f"auth: {self.profile_name or 'IRSA' if use_irsa else 'default-chain'}"
        )

        try:
            # Consistent retries/timeouts via botocore Config.
            self._config = Config(
                retries={"max_attempts": 5, "mode": "standard"},
                connect_timeout=10,
                read_timeout=120,
                user_agent_extra="abcd-mlops-forms/1.0",
            )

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

            # Initialize S3 client
            self.s3_client = self.session.client("s3", config=self._config)
            logger.info("✓ S3 client initialized successfully")

            # Verify bucket access
            self._verify_bucket_access()

        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            error_message = e.response["Error"]["Message"]
            logger.error(f"AWS ClientError: {error_code} - {error_message}")

            if error_code == "ExpiredToken":
                logger.error("AWS credentials expired. Please run: make auth")
            elif error_code == "NoSuchBucket":
                logger.error(f"Bucket '{bucket_name}' does not exist")

            raise

        except BotoCoreError as e:
            logger.error(f"BotoCoreError: {str(e)}")
            raise

        except Exception as e:
            logger.error(f"Unexpected error initializing S3 client: {str(e)}")
            raise

    def _verify_bucket_access(self) -> None:
        """Verify access to the S3 bucket."""
        try:
            self.s3_client.head_bucket(Bucket=self.bucket_name)
            logger.info(f"✓ Verified access to bucket: {self.bucket_name}")
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            if error_code == "404":
                logger.warning(f"Bucket '{self.bucket_name}' not found")
            else:
                logger.warning(f"Could not verify bucket access: {e}")

    # Parse s3:// URIs to (bucket, key).
    @staticmethod
    def parse_s3_uri(s3_uri: str) -> Tuple[str, str]:
        if not s3_uri.startswith("s3://"):
            raise ValueError("S3 URI must start with s3://")
        bucket_and_key = s3_uri[5:]
        parts = bucket_and_key.split("/", 1)
        if len(parts) != 2 or not parts[0]:
            raise ValueError("Invalid S3 URI; expected s3://bucket/key")
        return parts[0], parts[1]

    # Build s3://bucket/key from components.
    @staticmethod
    def build_s3_uri(bucket: str, key: str) -> str:
        return f"s3://{bucket}/{key.lstrip('/')}"

    # Build conventional key prefix for a job.
    @staticmethod
    def build_job_prefix(
        customer_id: str, user_id: str, job_id: str, subpath: str = ""
    ) -> str:
        base = f"{customer_id}/{user_id}/{job_id}".rstrip("/")
        if subpath:
            return f"{base}/{subpath.lstrip('/')}"
        return base

    def upload_file(
        self, local_path: str, s3_key: str, metadata: Optional[Dict[str, str]] = None
    ) -> bool:
        """
        Upload a file to S3.

        Args:
            local_path: Local file path to upload
            s3_key: S3 object key (path in bucket)
            metadata: Optional metadata to attach to object

        Returns:
            True if upload successful, False otherwise

        Example:
            >>> client.upload_file("data.csv", "uploads/2024/data.csv")
        """
        try:
            # Enforce metadata and allow content-type/SSE-KMS through ExtraArgs.
            extra_args: Dict[str, Any] = {}
            if metadata:
                extra_args["Metadata"] = metadata

            self.s3_client.upload_file(
                Filename=local_path,
                Bucket=self.bucket_name,
                Key=s3_key,
                ExtraArgs=extra_args if extra_args else None,
            )

            logger.info(f"✓ Uploaded {local_path} to s3://{self.bucket_name}/{s3_key}")
            return True

        except ClientError as e:
            logger.error(f"Failed to upload {local_path}: {e}")
            return False

    # Upload raw bytes with content type and optional SSE-KMS.
    def upload_file_object(
        self,
        data: bytes,
        s3_key: str,
        content_type: str = "application/octet-stream",
        metadata: Optional[Dict[str, str]] = None,
        sse_kms_key_id: Optional[str] = None,
    ) -> bool:
        try:
            put_kwargs: Dict[str, Any] = {
                "Bucket": self.bucket_name,
                "Key": s3_key,
                "Body": data,
                "ContentType": content_type,
            }
            if metadata:
                put_kwargs["Metadata"] = metadata
            if sse_kms_key_id:
                put_kwargs["ServerSideEncryption"] = "aws:kms"
                put_kwargs["SSEKMSKeyId"] = sse_kms_key_id

            self.s3_client.put_object(**put_kwargs)
            logger.info(f"✓ Uploaded object to s3://{self.bucket_name}/{s3_key}")
            return True
        except ClientError as e:
            logger.error(f"Failed to upload object: {e}")
            return False

    def upload_file_content(
        self,
        content: str,
        s3_key: str,
        content_type: str = "text/plain",
        metadata: Optional[Dict[str, str]] = None,
    ) -> bool:
        """
        Upload string content directly to S3.

        Args:
            content: String content to upload
            s3_key: S3 object key
            content_type: MIME type (default: text/plain)
            metadata: Optional metadata

        Returns:
            True if successful, False otherwise

        Example:
            >>> client.upload_file_content('{"key": "value"}', "data.json", "application/json")
        """
        return self.upload_file_object(
            data=content.encode("utf-8"),
            s3_key=s3_key,
            content_type=content_type,
            metadata=metadata,
        )

    # Upload JSON document directly.
    def upload_json(
        self,
        obj: Any,
        s3_key: str,
        ensure_ascii: bool = False,
        indent: Optional[int] = None,
        sse_kms_key_id: Optional[str] = None,
    ) -> bool:
        try:
            data = json.dumps(obj, ensure_ascii=ensure_ascii, indent=indent).encode(
                "utf-8"
            )
            return self.upload_file_object(
                data=data,
                s3_key=s3_key,
                content_type="application/json",
                sse_kms_key_id=sse_kms_key_id,
            )
        except (TypeError, ValueError) as e:
            logger.error(f"JSON serialization failed for {s3_key}: {e}")
            return False

    def download_file(self, s3_key: str, local_path: str) -> bool:
        """
        Download a file from S3.

        Args:
            s3_key: S3 object key to download
            local_path: Local path to save file

        Returns:
            True if download successful, False otherwise

        Example:
            >>> client.download_file("uploads/data.csv", "data.csv")
        """
        try:
            # Create parent directory if it doesn't exist
            Path(local_path).parent.mkdir(parents=True, exist_ok=True)

            self.s3_client.download_file(
                Bucket=self.bucket_name, Key=s3_key, Filename=local_path
            )

            logger.info(
                f"✓ Downloaded s3://{self.bucket_name}/{s3_key} to {local_path}"
            )
            return True

        except ClientError as e:
            logger.error(f"Failed to download {s3_key}: {e}")
            return False

    # Download object bytes.
    def download_bytes(self, s3_key: str) -> Optional[bytes]:
        try:
            resp = self.s3_client.get_object(Bucket=self.bucket_name, Key=s3_key)
            return resp["Body"].read()
        except ClientError as e:
            logger.error(f"Failed to download bytes for {s3_key}: {e}")
            return None

    # Download JSON object.
    def get_json(self, s3_key: str) -> Optional[Any]:
        data = self.download_bytes(s3_key)
        if data is None:
            return None
        try:
            return json.loads(data.decode("utf-8"))
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from {s3_key}: {e}")
            return None

    def upload_directory(
        self, local_dir: str, s3_prefix: str = "", pattern: str = "*"
    ) -> List[str]:
        """
        Upload all files in a directory to S3.

        Args:
            local_dir: Local directory path
            s3_prefix: S3 prefix (folder) to upload to
            pattern: File pattern to match (default: all files)

        Returns:
            List of uploaded S3 keys

        Example:
            >>> client.upload_directory("output/", "results/2024-10/")
        """
        uploaded = []
        local_path = Path(local_dir)

        for file_path in local_path.rglob(pattern):
            if file_path.is_file():
                # Calculate relative path
                relative_path = file_path.relative_to(local_path)
                s3_key = f"{s3_prefix}{relative_path}".replace("\\", "/")

                if self.upload_file(str(file_path), s3_key):
                    uploaded.append(s3_key)

        logger.info(f"✓ Uploaded {len(uploaded)} files from {local_dir}")
        return uploaded

    def download_directory(self, s3_prefix: str, local_dir: str) -> List[str]:
        """
        Download all files with a given prefix from S3.

        Args:
            s3_prefix: S3 prefix (folder) to download from
            local_dir: Local directory to save files

        Returns:
            List of downloaded local file paths, or empty list on error

        Example:
            >>> client.download_directory("results/2024-10/", "output/")
        """
        try:
            downloaded = []

            paginator = self.s3_client.get_paginator("list_objects_v2")
            pages = paginator.paginate(Bucket=self.bucket_name, Prefix=s3_prefix)

            for page in pages:
                for obj in page.get("Contents", []):
                    s3_key = obj["Key"]

                    relative_path = s3_key[len(s3_prefix) :]
                    local_path = os.path.join(local_dir, relative_path)

                    if self.download_file(s3_key, local_path):
                        downloaded.append(local_path)

            logger.info(f"✓ Downloaded {len(downloaded)} files to {local_dir}")
            return downloaded

        except ClientError as e:
            logger.error(f"Failed to download directory {s3_prefix}: {e}")
            return []

    def list_objects(
        self, prefix: str = "", max_keys: int = 1000
    ) -> List[Dict[str, Any]]:
        """
        List objects in the bucket with optional prefix.

        Args:
            prefix: S3 prefix to filter objects
            max_keys: Maximum number of keys to return

        Returns:
            List of object metadata dictionaries

        Example:
            >>> objects = client.list_objects(prefix="data/")
        """
        try:
            response = self.s3_client.list_objects_v2(
                Bucket=self.bucket_name, Prefix=prefix, MaxKeys=max_keys
            )

            objects = response.get("Contents", [])
            logger.info(f"✓ Listed {len(objects)} objects with prefix '{prefix}'")

            return objects

        except ClientError as e:
            logger.error(f"Failed to list objects: {e}")
            return []

    # Iterate all objects under a prefix using a paginator.
    def iter_objects(self, prefix: str) -> Iterable[Dict[str, Any]]:
        paginator = self.s3_client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket_name, Prefix=prefix):
            for obj in page.get("Contents", []) or []:
                yield obj

    def delete_object(self, s3_key: str) -> bool:
        """
        Delete an object from S3.

        Args:
            s3_key: S3 object key to delete

        Returns:
            True if deletion successful, False otherwise
        """
        try:
            self.s3_client.delete_object(Bucket=self.bucket_name, Key=s3_key)

            logger.info(f"✓ Deleted s3://{self.bucket_name}/{s3_key}")
            return True

        except ClientError as e:
            logger.error(f"Failed to delete {s3_key}: {e}")
            return False

    def object_exists(self, s3_key: str) -> bool:
        """
        Check if an object exists in S3.

        Args:
            s3_key: S3 object key to check

        Returns:
            True if object exists, False otherwise
        """
        try:
            self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
            return True

        except ClientError as e:
            if e.response["Error"]["Code"] == "404":
                return False
            logger.error(f"Error checking if {s3_key} exists: {e}")
            return False

    def get_object_metadata(self, s3_key: str) -> Optional[Dict[str, Any]]:
        """
        Get metadata for an S3 object.

        Args:
            s3_key: S3 object key

        Returns:
            Object metadata dictionary or None if not found
        """
        try:
            response = self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)

            return {
                "size": response["ContentLength"],
                "last_modified": response["LastModified"],
                "etag": response["ETag"],
                "metadata": response.get("Metadata", {}),
            }

        except ClientError as e:
            logger.error(f"Failed to get metadata for {s3_key}: {e}")
            return None

    # Generate presigned PUT URL for uploads (with content-type).
    def generate_presigned_upload_url(
        self,
        key: str,
        content_type: str,
        expires_in_seconds: int = 900,
        sse_kms_key_id: Optional[str] = None,
    ) -> str:
        params: Dict[str, Any] = {
            "Bucket": self.bucket_name,
            "Key": key,
            "ContentType": content_type,
        }
        if sse_kms_key_id:
            params["ServerSideEncryption"] = "aws:kms"
            params["SSEKMSKeyId"] = sse_kms_key_id
        return self.s3_client.generate_presigned_url(
            "put_object",
            Params=params,
            ExpiresIn=expires_in_seconds,
        )

    # Generate presigned GET URL for downloads.
    def generate_presigned_download_url(
        self, key: str, expires_in_seconds: int = 900
    ) -> str:
        return self.s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket_name, "Key": key},
            ExpiresIn=expires_in_seconds,
        )

    def __repr__(self) -> str:
        """String representation of S3Client."""
        return (
            f"S3Client(bucket={self.bucket_name}, "
            f"region={self.region_name}, "
            f"profile={self.profile_name})"
        )


def get_s3_client(
    bucket_name: str,
    region_name: Optional[str] = None,
    profile_name: Optional[str] = None,
) -> S3Client:
    """
    Convenience function to get an S3Client instance.

    Args:
        bucket_name: S3 bucket name
        region_name: AWS region name
        profile_name: AWS profile name

    Returns:
        Initialized S3Client instance

    Example:
        >>> client = get_s3_client("my-data-bucket")
        >>> client.upload_file("data.csv", "uploads/data.csv")
    """
    return S3Client(
        bucket_name=bucket_name, region_name=region_name, profile_name=profile_name
    )


# Example usage and testing
if __name__ == "__main__":
    # Configure logging for standalone execution
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    print("=" * 80)
    print("AWS S3 Client Test")
    print("=" * 80)
    print()

    # Note: Replace with your actual bucket name
    BUCKET_NAME = "abcd-s-mlops-customer-onboarding"

    print("To test S3 client, update BUCKET_NAME in this file")
    print(f"Current bucket: {BUCKET_NAME}")
    print()
    print("Example usage:")
    print(f"  client = S3Client(bucket_name='{BUCKET_NAME}')")
    print("  client.upload_file('local.csv', 'data/remote.csv')")
    print("  client.download_file('data/remote.csv', 'local.csv')")
    print("  client.upload_directory('output/', 'results/2024-10/')")
    print()
