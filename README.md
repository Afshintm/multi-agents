# Multi agents framework

A comprehensive multi agents framerowk and pipeline using LangGraph agents for intelligent Customer suport with AWS Bedrock.

## 🎯 Overview

This system support customer question and answer 

## 🚀 Quick Start

### 1. Install Dependencies

```bash
# Install Poetry (if needed)
curl -sSL https://install.python-poetry.org | python3 -
export PATH="$HOME/.local/bin:$PATH"

# Setup project
make setup
```

**Note**: Poetry 2.0 removed `poetry shell`. Use `poetry run <command>` or the Makefile targets.

### 2. Configure AWS

```bash
# Interactive AWS SSO setup
aws configure sso --profile default

# Login
make auth
```

### 3. Test Setup

```bash
# Test Bedrock
python providers/bedrock.py

# Run tests
make test
```

### 4. Run Pipeline

```bash
make agents
```

## 📋 Makefile Commands

```bash
make help              # Show all commands
make setup             # Setup environment (one time)
make auth              # Login to AWS SSO
make lint              # Format & lint code
make test              # Run all tests
make test-unit         # Unit tests only (fast!)
make test-integration  # Integration tests
make agents            # Run the pipeline
make docker-build      # Build Docker image
make docker-run        # Run in Docker
make clean             # Clean temp files
```

## 📁 Project Structure

```
├── agents/                        # LangGraph agents
│   ├── agent1/                    # agent1
│   │   ├── src/agent/graph.py     # agent1 graph
│   │   └── langgraph.json         # LangGraph config
│   └── agent2/                    # agent2 ✅ NEW!
│       ├── src/agent/
│       │   ├── graph.py           # Main agent2 graph
│       │   ├── state.py           # State management
│       │   ├── validators.py      # Schema & rules validators
│       │   └── nodes.py           # Validation nodes (17 entities)
│       ├── langgraph.json         # LangGraph config
│       ├── README.md              # Usage documentation
│       ├── ARCHITECTURE.md        # Architecture details
│       └── example.py             # Example script
├── data/
│   ├── input/                     # input files
│   └── output/                    # output files
├── schema/
│   ├── validation/                # Schema definitions (17 JSON files)
│   └── template/                  # Template CSV files
├── utils/                         # Utility functions
│   └── prompts.py                 # Prompt management
├── providers/                     # AWS integrations
│   ├── bedrock.py                 # Bedrock client ✅
│   └── s3.py                      # S3 client ✅
├── tests/                         # Organized tests
│   ├── unit/                      # Fast unit tests
│   ├── integration/               # E2E scenarios
│   │   └── test_validation_agent.py # Validation agent tests ✅
│   └── notebooks/                 # Jupyter notebooks
├── examples/                      # Sample configs
├── prompts/                       # Bedrock prompts
└── main.py                        # Pipeline entry point
```

## 🧪 Testing

### Run Tests

```bash
# All tests
make test

# Unit tests only (fast)
make test-unit

# Integration tests
make test-integration

# Specific scenarios
poetry run pytest -m scenario1 -v
poetry run pytest -m scenario2 -v
```

### Test Coverage

- **70+ test methods**
- **Unit tests**: Bedrock 
- **Integration tests**: 4 different scenarios + end-to-end workflows
- **100% coverage** of utility functions

## 🤖 Using the Agents

### Validation Agent (NEW! ✅)

The validation agent is a LangGraph-based system that validates all 17 HR entities in parallel.

**Features:**
- ✅ Parallel validation of all entities
- ✅ Schema validation (data types, mandatory fields)
- ✅ Business rules validation (regex, uniqueness, ranges, etc.)
- ✅ Comprehensive JSON reports with error details
- ✅ State management throughout the validation process

**Quick Start:**

```bash
# Run agent1 example
python agents/agent1/example.py

# Start agent1 interactively
cd agents/validation && poetry run langgraph dev

# Use in code
from agents.agent1.src.agent.graph import run_validation

final_state = run_validation(
    source_data_directory="data/source",
    schema_directory="schema/validation",
    rules_directory="data/rules",
    output_report_path="output/validation_report.json"
)

print(f"Overall valid: {final_state['overall_valid']}")
print(f"Total errors: {final_state['total_errors']}")
```

**Documentation:**

### Agent2

```bash
# Start agent2 interactively (visit http://localhost:8123)
cd agents/agent2 && poetry run langgraph dev
```

### Run Complete Pipeline

```bash
# All steps (agent1 → agent2)
python main.py

# Individual steps
python main.py --step agent1

python main.py --step agent2
```

## ☁️ AWS Integration

### Bedrock Client

```python
from providers.bedrock import get_bedrock_client

# Initialize (uses profile "default", region "ap-southeast-1")
client = get_bedrock_client()

# Get LLM for agents
llm = client.get_llm()
response = llm.invoke("What is 2+2?")
print(response.content)

# Default model: anthropic.claude-3-7-sonnet-20250219-v1:0
```

### S3 Client

```python
from providers.s3 import get_s3_client

# Initialize
client = get_s3_client(bucket_name="your-bucket")

# Upload/download
client.upload_file("local.csv", "data/remote.csv")
client.download_file("data/remote.csv", "local.csv")

# Batch operations
client.upload_directory("output/", "results/2024-10/")
```

## 🐋 Docker

### Build and Run

```bash
# Build image
make docker-build

# Run pipeline in container
make docker-run

# Open shell in container
docker run -it --rm company-mlops-multi-agents:latest /bin/bash
```


## 🎯 Implementation TODOs

### For Your Team

### Local Development

```bash
# 1. Make changes
vim utils/transformation.py

# 2. Format code
make lint

# 3. Run fast tests
make test-unit

# 4. Run all tests
make test

# 5. Commit
git add . && git commit -m "Your changes"
```

**Note**: All commands use `make` or `poetry run` - no need for `poetry shell` with Poetry 2.0.

### Testing Agents

```bash
# Test agent1
cd agents/agent1
poetry run langgraph dev
# Visit http://localhost:8123

# Test agent2
cd agents/agent2
poetry run langgraph dev
```

## 🐛 Troubleshooting

### AWS Login Expired
```bash
make auth
```

### Tests Fail
```bash
# Clean and retry
make clean
poetry install
make test
```

### Import Errors
```bash
# Ensure in Poetry shell
poetry shell

# Reinstall
poetry install
```

## 📞 Getting Help

```bash
make help          # Show all commands
make show-config   # Show current config (hidden command)
```

## 🤝 Contributing

1. Create feature branch
2. Make changes
3. Run `make lint && make test`
4. Create pull request

## 📄 License

See LICENSE file.

---

**Version**: 1.0.0  
**Last Updated**: October 2025  
**Status**: ✅ Ready for Development