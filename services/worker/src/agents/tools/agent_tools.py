import json
import os
import sys
from pathlib import Path
import pandas as pd
from typing import Any, Dict

from agents.form_generator.state import FormGeneratorState

# Add project root to Python path for imports
project_root = Path(__file__).parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


def dump_form_generator_state(
    form_generator_state: FormGeneratorState, file_name: str | None = None
) -> None:
    """
    Dump the form generator state to a JSON file.
    """
    if file_name is None:
        file_name = "form_generator_state_dump.json"
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    file_path = os.path.join(logs_dir, f"dump_{file_name}")

    # Support both Pydantic model and plain dict
    if hasattr(form_generator_state, "model_dump"):  # Pydantic v2
        payload: Dict[str, Any] = form_generator_state.model_dump()
    elif hasattr(form_generator_state, "dict"):  # Pydantic v1
        payload = form_generator_state.dict()
    elif isinstance(form_generator_state, dict):
        payload = form_generator_state  # already a dict
    else:
        raise TypeError(
            "form_generator_state must be a Pydantic model or dict, "
            f"got {type(form_generator_state)!r}"
        )

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def dump_dataframe(dataframe: pd.DataFrame, file_name: str | None = None) -> None:
    """
    Dump the dataframe to a CSV file.
    """
    if file_name is None:
        file_name = "dataframe_dump.csv"
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    file_path = os.path.join(logs_dir, f"dump_{file_name}")
    dataframe.to_csv(file_path, index=False)


def dump_form_generator_state_csv(
    form_generator_state: FormGeneratorState, file_name: str | None = None
) -> None:
    """
    Dump the form generator state to a single-row CSV file.
    - Nested dicts/lists are JSON-stringified for readability.
    """
    if file_name is None:
        file_name = "form_generator_state_dump.csv"
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    file_path = os.path.join(logs_dir, f"dump_{file_name}")

    # Support both Pydantic model and plain dict
    if hasattr(form_generator_state, "model_dump"):  # Pydantic v2
        data: Dict[str, Any] = form_generator_state.model_dump()
    elif hasattr(form_generator_state, "dict"):  # Pydantic v1
        data = form_generator_state.dict()
    elif isinstance(form_generator_state, dict):
        data = form_generator_state
    else:
        raise TypeError(
            "form_generator_state must be a Pydantic model or dict, "
            f"got {type(form_generator_state)!r}"
        )

    def normalize_value(value):
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return value

    row = {key: normalize_value(value) for key, value in data.items()}
    df = pd.DataFrame([row])
    df.to_csv(file_path, index=False)


def write_json_to_file(jsonObject: dict, file_path: str | None = None) -> None:
    """
    Write a JSON object to a file.
    """
    if file_path is None:
        file_path = "json_object_dump.json"
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    file_path = os.path.join(logs_dir, f"dump_{file_path}")
    with open(file_path, "w") as file:
        json.dump(jsonObject, file, ensure_ascii=False, indent=4)
