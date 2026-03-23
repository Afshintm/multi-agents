"""Form generator agent graph using LangGraph."""

import sys
import os
from pathlib import Path
from typing import Optional, Dict, Any

# Set working directory to project root and add to sys.path
project_root = Path(__file__).parent.parent.parent
os.chdir(str(project_root))
sys.path.append(str(project_root))

from langgraph.graph import StateGraph, END  # noqa: E402
from agents.form_generator.state import (
    FormGeneratorState,
    create_initial_state,
)
from agents.form_generator.nodes.initializer import initialize
from agents.form_generator.nodes.input_normalizer import normalize_input
from agents.form_generator.nodes.convert_input import convert_input
from agents.form_generator.nodes.image_extractor import extract_images
from agents.form_generator.nodes.input_textracter import textract_input
from agents.form_generator.nodes.prompt_builder import build_prompt
from agents.form_generator.nodes.output_generator import generate_output
from agents.form_generator.nodes.output_validator import validate_output
from agents.form_generator.nodes.output_saver import save_output


def should_convert_to_pdf(state: FormGeneratorState) -> bool:
    return state.docx_conversion_required


def create_form_generator_graph():

    graph = StateGraph(FormGeneratorState)

    graph.add_node("initialize", initialize)
    graph.add_node("normalize_input", normalize_input)
    graph.add_node("convert_input", convert_input)
    graph.add_node("extract_images", extract_images)
    graph.add_node("textract_input", textract_input)
    graph.add_node("build_prompt", build_prompt)
    graph.add_node(
        "generate_output", generate_output
    )  # this node will call the bedrock client to generate the output
    graph.add_node("validate_output", validate_output)
    graph.add_node("save_output", save_output)

    graph.set_entry_point("initialize")
    # graph.add_edge("initialize", END)
    graph.add_edge("initialize", "normalize_input")
    # Conditional edges based on the docx_conversion_required
    # graph.add_conditional_edges(
    # "normalize_input",
    # should_convert_to_pdf,  # Use the conditional function
    # {
    #     True: "convert_input",  # If pdf conversion is required, proceed to convert_input
    #     False: "textract_input"  # If pdf conversion is not required, proceed to textract_input
    # }
    # )
    graph.add_edge("normalize_input", "convert_input")
    graph.add_edge("convert_input", "textract_input")
    graph.add_edge("textract_input", "extract_images")
    graph.add_edge("extract_images", "build_prompt")
    graph.add_edge("build_prompt", "generate_output")
    graph.add_edge("generate_output", "validate_output")
    graph.add_edge("validate_output", "save_output")
    graph.add_edge("save_output", END)
    return graph.compile(name="form_generator_agent")


# Compile the graph at module level for LangGraph compatibility
graph = create_form_generator_graph()


def run_form_generator_agent(
    customer_id: str,
    user_id: str,
    job_id: str,
    original_form_s3_uri: str,
    s3_bucket: str,
    s3_key: str,
    original_file_name: str,
    parent_job_id: Optional[str] = None,
    last_generated_json_s3_uri: Optional[str] = None,
    textract_json_s3_uri: Optional[str] = None,
    images_folder_s3_uri: Optional[str] = None,
    user_prompt: Optional[str] = None,
    textract_raw: Optional[Dict[str, Any]] = None,
    textract_normalized: Optional[Dict[str, Any]] = None,
    built_prompt: Optional[str] = None,
    validation_errors: Optional[str] = None,
):

    state = create_initial_state(
        customer_id=customer_id,
        user_id=user_id,
        job_id=job_id,
        original_form_s3_uri=original_form_s3_uri,
        s3_bucket=s3_bucket,
        s3_key=s3_key,
        original_file_name=original_file_name,
        parent_job_id=parent_job_id,
        last_generated_json_s3_uri=last_generated_json_s3_uri,
        textract_json_s3_uri=textract_json_s3_uri,
        images_folder_s3_uri=images_folder_s3_uri,
        user_prompt=user_prompt,
        textract_raw=textract_raw,
        textract_normalized=textract_normalized,
        built_prompt=built_prompt,
        validation_errors=validation_errors,
    )
    # Keep the state strongly-typed end-to-end
    final_state = graph.invoke(state)
    return final_state


# Export public API
__all__ = [
    "graph",
    "run_form_generator_agent",
    "create_form_generator_graph",
]
