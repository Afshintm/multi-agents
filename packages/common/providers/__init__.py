"""
Providers package for external service integrations.

This package contains clients and utilities for integrating with external services
such as AWS Bedrock, S3, and other cloud services.
"""

from .bedrock import (
    BedrockClient,
    DEFAULT_MODEL_ID,
    get_form_generator_agent_bedrock_client,
)
from .s3 import S3Client, get_s3_client
from .textract import TextractClient, get_textract_client
from .dynamoDb import DynamoDBClient, get_dynamodb_client
from .sqs import SQSClient, get_sqs_client
from .env_provider import (
    get_default_region,
    get_default_profile,
    get_form_generator_agent_model_id,
    get_form_generator_agent_provider,
    get_form_generator_agent_bedrock_inference_profile_id,
)

__all__ = [
    "BedrockClient",
    "DEFAULT_MODEL_ID",
    "S3Client",
    "get_s3_client",
    "get_default_region",
    "get_default_profile",
    "get_form_generator_agent_model_id",
    "get_form_generator_agent_bedrock_inference_profile_id",
    "get_form_generator_agent_provider",
    "TextractClient",
    "get_textract_client",
    "DynamoDBClient",
    "get_dynamodb_client",
    "SQSClient",
    "get_sqs_client",
]
