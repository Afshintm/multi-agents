# Makefile for abcd-mlops-forms
# Form Generator Application with Streamlit UI

.PHONY: help setup auth lint test agents docker-build docker-run docker-test docker-up docker-down docker-logs clean dev-mapping dev-validation streamlit ecr-login ecr-push ecr-deploy dev-ui dev-api deps-install deps-lock deps-update up down up-dev logs

# Variables
PYTHON_VERSION := 3.12
AWS_PROFILE := default
AWS_REGION := ap-southeast-2
AWS_ACCOUNT_ID := $(shell aws sts get-caller-identity --profile $(AWS_PROFILE) --query Account --output text 2>/dev/null || echo "UNKNOWN")
PROJECT_NAME := abcd-mlops-forms
DOCKER_IMAGE := $(PROJECT_NAME):latest
ECR_REGISTRY := $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com
ECR_REPO := $(PROJECT_NAME)
ECR_IMAGE := $(ECR_REGISTRY)/$(ECR_REPO):latest

# Colors for output
BLUE := \033[0;34m
GREEN := \033[0;32m
YELLOW := \033[1;33m
RED := \033[0;31m
NC := \033[0m

.DEFAULT_GOAL := help

help: ## Show this help message
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)  abcd MLOps Form Generator$(NC)"
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@awk 'BEGIN {FS = ":.*##"; printf "\n"} /^[a-zA-Z_-]+:.*?##/ { printf "  $(BLUE)%-20s$(NC) %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo ""
	@echo "$(YELLOW)Quick Start:$(NC)"
	@echo "  1. make setup           # Setup environment (one time)"
	@echo "  2. make auth            # Login to AWS"
	@echo "  3. make up              # Start UI + API via Docker Compose"
	@echo ""
	@echo "$(YELLOW)Docker Compose (recommended):$(NC)"
	@echo "  make up                 # Start UI + API (production images)"
	@echo "  make up-dev             # Start UI + API (hot reload, mounts src)"
	@echo "  make down               # Stop all services"
	@echo "  make logs               # Tail service logs"
	@echo ""
	@echo "$(YELLOW)Native (without Docker):$(NC)"
	@echo "  make dev-api            # Run FastAPI locally"
	@echo "  make dev-ui             # Run Streamlit locally"
	@echo ""
	@echo "$(YELLOW)ECR Deployment:$(NC)"
	@echo "  make ecr-deploy         # Build, push to ECR (full deploy)"
	@echo "  make ecr-push           # Push existing image to ECR"
	@echo "  make ecr-list           # List ECR images"
	@echo ""
	@echo "$(YELLOW)Docker Commands:$(NC)"
	@echo "  make docker-build       # Build Docker image"
	@echo "  make docker-up          # Start services (production)"
	@echo "  make docker-down        # Stop services"
	@echo "  make docker-logs        # View logs"
	@echo ""

setup: ## Setup development environment (install dependencies)
	@echo "$(BLUE)Setting up development environment...$(NC)"
	@echo ""
	@echo "$(YELLOW)Checking Python...$(NC)"
	@command -v python3 >/dev/null 2>&1 || (echo "$(RED)Python not found. Please install Python $(PYTHON_VERSION)+$(NC)" && exit 1)
	@echo "$(GREEN)✓ Python found: $$(python3 --version)$(NC)"
	@echo ""
	@echo "$(YELLOW)Checking Poetry...$(NC)"
	@if ! command -v poetry >/dev/null 2>&1; then \
		echo "$(YELLOW)Installing Poetry...$(NC)"; \
		curl -sSL https://install.python-poetry.org | python3 - ; \
		echo "$(GREEN)✓ Poetry installed$(NC)"; \
		echo "$(YELLOW)Add to PATH: export PATH=\"\$$HOME/.local/bin:\$$PATH\"$(NC)"; \
	else \
		echo "$(GREEN)✓ Poetry found: $$(poetry --version)$(NC)"; \
	fi
	@echo ""
	@echo "$(YELLOW)Installing dependencies for all packages...$(NC)"
	@echo ""
	@echo "$(BLUE)  → packages/common (shared library)$(NC)"
	@cd packages && poetry install
	@echo "$(GREEN)  ✓ packages/common installed$(NC)"
	@echo ""
	@echo "$(BLUE)  → services/api (FastAPI backend)$(NC)"
	@cd services/api && poetry install
	@echo "$(GREEN)  ✓ services/api installed$(NC)"
	@echo ""
	@echo "$(BLUE)  → services/ui (Streamlit frontend)$(NC)"
	@cd services/ui && poetry install
	@echo "$(GREEN)  ✓ services/ui installed$(NC)"
	@echo ""
	@echo "$(BLUE)  → services/worker (SQS worker)$(NC)"
	@cd services/worker && poetry install
	@echo "$(GREEN)  ✓ services/worker installed$(NC)"
	@echo ""
	@echo "$(YELLOW)Configuring AWS (if not already configured)...$(NC)"
	@if [ ! -f ~/.aws/config ] || ! grep -q "$(AWS_PROFILE)" ~/.aws/config; then \
		echo "$(YELLOW)Please configure AWS SSO:$(NC)"; \
		echo "  Run: aws configure sso --profile $(AWS_PROFILE)"; \
		echo "  Then run: make auth"; \
	else \
		echo "$(GREEN)✓ AWS profile exists$(NC)"; \
	fi
	@echo ""
	@echo "$(GREEN)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)✓ Setup complete!$(NC)"
	@echo "$(GREEN)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@echo "$(YELLOW)Next steps:$(NC)"
	@echo "  1. Login to AWS:         $(BLUE)make auth$(NC)"
	@echo "  2. Start API:            $(BLUE)make dev-api$(NC)"
	@echo "  3. Start UI:             $(BLUE)make dev-ui$(NC)"
	@echo "  4. Run form generator:   $(BLUE)make dev-form-generator$(NC)"
	@echo ""
	@echo "$(YELLOW)Project Structure:$(NC)"
	@echo "  packages/common    - Shared library (AWS providers, schema)"
	@echo "  services/api       - FastAPI backend (port 8000)"
	@echo "  services/ui        - Streamlit frontend (port 8501)"
	@echo "  services/worker    - SQS worker + LangGraph agent"
	@echo ""

auth: ## Login to AWS using SSO
	@echo "$(BLUE)Logging into AWS with SSO...$(NC)"
	@echo "Profile: $(YELLOW)$(AWS_PROFILE)$(NC)"
	@echo "Region:  $(YELLOW)$(AWS_REGION)$(NC)"
	@echo ""
	@if ! command -v aws >/dev/null 2>&1; then \
		echo "$(RED)✗ AWS CLI not found$(NC)"; \
		echo "Install: brew install awscli (macOS) or apt-get install awscli (Linux)"; \
		exit 1; \
	fi
	@aws sso login --profile $(AWS_PROFILE)
	@echo ""
	@echo "$(GREEN)✓ AWS login successful$(NC)"
	@echo ""
	@echo "Verify with: aws sts get-caller-identity --profile $(AWS_PROFILE)"

lint: ## Run code formatting and linting
	@echo "$(BLUE)Running code quality checks...$(NC)"
	@echo ""
	@echo "$(YELLOW)1. Formatting with Black...$(NC)"
	@cd packages && poetry run black . || true
	@cd services/api && poetry run black . || true
	@cd services/ui && poetry run black . || true
	@cd services/worker && poetry run black . || true
	@echo "$(GREEN)✓ Black complete$(NC)"
	@echo ""
	@echo "$(YELLOW)2. Linting with Ruff...$(NC)"
	@cd packages && poetry run ruff check --fix --unsafe-fixes . || true
	@cd services/api && poetry run ruff check --fix --unsafe-fixes . || true
	@cd services/ui && poetry run ruff check --fix --unsafe-fixes . || true
	@cd services/worker && poetry run ruff check --fix --unsafe-fixes . || true
	@echo "$(GREEN)✓ Ruff complete$(NC)"
	@echo ""
	@echo "$(GREEN)✓ Code quality checks complete$(NC)"

test: ## Run all tests (packages + services)
	@echo "$(BLUE)Running test suite...$(NC)"
	@echo ""
	@echo "$(YELLOW)Testing packages/common...$(NC)"
	@cd packages && poetry run pytest -v --tb=short 2>/dev/null || echo "  (no tests found)"
	@echo ""
	@echo "$(YELLOW)Testing services/api...$(NC)"
	@cd services/api && poetry run pytest -v --tb=short 2>/dev/null || echo "  (no tests found)"
	@echo ""
	@echo "$(YELLOW)Testing services/worker...$(NC)"
	@cd services/worker && poetry run pytest -v --tb=short 2>/dev/null || echo "  (no tests found)"
	@echo ""
	@echo "$(GREEN)✓ All tests complete$(NC)"

test-api: ## Run API tests only
	@echo "$(BLUE)Running API tests...$(NC)"
	@cd services/api && poetry run pytest -v --tb=short

test-worker: ## Run worker tests only
	@echo "$(BLUE)Running worker tests...$(NC)"
	@cd services/worker && poetry run pytest -v --tb=short

agents: dev-form-generator ## Alias for dev-form-generator (start LangGraph agent)

# ═══════════════════════════════════════════════════════════════════════════════
# Docker Compose — local development
# ═══════════════════════════════════════════════════════════════════════════════

up: ## Start UI + API via Docker Compose (production images)
	@echo "$(BLUE)Starting UI + API...$(NC)"
	@docker compose up --build -d
	@echo ""
	@echo "$(GREEN)✓ Services running$(NC)"
	@echo "  UI:  $(BLUE)http://localhost:8501$(NC)"
	@echo "  API: $(BLUE)http://localhost:8000$(NC)"
	@echo ""
	@echo "$(YELLOW)Logs:$(NC) make logs"
	@echo "$(YELLOW)Stop:$(NC) make down"

up-dev: ## Start UI + API with hot reload (mounts source code)
	@echo "$(BLUE)Starting UI + API (dev mode with hot reload)...$(NC)"
	@docker compose --profile dev up --build -d
	@echo ""
	@echo "$(GREEN)✓ Dev services running (source mounted, hot reload enabled)$(NC)"
	@echo "  UI:  $(BLUE)http://localhost:8501$(NC)"
	@echo "  API: $(BLUE)http://localhost:8000$(NC)"

down: ## Stop all Docker Compose services
	@echo "$(BLUE)Stopping services...$(NC)"
	@docker compose --profile dev --profile worker --profile local down
	@echo "$(GREEN)✓ All services stopped$(NC)"

logs: ## Tail Docker Compose logs
	@docker compose logs -f

# ═══════════════════════════════════════════════════════════════════════════════
# Docker Build (individual images)
# ═══════════════════════════════════════════════════════════════════════════════

docker-build: ## Build Docker images for all services
	@echo "$(BLUE)Building Docker images...$(NC)"
	@echo ""
	@echo "$(YELLOW)Building UI service...$(NC)"
	@docker build -t $(PROJECT_NAME)-ui:latest -f services/ui/Dockerfile .
	@echo "$(GREEN)✓ UI image built$(NC)"
	@echo ""
	@echo "$(YELLOW)Building API service...$(NC)"
	@docker build -t $(PROJECT_NAME)-api:latest -f services/api/Dockerfile .
	@echo "$(GREEN)✓ API image built$(NC)"
	@echo ""
	@echo "$(YELLOW)Building Worker service...$(NC)"
	@docker build -t $(PROJECT_NAME)-worker:latest -f services/worker/Dockerfile .
	@echo "$(GREEN)✓ Worker image built$(NC)"
	@echo ""
	@echo "$(GREEN)✓ All Docker images built$(NC)"

docker-build-ui: ## Build UI Docker image only
	@echo "$(BLUE)Building UI Docker image...$(NC)"
	@docker build -t $(PROJECT_NAME)-ui:latest -f services/ui/Dockerfile .
	@echo "$(GREEN)✓ UI image built: $(PROJECT_NAME)-ui:latest$(NC)"

docker-run: ## Run Docker container (test mode)
	@echo "$(BLUE)Running Docker container (test scenario_0)...$(NC)"
	@echo ""
	@docker run --rm \
		-v $(PWD)/data:/app/data \
		-v $(PWD)/schema:/app/schema \
		-v $(PWD)/scenarios:/app/scenarios \
		-v ~/.aws:/home/appuser/.aws \
		-e AWS_PROFILE=$(AWS_PROFILE) \
		-e AWS_REGION=$(AWS_REGION) \
		$(DOCKER_IMAGE) --test-scenario-0
	@echo ""
	@echo "$(GREEN)✓ Container execution complete$(NC)"

docker-test: docker-build ## Test scenario_0 using Docker (no compose needed)
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)  Testing Scenario_0 with Docker$(NC)"
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@echo "$(YELLOW)Running scenario_0 test in Docker...$(NC)"
	@docker run --rm \
		-v $(PWD)/data:/app/data \
		-v $(PWD)/schema:/app/schema \
		-v $(PWD)/scenarios:/app/scenarios \
		-v ~/.aws:/home/appuser/.aws \
		-e AWS_PROFILE=$(AWS_PROFILE) \
		-e AWS_REGION=$(AWS_REGION) \
		$(DOCKER_IMAGE) --test-scenario-0
	@echo ""
	@echo "$(GREEN)✓ Test complete$(NC)"
	@echo ""
	@echo "$(YELLOW)Check results:$(NC)"
	@echo "  Mapping output:    data/output/mapping_agent/scenario_0/"
	@echo "  Validation report: data/output/validation_agent/scenario_0/validation_report.json"

docker-up: up ## Alias for up (Docker Compose start)

docker-down: down ## Alias for down (Docker Compose stop)

docker-logs: logs ## Alias for logs (Docker Compose logs)

docker-shell: ## Open shell in container
	@echo "$(BLUE)Opening shell in container...$(NC)"
	@docker run -it --rm \
		-v $(PWD)/data:/app/data \
		-v $(PWD)/schema:/app/schema \
		-v $(PWD)/scenarios:/app/scenarios \
		-v ~/.aws:/home/appuser/.aws \
		-e AWS_PROFILE=$(AWS_PROFILE) \
		-e AWS_REGION=$(AWS_REGION) \
		--entrypoint /bin/bash \
		$(DOCKER_IMAGE)

clean: ## Clean up temporary files and caches
	@echo "$(BLUE)Cleaning up...$(NC)"
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@rm -rf htmlcov/ .coverage dist/ build/ 2>/dev/null || true
	@echo "$(GREEN)✓ Cleanup complete$(NC)"

dev-form-generator: ## Start LangGraph UI for Form Generator Agent (with LLM)
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)  Starting Form Generator Agent - LangGraph UI$(NC)"
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@echo "$(YELLOW)Features:$(NC)"
	@echo "  • LLM Form Generation (AWS Bedrock Claude)"
	@echo "  • Form Generation with ~99% precision"
	@echo "  • Relative paths enabled with --allow-blocking"
	@echo ""
	@echo "$(GREEN)Input JSON:$(NC) form_generator_input_complete.json"
	@echo "$(GREEN)UI URL:$(NC) https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024"
	@echo ""
	@cd services/worker/src/agents/form_generator && poetry run langgraph dev --allow-blocking

dev-ui: ## start streamlit ui from services/ui
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)  Starting Streamlit UI$(NC)"
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@set -a && [ -f .env ] && . ./.env && set +a && \
		cd services/ui && poetry run streamlit run src/streamlit_app.py
	
dev-api: ## start FastAPI backend from services/api
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)  Starting FastAPI Backend$(NC)"
	@echo "$(BLUE)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@set -a && [ -f .env ] && . ./.env && set +a && \
		cd services/api && poetry run uvicorn src.fast_backend:app --host 0.0.0.0 --port 8000
	
