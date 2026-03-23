from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class FormGeneratorState(BaseModel):
    customer_id: str
    user_id: str
    job_id: str
    original_form_s3_uri: str
    s3_bucket: str
    s3_key: str
    original_file_name: str
    parent_job_id: Optional[str] = None
    last_generated_json_s3_uri: Optional[str] = None
    textract_json_s3_uri: Optional[str] = None
    images_folder_s3_uri: Optional[str] = None
    user_prompt: Optional[str] = None
    docx_conversion_required: Optional[bool] = False
    textract_raw: Optional[Dict[str, Any]] = None
    textract_normalized: Optional[Dict[str, Any]] = None
    built_prompt: Optional[str] = None
    llm_response: Optional[str] = None
    validation_errors: Optional[str] = None
    messages: List[str] = Field(default_factory=list)

    # Image extraction fields
    extracted_images: Optional[List[Dict[str, Any]]] = (
        None  # List of image metadata with S3 URLs
    )
    images_metadata_s3_key: Optional[str] = None  # S3 key for images metadata JSON


def create_initial_state(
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
    docx_conversion_required: Optional[bool] = False,
    textract_raw: Optional[Dict[str, Any]] = None,
    textract_normalized: Optional[Dict[str, Any]] = None,
    built_prompt: Optional[str] = None,
    validation_errors: Optional[str] = None,
    messages: Optional[List[str]] = None,
) -> FormGeneratorState:
    return FormGeneratorState(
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
        docx_conversion_required=docx_conversion_required,
        textract_raw=textract_raw,
        textract_normalized=textract_normalized,
        built_prompt=built_prompt,
        validation_errors=validation_errors,
        messages=messages or [],
    )
