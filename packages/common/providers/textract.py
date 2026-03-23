import os
import logging
from typing import Optional
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from botocore.config import Config
import time
from .env_provider import get_default_region, get_default_profile


# Configure logging
logger = logging.getLogger(__name__)

# Default configuration
DEFAULT_REGION = get_default_region()
DEFAULT_PROFILE = get_default_profile()
DEFAULT_BUCKET_NAME = "mlops-customers-forms-tests"


class TextractClient:
    def __init__(
        self,
        region_name: Optional[str] = DEFAULT_REGION,
        profile_name: Optional[str] = DEFAULT_PROFILE,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
        bucket_name: str = DEFAULT_BUCKET_NAME,
    ):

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
            f"Initializing TextractClient for region: {self.region_name}, "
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

            boto_config = Config(
                connect_timeout=10,
                read_timeout=300,
                retries={"max_attempts": 3, "mode": "adaptive"},
            )
            self.textract_client = self.session.client("textract", config=boto_config)
            logger.info(
                "✓ Textract_client initialized successfully (read_timeout=300s)"
            )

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

        except Exception as e:
            logger.error(f"Unexpected error initializing Textract client: {str(e)}")
            raise

    def start_textract_pdf(self, bucket: str, key: str) -> str:
        resp = self.textract_client.start_document_analysis(
            DocumentLocation={"S3Object": {"Bucket": bucket, "Name": key}},
            FeatureTypes=["FORMS", "TABLES"],
        )
        return resp["JobId"]

    def poll_textract(
        self, job_id: str, sleep_s: int = 2, max_wait_s: int = 180
    ) -> list[dict]:
        start = time.time()
        pages = []
        next_token = None

        while True:
            if time.time() - start > max_wait_s:
                raise TimeoutError("Textract job timed out waiting for completion.")

            kwargs = {"JobId": job_id}
            if next_token:
                kwargs["NextToken"] = next_token

            resp = self.textract_client.get_document_analysis(**kwargs)
            status = resp["JobStatus"]

            if status in ("IN_PROGRESS",):
                time.sleep(sleep_s)
                continue
            if status in ("FAILED", "PARTIAL_SUCCESS"):
                raise RuntimeError(
                    f"Textract job ended with status={status}: {resp.get('StatusMessage')}"
                )

            pages.append(resp)
            next_token = resp.get("NextToken")
            if not next_token:
                break

        return pages

    def normalize_textract(self, paginated_responses: list[dict]) -> dict:
        """
        Produces a compact intermediate JSON:
        - pages -> lines/words with geometry
        - key_values (FORMS) and tables (TABLES) can be derived from relationships
        (kept simple here; you can expand)
        """
        blocks = []
        for r in paginated_responses:
            blocks.extend(r.get("Blocks", []))

        # Minimal: capture text lines + words + selection elements
        pages = {}
        for b in blocks:
            page_no = b.get("Page", 1)
            pages.setdefault(page_no, {"lines": [], "words": [], "selections": []})

            if b["BlockType"] == "LINE":
                pages[page_no]["lines"].append(
                    {
                        "text": b.get("Text", ""),
                        "confidence": b.get("Confidence"),
                        "bbox": b.get("Geometry", {}).get("BoundingBox"),
                    }
                )
            elif b["BlockType"] == "WORD":
                pages[page_no]["words"].append(
                    {
                        "text": b.get("Text", ""),
                        "confidence": b.get("Confidence"),
                        "bbox": b.get("Geometry", {}).get("BoundingBox"),
                    }
                )
            elif b["BlockType"] == "SELECTION_ELEMENT":
                pages[page_no]["selections"].append(
                    {
                        "status": b.get("SelectionStatus"),  # SELECTED / NOT_SELECTED
                        "confidence": b.get("Confidence"),
                        "bbox": b.get("Geometry", {}).get("BoundingBox"),
                    }
                )

        return {
            "textract_version": "document_analysis",
            "page_count": len(pages),
            "pages": [{"page": p, **pages[p]} for p in sorted(pages.keys())],
            "raw_block_count": len(blocks),
        }

    def extract_pdf_to_schema(self, bucket: str, key: str) -> dict:
        job_id = self.start_textract_pdf(bucket, key)
        responses = self.poll_textract(job_id)
        normalized = self.normalize_textract(responses)
        return normalized

    def analyze_image_to_schema(self, bucket: str, key: str) -> dict:
        """
        Analyze a single image (png/jpg/jpeg) synchronously using AnalyzeDocument.
        """
        resp = self.textract_client.analyze_document(
            Document={"S3Object": {"Bucket": bucket, "Name": key}},
            FeatureTypes=["FORMS", "TABLES"],
        )
        normalized = self.normalize_textract([resp])
        return normalized


def get_textract_client(
    bucket_name: str = DEFAULT_BUCKET_NAME,
    region_name: str = DEFAULT_REGION,
    profile_name: str = DEFAULT_PROFILE,
):
    return TextractClient(
        region_name=region_name, bucket_name=bucket_name, profile_name=profile_name
    )