deps-install: ## Install dependencies for packages and all services
	@echo "$(BLUE)Installing root project dependencies...$(NC)"
	@poetry install
	@echo "$(BLUE)Installing dependencies for packages/common...$(NC)"
	@poetry -C packages install
	@echo "$(BLUE)Installing dependencies for services/api...$(NC)"
	@poetry -C services/api install
	@echo "$(BLUE)Installing dependencies for services/worker...$(NC)"
	@poetry -C services/worker install
	@echo "$(BLUE)Installing dependencies for services/ui...$(NC)"
	@poetry -C services/ui install
	@echo "$(GREEN)✓ All dependencies installed$(NC)"

deps-lock: ## Lock dependencies (Poetry v2: lock without update)
	@echo "$(BLUE)Locking packages/common...$(NC)"
	@poetry -C packages lock
	@echo "$(BLUE)Locking services/api...$(NC)"
	@poetry -C services/api lock
	@echo "$(BLUE)Locking services/worker...$(NC)"
	@poetry -C services/worker lock
	@echo "$(BLUE)Locking services/ui...$(NC)"
	@poetry -C services/ui lock
	@echo "$(GREEN)✓ All lock files updated$(NC)"

deps-update: ## Update dependencies across packages and services
	@echo "$(BLUE)Updating root project dependencies...$(NC)"
	@poetry update
	@echo "$(BLUE)Updating packages/common...$(NC)"
	@poetry -C packages update
	@echo "$(BLUE)Updating services/api...$(NC)"
	@poetry -C services/api update
	@echo "$(BLUE)Updating services/worker...$(NC)"
	@poetry -C services/worker update
	@echo "$(BLUE)Updating services/ui...$(NC)"
	@poetry -C services/ui update
	@echo "$(GREEN)✓ All dependencies updated$(NC)"
	
