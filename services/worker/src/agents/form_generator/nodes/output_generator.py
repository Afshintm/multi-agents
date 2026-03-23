from agents.form_generator.state import FormGeneratorState
from common.providers import get_form_generator_agent_bedrock_client
from common.providers import get_form_generator_agent_bedrock_inference_profile_id
from common.providers import get_default_profile
from common.providers import get_default_region
from common.tools import write_string_to_file


def generate_output(state: FormGeneratorState) -> FormGeneratorState:
    if state.validation_errors or not state.built_prompt:
        return state
    prompt = state.built_prompt

    # Log prompt size for debugging
    prompt_size = len(prompt)
    estimated_tokens = prompt_size // 4  # Rough estimate
    print(f"\n{'='*60}")
    print(f"📊 PROMPT SIZE: {prompt_size:,} characters (~{estimated_tokens:,} tokens)")
    print(f"{'='*60}\n")

    # Write prompt to file
    write_string_to_file(prompt, "prompt.txt")
    print("Prompt logged to logs/prompt.txt")

    bedrock_client = get_form_generator_agent_bedrock_client(
        {
            "inference_profile_id": get_form_generator_agent_bedrock_inference_profile_id(),
            "profile_name": get_default_profile(),
            "region_name": get_default_region(),
        }
    )

    print("🤖 Invoking Bedrock model (this may take several minutes)...")
    response = bedrock_client.invoke_model(
        prompt=prompt, max_tokens=estimated_tokens * 3
    )

    llm_response = response["content"].replace("```json", "").replace("```", "")
    state.llm_response = llm_response

    return state
