"""
AWS Bedrock client utilities for LangGraph agents.

This module provides a wrapper for AWS Bedrock services including:
- Bedrock client for model management
- Bedrock Runtime client for model invocation
- LangChain integration for agents
"""

import os
import json
import logging
from typing import Dict, Any, Optional, List
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from botocore.config import Config
from langchain_aws import ChatBedrock
from dotenv import load_dotenv

from .env_provider import (
    get_default_region,
    get_default_profile,
    get_form_generator_agent_model_id,
    get_form_generator_agent_bedrock_inference_profile_id,
    get_validation_agent_model_id,
    get_validation_agent_bedrock_inference_profile_id,
)


load_dotenv()

# Configure logging
logger = logging.getLogger(__name__)

# Default model configuration
DEFAULT_MODEL_ID = get_form_generator_agent_model_id()
DEFAULT_REGION = get_default_region()
DEFAULT_PROFILE = get_default_profile()


class BedrockClient:
    """
    Wrapper for AWS Bedrock operations.

    Provides access to:
    - Bedrock client for model management and information
    - Bedrock Runtime client for model invocations
    - LangChain ChatBedrock integration for agents

    Example:
        >>> client = BedrockClient(region_name="ap-southeast-2", profile_name="default")
        >>> llm = client.get_llm()
        >>> response = llm.invoke("What is the capital of France?")
        >>> print(response.content)
    """

    def __init__(
        self,
        region_name: Optional[str] = None,
        profile_name: Optional[str] = None,
        model_id: str = DEFAULT_MODEL_ID,
        inference_profile_id: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
    ):
        """
        Initialize Bedrock client with AWS credentials.

        Args:
            region_name: AWS region name (default: from env or us-east-1)
            profile_name: AWS profile name (default: from env or default)
            model_id: Model ID to use as fallback (default: DEFAULT_MODEL_ID)
            inference_profile_id: Inference Profile ARN (preferred over model_id if provided)
            aws_access_key_id: AWS access key (optional, for direct credentials)
            aws_secret_access_key: AWS secret key (optional, for direct credentials)
            aws_session_token: AWS session token (optional, for temporary credentials)

        Raises:
            ClientError: If AWS credentials are invalid or region not supported
            BotoCoreError: If there's an error initializing boto3 clients
        """
        # Set region from parameter, environment, or default
        self.region_name = region_name or os.getenv("AWS_REGION") or DEFAULT_REGION

        # Set profile from parameter or environment (only if explicitly set and not empty)
        profile_from_env = os.getenv("AWS_PROFILE")
        self.profile_name = profile_name or (
            profile_from_env if profile_from_env else None
        )

        # Set model IDs - inference profile takes precedence, model_id is fallback
        self.inference_profile_id = inference_profile_id
        self.default_model_id = model_id

        # Prefer inference profile; fallback to model_id (ensures always have a valid ID)
        self.effective_model_id = self.inference_profile_id or self.default_model_id

        logger.info(f"Effective model ID: {self.effective_model_id}")

        # Detect IRSA (IAM Roles for Service Accounts) in Kubernetes
        use_irsa = os.getenv("AWS_WEB_IDENTITY_TOKEN_FILE") and os.getenv(
            "AWS_ROLE_ARN"
        )

        logger.info(
            f"Initializing BedrockClient with region: {self.region_name}, "
            f"profile: {self.profile_name or 'IRSA' if use_irsa else 'default-chain'}"
        )

        try:
            # Configure boto3 with optimized settings for Bedrock
            boto_config = Config(
                max_pool_connections=25,  # Increase from default 10 to handle concurrent requests
                connect_timeout=10,  # Connection timeout in seconds
                read_timeout=1800,  # 30 minutes for very large inference operations (150k tokens)
                retries={
                    "max_attempts": 10,  # Increased from 3 to handle throttling during batch operations
                    "mode": "adaptive",  # Automatically handles throttling with exponential backoff
                },
            )
            logger.info(
                "✓ Boto config created with max_pool_connections=25, read_timeout=1800s (30min), max_retry_attempts=10"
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

            # Initialize Bedrock client (for model management)
            self.bedrock_client = self.session.client(
                service_name="bedrock", region_name=self.region_name, config=boto_config
            )
            logger.info("✓ Bedrock client initialized successfully")

            # Initialize Bedrock Runtime client (for model invocations)
            self.bedrock_runtime = self.session.client(
                service_name="bedrock-runtime",
                region_name=self.region_name,
                config=boto_config,
            )
            logger.info("✓ Bedrock Runtime client initialized successfully")

            # Verify connectivity
            self._verify_connection()

        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            error_message = e.response["Error"]["Message"]
            logger.error(f"AWS ClientError: {error_code} - {error_message}")

            if error_code == "ExpiredToken":
                logger.error("AWS credentials expired. Please run: make aws-login")
            elif error_code == "InvalidClientTokenId":
                logger.error(
                    "Invalid AWS credentials. Please check your configuration."
                )
            elif error_code == "AccessDenied":
                logger.error(
                    "Access denied. Please check your AWS permissions for Bedrock."
                )

            raise

        except BotoCoreError as e:
            logger.error(f"BotoCoreError: {str(e)}")
            raise

        except Exception as e:
            logger.error(f"Unexpected error initializing Bedrock client: {str(e)}")
            raise

    @classmethod
    def get_instance(
        cls,
        region_name: Optional[str] = None,
        profile_name: Optional[str] = None,
        model_id: Optional[str] = None,
        inference_profile_id: Optional[str] = None,
        **kwargs,
    ) -> "BedrockClient":
        """
        Get or create a cached BedrockClient keyed by (region, profile, model, inference_profile_id).

        This allows multiple clients to coexist for different configurations.
        """
        # Initialize cache on first use
        global _bedrock_clients_cache
        try:
            _bedrock_clients_cache
        except NameError:
            _bedrock_clients_cache = {}

        # Normalize key components
        key_region = region_name or DEFAULT_REGION
        key_profile = profile_name or DEFAULT_PROFILE
        key_model = model_id or DEFAULT_MODEL_ID
        key_inference_profile = inference_profile_id or ""
        cache_key = (key_region, key_profile, key_model, key_inference_profile)

        if cache_key not in _bedrock_clients_cache:
            logger.info(
                f"Creating BedrockClient instance for key "
                f"(region={key_region}, profile={key_profile}, model={key_model}, profileArn={bool(key_inference_profile)})"
            )
            _bedrock_clients_cache[cache_key] = cls(
                region_name=key_region,
                profile_name=key_profile,
                model_id=key_model,
                inference_profile_id=key_inference_profile or None,
                **kwargs,
            )
        else:
            logger.info(
                f"Reusing cached BedrockClient for key "
                f"(region={key_region}, profile={key_profile}, model={key_model}, profileArn={bool(key_inference_profile)})"
            )

        return _bedrock_clients_cache[cache_key]

    @classmethod
    def reset_instance(cls):
        """
        Reset all cached instances (mainly for testing).
        """
        global _bedrock_clients_cache
        try:
            size = len(_bedrock_clients_cache)
        except Exception:
            size = 0
        logger.info(f"Resetting BedrockClient cache (clearing {size} instance(s))")
        _bedrock_clients_cache = {}

    def _verify_connection(self) -> None:
        """
        Verify connection to Bedrock by listing foundation models.

        Raises:
            ClientError: If unable to connect to Bedrock
        """
        try:
            # Try to list models as a connectivity check
            response = self.bedrock_client.list_foundation_models(
                byProvider="anthropic"
            )
            model_count = len(response.get("modelSummaries", []))
            logger.info(
                f"✓ Connection verified. Found {model_count} Anthropic models available"
            )
        except ClientError as e:
            logger.warning(f"Could not verify Bedrock connection: {e}")
            # Don't raise - connection might still work for runtime operations

    def get_llm(
        self,
        model_id: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: int = 4096,
        top_p: float = 0.9,
        top_k: int = 250,
        streaming: bool = False,
        provider: Optional[str] = None,
        **kwargs,
    ) -> ChatBedrock:
        """
        Get LangChain ChatBedrock instance for use in agents.

        Args:
            model_id: Model ID to use (default: instance default)
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens to generate
            top_p: Nucleus sampling parameter
            top_k: Top-k sampling parameter
            streaming: Enable streaming responses
            provider: Model provider (e.g., 'anthropic', 'amazon', 'cohere').
                     If None, auto-detected from model_id or env vars.
            **kwargs: Additional parameters for ChatBedrock

        Returns:
            ChatBedrock instance configured with specified parameters

        Example:
            >>> llm = client.get_llm(temperature=0.5, max_tokens=2048)
            >>> response = llm.invoke("Explain machine learning")
        """
        preferred_model_id = model_id or self.effective_model_id
        logger.info(f"Creating ChatBedrock instance with model: {preferred_model_id}")

        # Prepare model kwargs
        model_kwargs = {
            "temperature": temperature,
            "max_tokens": max_tokens,
            # "top_p": top_p,
            "top_k": top_k,
            **kwargs,
        }

        # Determine provider and API type
        # Inference profiles require: provider=None and beta_use_converse_api=True
        # Direct model IDs require: provider specified (e.g., 'anthropic')
        is_inference_profile = preferred_model_id.startswith(
            ("au.", "us.", "eu.", "apac.", "global.")
        )

        # Determine provider:
        # 1. Use provided parameter if given
        # 2. For inference profiles: must be None (required by AWS)
        # 3. For direct models: auto-detect from model_id or use default
        if provider is not None:
            final_provider = provider
        elif is_inference_profile:
            final_provider = None  # Required for inference profiles
        else:
            # Auto-detect provider from model_id for direct models
            if "anthropic" in preferred_model_id:
                final_provider = "anthropic"
            elif "amazon" in preferred_model_id:
                final_provider = "amazon"
            elif "cohere" in preferred_model_id:
                final_provider = "cohere"
            elif "meta" in preferred_model_id:
                final_provider = "meta"
            else:
                # Fallback to anthropic (most common)
                final_provider = "anthropic"
                logger.warning(
                    f"Could not auto-detect provider for {preferred_model_id}, defaulting to 'anthropic'"
                )

        llm = ChatBedrock(
            model_id=preferred_model_id,
            client=self.bedrock_runtime,
            region_name=self.region_name,
            provider=final_provider,
            model_kwargs=model_kwargs,
            streaming=streaming,
            beta_use_converse_api=is_inference_profile,  # Only use for inference profiles
        )

        logger.info("✓ ChatBedrock instance created successfully")
        return llm

    def invoke_model(
        self,
        prompt: str,
        model_id: Optional[str] = None,
        max_tokens: int = 4096,
        temperature: float = 0.1,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Directly invoke Bedrock model using the Runtime client.

        This is a lower-level method that bypasses LangChain.
        Use get_llm() for LangChain integration instead.

        Args:
            prompt: Text prompt to send to the model
            model_id: Model ID to use (default: instance default)
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature
            **kwargs: Additional model-specific parameters

        Returns:
            Dictionary containing the model response

        Example:
            >>> response = client.invoke_model(
            ...     prompt="What is 2+2?",
            ...     max_tokens=100
            ... )
            >>> print(response['content'])
        """
        import time

        preferred_model_id = model_id or self.effective_model_id

        # Log detailed request info
        prompt_size = len(prompt)
        estimated_input_tokens = prompt_size // 4
        logger.info(f"🚀 Invoking model: {preferred_model_id}")
        logger.info(
            f"📊 Prompt size: {prompt_size:,} chars (~{estimated_input_tokens:,} tokens)"
        )
        logger.info(f"🎯 Max tokens to generate: {max_tokens:,}")
        logger.info(f"🌡️  Temperature: {temperature}")
        logger.info(
            f"⏱️  Estimated time: {max_tokens // 50}-{max_tokens // 20} seconds (based on token generation speed)"
        )

        # Prepare request body (Anthropic Claude format)
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }

        # Add any additional kwargs
        body.update(kwargs)

        try:
            start_time = time.time()
            logger.info(
                "⏳ Sending request to Bedrock... (this may take several minutes)"
            )

            # Invoke model
            response = self.bedrock_runtime.invoke_model(
                modelId=preferred_model_id,
                body=json.dumps(body),
            )

            # Parse response
            response_body = json.loads(response["body"].read())

            elapsed_time = time.time() - start_time

            # Get token usage
            usage = response_body.get("usage", {})
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)

            logger.info("✅ Model invoked successfully")
            logger.info(
                f"⏱️  Total time: {elapsed_time:.2f} seconds ({elapsed_time/60:.2f} minutes)"
            )
            logger.info(
                f"📊 Token usage: Input={input_tokens:,}, Output={output_tokens:,}, Total={input_tokens+output_tokens:,}"
            )
            logger.info(
                f"🚀 Generation speed: ~{output_tokens/elapsed_time:.1f} tokens/second"
            )
            logger.debug(f"Response: {response_body}")

            return {
                "content": response_body.get("content", [{}])[0].get("text", ""),
                "stop_reason": response_body.get("stop_reason"),
                "usage": usage,
                "raw_response": response_body,
            }

        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            error_message = e.response["Error"]["Message"]
            logger.error(f"❌ Error invoking model: {error_code} - {error_message}")
            raise

    def list_foundation_models(
        self, by_provider: Optional[str] = None, by_inference_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        List available foundation models in Bedrock.

        Args:
            by_provider: Filter by provider (e.g., 'anthropic', 'amazon', 'cohere')
            by_inference_type: Filter by inference type (e.g., 'ON_DEMAND', 'PROVISIONED')

        Returns:
            List of model summaries with metadata

        Example:
            >>> models = client.list_foundation_models(by_provider='anthropic')
            >>> for model in models:
            ...     print(f"{model['modelName']}: {model['modelId']}")
        """
        logger.info("Listing foundation models")

        params = {}
        if by_provider:
            params["byProvider"] = by_provider
        if by_inference_type:
            params["byInferenceType"] = by_inference_type

        try:
            response = self.bedrock_client.list_foundation_models(**params)
            models = response.get("modelSummaries", [])

            logger.info(f"✓ Found {len(models)} models")
            return models

        except ClientError as e:
            logger.error(f"Error listing models: {e}")
            raise

    def get_model_info(self, model_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Get detailed information about a specific model.

        Args:
            model_id: Model ID to query (default: instance default)

        Returns:
            Dictionary containing model metadata

        Example:
            >>> info = client.get_model_info()
            >>> print(f"Model: {info['modelName']}")
            >>> print(f"Input modalities: {info['inputModalities']}")
        """
        model_id = model_id or self.default_model_id

        logger.info(f"Getting model info for: {model_id}")

        try:
            response = self.bedrock_client.get_foundation_model(
                modelIdentifier=model_id
            )

            model_details = response.get("modelDetails", {})
            logger.info(
                f"✓ Retrieved info for {model_details.get('modelName', model_id)}"
            )

            return model_details

        except ClientError as e:
            logger.error(f"Error getting model info: {e}")
            raise

    def test_connection(self) -> bool:
        """
        Test connection to Bedrock and perform a simple model invocation.

        Returns:
            True if connection and invocation succeed, False otherwise

        Example:
            >>> if client.test_connection():
            ...     print("Bedrock is ready!")
        """
        logger.info("Testing Bedrock connection...")

        try:
            # Test 1: List models
            models = self.list_foundation_models(by_provider="anthropic")
            logger.info(f"✓ Test 1 passed: Listed {len(models)} models")

            # Test 2: Simple invocation
            response = self.invoke_model(
                prompt="Say 'hello' in one word.", max_tokens=10
            )
            logger.info(f"✓ Test 2 passed: Got response: {response['content'][:50]}")

            logger.info("✓ All connection tests passed!")
            return True

        except Exception as e:
            logger.error(f"✗ Connection test failed: {e}")
            return False

    def __repr__(self) -> str:
        """String representation of BedrockClient."""
        return (
            f"BedrockClient(region={self.region_name}, "
            f"profile={self.profile_name}, "
            f"default_model_id={self.default_model_id}, "
            f"inference_profile_id={self.inference_profile_id}, "
            f"effective_model_id={self.effective_model_id}, "
        )


def get_validation_agent_bedrock_client(state):
    """Get singleton BedrockClient instance for validation agent.

    Respects environment variables:
    - VALIDATION_AGENT_BEDROCK_MODEL_ID (fallback if no inference profile)
    - VALIDATION_AGENT_BEDROCK_INFERENCE_PROFILE_ID (preferred, for Haiku 4.5)
    """
    # Get config from state (if provided)
    bedrock_config = state.get("bedrock_client")

    if bedrock_config and isinstance(bedrock_config, dict):
        # Use provided config
        return BedrockClient.get_instance(
            region_name=bedrock_config.get("region_name", get_default_region()),
            profile_name=bedrock_config.get("profile_name", get_default_profile()),
            model_id=bedrock_config.get("model_id", get_validation_agent_model_id()),
            inference_profile_id=bedrock_config.get(
                "inference_profile_id",
                get_validation_agent_bedrock_inference_profile_id(),
            ),
        )
    else:
        # Use defaults from environment variables
        # Prefer inference profile (for Haiku 4.5), fallback to model_id if not set
        inference_profile = get_validation_agent_bedrock_inference_profile_id()
        return BedrockClient.get_instance(
            region_name=get_default_region(),
            profile_name=get_default_profile(),
            model_id=get_validation_agent_model_id() if not inference_profile else None,
            inference_profile_id=inference_profile,
        )


def get_form_generator_agent_bedrock_client(state):
    """Get singleton BedrockClient instance for form generator agent.

    Respects environment variables:
    - FORM_GENERATOR_AGENT_BEDROCK_MODEL_ID (primary, for Sonnet 3.5)
    - FORM_GENERATOR_AGENT_BEDROCK_INFERENCE_PROFILE_ID (fallback only if no inference profile)
    """
    # Get config from state (if provided)
    bedrock_config = state.get("bedrock_client")

    if bedrock_config and isinstance(bedrock_config, dict):
        # Use provided config
        return BedrockClient.get_instance(
            region_name=bedrock_config.get("region_name", get_default_region()),
            profile_name=bedrock_config.get("profile_name", get_default_profile()),
            model_id=bedrock_config.get("model_id"),
            # Optional, only if inference_profile_id not provided
            inference_profile_id=bedrock_config.get(
                "inference_profile_id",
                get_form_generator_agent_bedrock_inference_profile_id(),
            ),
        )
    else:
        # Use defaults from environment variables
        # Prefer inference profile (for Sonnet 4.5), fallback to model_id if not set
        inference_profile = get_form_generator_agent_bedrock_inference_profile_id()
        return BedrockClient.get_instance(
            region_name=get_default_region(),
            profile_name=get_default_profile(),
            model_id=(
                get_form_generator_agent_model_id() if not inference_profile else None
            ),
            inference_profile_id=inference_profile,
        )


# Example usage and testing
if __name__ == "__main__":
    # Configure logging for standalone execution
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    print("=" * 80)
    print("AWS Bedrock Client Test")
    print("=" * 80)
    print()

    try:
        # Initialize client
        print("1. Initializing Bedrock client...")

        client = BedrockClient.get_instance(
            region_name=DEFAULT_REGION,
            profile_name=DEFAULT_PROFILE,
            model_id=get_form_generator_agent_model_id(),
            # inference_profile_id=get_mapping_agent_bedrock_inference_profile_id(),
        )

        print(f"   {client}")
        print()

        # List models
        print("2. Listing available models...")
        models = client.list_foundation_models(by_provider="anthropic")
        print(f"   Found {len(models)} Anthropic models:")
        for model in models[:3]:  # Show first 3
            print(f"   - {model['modelName']}: {model['modelId']}")
        print()

        # Get model info
        print("3. Getting default model info...")
        info = client.get_model_info()
        print(f"   Model Name: {info.get('modelName')}")
        print(f"   Model ID: {info.get('modelId')}")
        print(f"   Input Modalities: {info.get('inputModalities')}")
        print(f"   Output Modalities: {info.get('outputModalities')}")
        print()

        # Test invocation
        print("4. Testing model invocation...")
        response = client.invoke_model(
            prompt="What is the capital of France? Answer in one word.", max_tokens=50
        )
        print(f"   Response: {response['content']}")
        print(f"   Tokens used: {response['usage']}")
        print()

        # Test LangChain integration
        print("5. Testing LangChain ChatBedrock integration...")
        llm = client.get_llm(temperature=0.1, max_tokens=100)
        response = llm.invoke("Say 'Hello from Bedrock!' and nothing else.")
        print(f"   Response: {response.content}")
        print()

        # Run connection test
        print("6. Running comprehensive connection test...")
        if client.test_connection():
            print("   ✓ All tests passed!")
        else:
            print("   ✗ Some tests failed")

        print()
        print("=" * 80)
        print("✓ Bedrock client test completed successfully!")
        print("=" * 80)

    except Exception as e:
        print()
        print("=" * 80)
        print(f"✗ Error: {e}")
        print("=" * 80)
        print()
        print("Troubleshooting:")
        print("1. Ensure you're logged in: make aws-login")
        print("2. Verify your profile: make show-config")
        print("3. Check Bedrock access in your AWS account")
        print("4. Verify region supports Bedrock")