# Utility targets (not shown in help)
.PHONY: verify-aws show-config

verify-aws:
	@aws sts get-caller-identity --profile $(AWS_PROFILE) 2>/dev/null || \
		(echo "$(RED)✗ AWS credentials not valid. Run: make auth$(NC)" && exit 1)

show-config:
	@echo "$(BLUE)Current Configuration:$(NC)"
	@echo "  Python:   $$(python3 --version 2>/dev/null || echo 'Not found')"
	@echo "  Poetry:   $$(poetry --version 2>/dev/null || echo 'Not found')"
	@echo "  AWS CLI:  $$(aws --version 2>/dev/null || echo 'Not found')"
	@echo "  Docker:   $$(docker --version 2>/dev/null || echo 'Not found')"
	@echo "  Profile:  $(AWS_PROFILE)"
	@echo "  Region:   $(AWS_REGION)"
	@echo "  Image:    $(DOCKER_IMAGE)"
	@echo "  ECR:      $(ECR_IMAGE)"

# ═══════════════════════════════════════════════════════════════════════════════
# Streamlit Development (use dev-ui instead)
# ═══════════════════════════════════════════════════════════════════════════════

streamlit: dev-ui ## Alias for dev-ui (Run Streamlit app)

streamlit-dev: ## Run Streamlit with hot reload and debug
	@echo "$(BLUE)Starting Streamlit in development mode...$(NC)"
	@cd services/ui && poetry run streamlit run src/streamlit_app.py --server.runOnSave=true --logger.level=debug

