import json
import os
import sys
from pathlib import Path
import pandas as pd
from typing import Any, Dict
from datetime import datetime


# Add project root to Python path for imports
project_root = Path(__file__).parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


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


def dump_json_to_file(jsonObject: dict, file_path: str | None = None) -> None:
    """
    Write a JSON object to a file.
    """
    if file_path is None:
        file_path = "json_object_dump.json"
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = os.path.join(
        logs_dir, f"dump_{file_path.rstrip('.json')}_{timestamp}.json"
    )
    with open(file_path, "w") as file:
        json.dump(jsonObject, file, ensure_ascii=False, indent=4)


def read_json_schema_file(file_path: str) -> Dict[str, Any]:
    """
    Read a JSON schema file from disk and return the contents as a json object.
    """
    with open(file_path, "r") as file:
        return json.load(file)


def read_json_examples_files(file_paths: list[str]) -> list[Dict[str, Any]]:
    """
    Read multiple JSON example files and return the contents as a list of json objects.
    """
    contents: list[Dict[str, Any]] = []
    for fp in file_paths:
        with open(fp, "r") as f:
            contents.append(json.load(f))
    return contents


def write_string_to_file(input_string: str, file_path: str):
    """
    Write a string to a file.
    """
    if file_path is None:
        file_path = "string_dump.txt"
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = os.path.join(
        logs_dir, f"dump_{file_path.rstrip('.txt')}_{timestamp}.txt"
    )
    with open(file_path, "w") as file:
        file.write(input_string)
