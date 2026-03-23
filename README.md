## This is the repository for abcd MLOPS form generator AI agents

- This includes 3 services 
- 1- Streamlit UI App
- 2- Backend Api
- 3- Worker; Form-Generator-Agent


### Run the components
- Ensure dependencies are installed (using Poetry or pip).
  - With Poetry:
    - `make deps-install`
    - `make deps-lock`
  

The app provides:
- Chat tab with a multi-line chat prompt and chat history
- Uploads tab for `.pdf`, `.docx`, `.doc`, `.jpeg` and `.png` files (multiple files supported)
- Forms tab with a dynamic Streamlit Form (Contact, Survey, Feedback)


### Using Conda follow these steps
- conda create -y -n abcd-forms-dev python=3.12
- conda activate abcd-forms-dev
- npoetry -V             # verify version (v2.x)
- poetry config virtualenvs.in-project true
- make deps-install
- make deps-lock


### To run main.py from the root folde use:

- `export PYTHONPATH=packages:$PYTHONPATH`
- `poetry -C packages install`
- `python main.py`

### Submit a job (upload → S3, DynamoDB, SQS)

All you need: upload the input file to `customer_id/user_id/job_id/original/`, create a DynamoDB record, and push an SQS message.

**Option A – Script (no API running):**
```bash
export SQS_QUEUE_URL="your-sqs-url"
export UPLOAD_BUCKET="mlops-customers-forms-tests"   # optional
export JOBS_TABLE_NAME="d-mlops-customer-forms-jobs-status-db"  # optional

poetry run python submit_job.py path/to/file.pdf --customer-id Customer1 --user-id user1
```

**Option B – API (all-in-one upload + job):**
```bash
curl -X POST "http://localhost:8000/jobs/upload" \
  -F "file=@path/to/file.pdf" \
  -F "customer_id=Customer1" \
  -F "user_id=user1"
```

**Option C – Presigned URL + POST /jobs:**
1. `POST /upload-url` with `key=customer_id/user_id/job_id/original/filename.pdf`
2. Upload the file to the presigned URL
3. `POST /jobs` with `key`, `customer_id`, `user_id`, `job_id` → creates DynamoDB record (pending), sends SQS message

**Run the SQS worker:**
```bash
export SQS_QUEUE_URL="your-sqs-url"
export DYNAMODB_TABLE_NAME="d-mlops-customer-forms-jobs-status-db"
python services/worker/src/sqs_worker.py
```

### Testing

**Prerequisites:**
- AWS credentials configured (`~/.aws` or env vars)
- For E2E: Test PDF in S3, e.g. `s3://mlops-customers-forms-tests/Customer1/user1/Job1/original/Site_Induction.pdf`
  - Upload: `aws s3 cp <local-pdf> s3://mlops-customers-forms-tests/Customer1/user1/Job1/original/`

**Unit tests**
```bash
make test
```
Runs pytest in `packages`, `services/api`, and `services/worker`.

**Licence form UI tests**

Validates that licence form JSON is compatible with the form preview component. Requires `licence_form_output.json` or `licence_form_from_api.json` in the project root (generate via API or pipeline first).
```bash
cd services/ui && poetry run pytest ../../tests/test_licence_form_ui.py -v
```

**E2E – API**
1. Start API: `make dev-api`
2. Call `POST /generate` with a base64-encoded PDF in the payload:
   ```json
   {"customer_id": "Customer1", "user_id": "user1", "files": [{"filename": "document.pdf", "content_base64": "...", "content_type": "application/pdf"}]}
   ```
3. Expect `success: true` and `form` in the response.

**E2E – Worker pipeline**

Run the form generator agent directly (no SQS):
```bash
cd services/worker
export PYTHONPATH="../../packages:src:$PYTHONPATH"
poetry run python -c "
from agents.form_generator.graph import run_form_generator_agent
s3_uri = 's3://mlops-customers-forms-tests/Customer1/user1/Job1/original/Site_Induction.pdf'
final = run_form_generator_agent(
    customer_id='Customer1', user_id='user1', job_id='test-job-1',
    original_form_s3_uri=s3_uri,
    s3_bucket='mlops-customers-forms-tests',
    s3_key='Customer1/user1/Job1/original/Site_Induction.pdf',
    original_file_name='Site_Induction.pdf'
)
print('Output:', getattr(final, 'last_generated_json_s3_uri', final.get('last_generated_json_s3_uri') if isinstance(final, dict) else None))
"
```
Check that `last_generated_json_s3_uri` is set and the JSON exists in S3.

### Architecture diagram

![abcd-mlops-forms-architecture-diagram](abcd-mlops-forms-architecure-diagram.png)


