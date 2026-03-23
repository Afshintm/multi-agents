from dotenv import load_dotenv
import os

load_dotenv()  # Load environment variables from .env file

# Default model IDs for local development (fallback only if no inference profile)
FORM_GENERATOR_AGENT_DEFAULT_MODEL_ID = (
    "anthropic.claude-3-5-sonnet-20241022-v2:0"  # Sonnet 3.5
)
FORM_GENERATOR_AGENT_DEFAULT_BEDROCK_INFERENCE_PROFILE_ID = (
    "au.anthropic.claude-sonnet-4-5-20250929-v1:0"  # Sonnet 4.5
)
DEFAULT_REGION = "ap-southeast-2"  # Sydney region
DEFAULT_PROFILE = "default"

# Model providers (for LangChain ChatBedrock)
# Set to None for inference profiles, or specific provider for direct model IDs
DEFAULT_FORM_GENERATOR_PROVIDER = "anthropic"  # anthropic, amazon, cohere, etc.


VALIDATION_AGENT_DEFAULT_MODEL_ID = (
    "anthropic.claude-haiku-4-5-20251001-v1:0"  # Haiku 4.5
)
VALIDATION_AGENT_DEFAULT_BEDROCK_INFERENCE_PROFILE_ID = (
    "au.anthropic.claude-haiku-4-5-20251001-v1:0"  # Haiku 4.5
)


def get_form_generator_agent_model_id() -> str:
    """Get the form generator agent model ID."""
    return os.getenv(
        "FORM_GENERATOR_AGENT_BEDROCK_MODEL_ID", FORM_GENERATOR_AGENT_DEFAULT_MODEL_ID
    )


def get_default_region() -> str:
    """Get the default region."""
    return os.getenv("AWS_REGION", DEFAULT_REGION)


def get_default_profile() -> str:
    """Get the default profile."""
    return os.getenv("AWS_PROFILE", DEFAULT_PROFILE)


def get_form_generator_agent_bedrock_inference_profile_id() -> str:
    """Get the form generator agent bedrock inference profile ID."""
    return os.getenv(
        "FORM_GENERATOR_AGENT_BEDROCK_INFERENCE_PROFILE_ID",
        FORM_GENERATOR_AGENT_DEFAULT_BEDROCK_INFERENCE_PROFILE_ID,
    )


def get_validation_agent_model_id() -> str:
    """Get the validation agent model ID."""
    return os.getenv(
        "VALIDATION_AGENT_BEDROCK_MODEL_ID", VALIDATION_AGENT_DEFAULT_MODEL_ID
    )


def get_validation_agent_bedrock_inference_profile_id() -> str:
    """Get the validation agent bedrock inference profile ID."""
    return os.getenv(
        "VALIDATION_AGENT_BEDROCK_INFERENCE_PROFILE_ID",
        VALIDATION_AGENT_DEFAULT_BEDROCK_INFERENCE_PROFILE_ID,
    )


def get_form_generator_agent_provider() -> str:
    """Get the form generator agent model provider (e.g., 'anthropic', 'amazon', 'cohere')."""
    return os.getenv("FORM_GENERATOR_AGENT_PROVIDER", DEFAULT_FORM_GENERATOR_PROVIDER)


if __name__ == "__main__":
    print(f"Form Generator Model ID: {get_form_generator_agent_model_id()}")
    print(
        f"Form Generator Inference Profile: {get_form_generator_agent_bedrock_inference_profile_id()}"
    )
    print(f"Form Generator Provider: {get_form_generator_agent_provider()}")
    print(f"Validation Agent Model ID: {get_validation_agent_model_id()}")
    print(
        f"Validation Agent Inference Profile: {get_validation_agent_bedrock_inference_profile_id()}"
    )
    print(f"Region: {get_default_region()}")
    print(f"Profile: {get_default_profile()}")