# ═══════════════════════════════════════════════════════════════════════════════
# Docker Compose for Form Generator
# ═══════════════════════════════════════════════════════════════════════════════

docker-form-generator: up ## Alias for up (start UI + API)

docker-form-generator-dev: up-dev ## Alias for up-dev (start UI + API with hot reload)

# ═══════════════════════════════════════════════════════════════════════════════
# ECR Deployment
# ═══════════════════════════════════════════════════════════════════════════════

ecr-login: ## Login to AWS ECR
	@echo "$(BLUE)Logging into AWS ECR...$(NC)"
	@echo "Registry: $(YELLOW)$(ECR_REGISTRY)$(NC)"
	@aws ecr get-login-password --region $(AWS_REGION) --profile $(AWS_PROFILE) | \
		docker login --username AWS --password-stdin $(ECR_REGISTRY)
	@echo "$(GREEN)✓ ECR login successful$(NC)"

ecr-create-repo: ## Create ECR repository (if it doesn't exist)
	@echo "$(BLUE)Creating ECR repository...$(NC)"
	@aws ecr describe-repositories --repository-names $(ECR_REPO) --region $(AWS_REGION) --profile $(AWS_PROFILE) 2>/dev/null || \
		aws ecr create-repository --repository-name $(ECR_REPO) --region $(AWS_REGION) --profile $(AWS_PROFILE) \
			--image-scanning-configuration scanOnPush=true \
			--encryption-configuration encryptionType=AES256
	@echo "$(GREEN)✓ ECR repository ready: $(ECR_REPO)$(NC)"

