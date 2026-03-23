import os
from pathlib import Path
import sys
from datetime import datetime
import time

sys.path.append(str(Path(__file__).parent / "packages"))
sys.path.append(str(Path(__file__).parent / "services/worker/src"))

from agents.form_generator.graph import run_form_generator_agent
from agents.tools.agent_tools import dump_form_generator_state

# Clear Bedrock client cache to pick up code changes
from common.providers.bedrock import BedrockClient
BedrockClient.reset_instance()

File_Name = "Employee Change Form.png"
# File_Name = "Site_Induction.pdf"
# File_Name = "Corporate_Apparel_Order_Form_Current.docx"
#File_Name = "abcd Version - CorporateApparelOrderForm.pdf"
# Test bucket/object you can access
local_download_file_path = os.path.join(os.path.dirname(__file__), "downloaded", File_Name)
BUCKET_NAME = "abcd-d-mlops-customer-forms"
CustomerId = "Customer1"
UserId = "user1"
JobId = "job2"
OriginalFormS3Key = f"{CustomerId}/{UserId}/{JobId}/original/{File_Name}"
OriginalFormS3Uri = f"s3://{BUCKET_NAME}/{OriginalFormS3Key}"

def run_pipeline(original_form_s3_uri: str):
    
    start_time = time.time()
    final_state = run_form_generator_agent(
        customer_id=CustomerId,
        user_id=UserId,
        job_id=JobId,
        parent_job_id=None,
        original_form_s3_uri=original_form_s3_uri,
        s3_bucket=BUCKET_NAME,
        s3_key=OriginalFormS3Key,
        original_file_name=File_Name,
        last_generated_json_s3_uri=None,
        textract_json_s3_uri=None,
        images_folder_s3_uri=None,
        user_prompt=None,
        textract_raw=None,
        built_prompt=None,
        textract_normalized=None,
        validation_errors=None,
    )
    end_time = time.time()
    time_taken = end_time - start_time
    
    # output the final state to a file
    # dump_form_generator_state(final_state)
    print(f"\nPipeline finished in {time_taken} seconds\n")

if __name__ == "__main__":
    run_pipeline(original_form_s3_uri=OriginalFormS3Uri)

