# make `packages/common` importable as `common`
import sys
from pathlib import Path
import json
sys.path.append(str(Path(__file__).parent / "packages"))

from common.providers import (
    get_textract_client,
    get_s3_client,
    get_form_generator_agent_bedrock_client,
    get_dynamodb_client,
    get_sqs_client,
    get_form_generator_agent_model_id,
    get_default_profile,
    get_default_region
)
import dotenv
import os

dotenv.load_dotenv()

# File_Name = "Corporate_Apparel_Order_Form_Current.pdf"
File_Name = "Site_Induction.pdf"

# Test bucket/object you can access
BUCKET_NAME = "abcd-d-mlops-customer-onboarding"
CustomerId = "Customer1"
UserId = "user1"
JobId = "job1"
S3_KEY = f"{CustomerId}/{UserId}/{JobId}/original/{File_Name}"
s3_uri = f"s3://{BUCKET_NAME}/{S3_KEY}"

def main():
    # local_download_file_path = os.path.join(os.path.dirname(__file__), f"downloaded/{File_Name}")

    # textract_client = get_textract_client()
    # s3_client = get_s3_client(bucket_name=BUCKET_NAME)
    # s3_client.download_file(s3_key=S3_KEY, local_path=local_download_file_path)
    # extracted_data = textract_client.extract_pdf_to_schema(bucket=BUCKET_NAME, key=S3_KEY)
    # print(extracted_data)
    # bedrock_client = get_form_generator_agent_bedrock_client(
    #     {
    #         "model_id": get_form_generator_agent_model_id(), 
    #         "profile_name": get_default_profile(), 
    #         "region_name": get_default_region()
    #         }
    # )
    # response = bedrock_client.invoke_model(
    #     prompt="What is the capital of France? Answer in one word.", 
    #     max_tokens=50
    # )
    # print(response)

    # #testing SQS_Client
    # sqs_client = get_sqs_client(queue_url=os.getenv("SQS_QUEUE_URL"), region_name=os.getenv("AWS_REGION"), profile_name=os.getenv("AWS_PROFILE"))
    # sqs_client.send_message(body="Hello, world!")
    # messages = sqs_client.receive_messages_typed()
    # for message in messages:
    #     print(message.body)
    #     sqs_client.delete_message(receipt_handle=message.receipt_handle)
    #     print("Message deleted")

    #testing DynamoDB_Client
    dynamo_db_client = get_dynamodb_client(table_name=os.getenv("DYNAMODB_TABLE_NAME"), region_name=os.getenv("AWS_REGION"), profile_name=os.getenv("AWS_PROFILE"))
    dynamo_db_client.put_item(item={"job_id": "job2", "status": "pending"})
    item = dynamo_db_client.get_item(key={"job_id": "job2"})
    print(f"Item {json.dumps(item, indent=4)}\n retrieved")
    dynamo_db_client.delete_item(key={"job_id": "job2"})
    print(f"Item {json.dumps(item, indent=4)}\n deleted")

if __name__ == "__main__":
    main()