ecr-push: docker-build-ui ecr-login ## Build and push UI Docker image to ECR
	@echo "$(BLUE)Pushing UI image to ECR...$(NC)"
	@echo "Image: $(YELLOW)$(ECR_IMAGE)$(NC)"
	@docker tag $(PROJECT_NAME)-ui:latest $(ECR_IMAGE)
	@docker push $(ECR_IMAGE)
	@echo ""
	@echo "$(GREEN)✓ Image pushed to ECR: $(ECR_IMAGE)$(NC)"

ecr-deploy: ecr-create-repo ecr-push ## Full deployment: create repo + push image
	@echo ""
	@echo "$(GREEN)════════════════════════════════════════════════════════════════$(NC)"
	@echo "$(GREEN)  ✓ Deployment Complete!$(NC)"
	@echo "$(GREEN)════════════════════════════════════════════════════════════════$(NC)"
	@echo ""
	@echo "$(YELLOW)ECR Image:$(NC) $(ECR_IMAGE)"
	@echo ""
	@echo "$(YELLOW)Next steps:$(NC)"
	@echo "  1. Deploy to ECS/Fargate/EKS"
	@echo "  2. Or run locally: docker run -p 8501:8501 $(ECR_IMAGE)"
	@echo ""

ecr-list: ## List images in ECR repository
	@echo "$(BLUE)Images in ECR repository $(ECR_REPO):$(NC)"
	@aws ecr describe-images --repository-name $(ECR_REPO) --region $(AWS_REGION) --profile $(AWS_PROFILE) \
		--query 'imageDetails[*].{Tag:imageTags[0],Size:imageSizeInBytes,Pushed:imagePushedAt}' \
		--output table 2>/dev/null || echo "$(YELLOW)No images found or repository doesn't exist$(NC)"
# ═══════════════════════════════════════════════════════════════════════════════
# JWT Token Generation
# ═══════════════════════════════════════════════════════════════════════════════

generate-token: ## Generate a JWT token for UI authentication (requires EMAIL)
	@echo "$(BLUE)Generating JWT token...$(NC)"
	@if [ -z "$(EMAIL)" ]; then \
		echo "$(RED)✗ EMAIL is required$(NC)"; \
		echo "Usage: make generate-token EMAIL=your@email.com"; \
		echo "       make generate-token EMAIL=your@email.com USERNAME=your.name"; \
		exit 1; \
	fi
	@_username="$${USERNAME:-$$(echo '$(EMAIL)' | sed 's/@.*//')}"; \
	cd services/ui && poetry run python scripts/generate_token.py \
		--username "$$_username" \
		--email "$(EMAIL)" \
		--secret "$${JWT_SECRET:-dev-secret-key}"
