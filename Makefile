.PHONY: help install install-dev install-tools setup clean test lint format type-check run dev docker-build docker-up docker-down docker-logs worker beat celery-flower

# Default target
help:
	@echo "Code Review Agent - Development Commands"
	@echo ""
	@echo "Setup & Installation:"
	@echo "  make install       Install production dependencies"
	@echo "  make install-dev   Install development dependencies"
	@echo "  make install-tools Install analysis tools (semgrep, bandit, ruff)"
	@echo "  make setup         Full setup (all dependencies)"
	@echo ""
	@echo "Development:"
	@echo "  make run           Run the API server"
	@echo "  make dev           Run in development mode with auto-reload"
	@echo "  make worker        Start Celery worker"
	@echo "  make beat          Start Celery beat scheduler"
	@echo "  make celery-flower Start Celery monitoring UI"
	@echo ""
	@echo "Code Quality:"
	@echo "  make test          Run tests with coverage"
	@echo "  make lint          Run linter (ruff)"
	@echo "  make format        Format code (ruff)"
	@echo "  make type-check    Run type checker (mypy)"
	@echo "  make check         Run all checks (lint, type-check, test)"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-build  Build Docker images"
	@echo "  make docker-up     Start all services"
	@echo "  make docker-down   Stop all services"
	@echo "  make docker-logs   View logs"
	@echo ""
	@echo "Utilities:"
	@echo "  make clean         Clean build artifacts"
	@echo "  make env           Create .env from .env.example"

# =============================================================================
# Setup & Installation
# =============================================================================

install:
	pip install -e .

install-dev:
	pip install -e ".[dev]"

install-tools:
	pip install -e ".[tools]"

setup: install-dev install-tools
	pre-commit install
	@echo "Setup complete! Don't forget to create your .env file from .env.example"

env:
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		echo "Created .env file. Please edit it with your configuration."; \
	else \
		echo ".env file already exists."; \
	fi

clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info/
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf .ruff_cache/
	rm -rf htmlcov/
	rm -rf .coverage
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete

# =============================================================================
# Development
# =============================================================================

run:
	uvicorn src.main:app --host 0.0.0.0 --port 8000

dev:
	uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload

worker:
	celery -A src.worker worker --loglevel=info

beat:
	celery -A src.worker beat --loglevel=info

celery-flower:
	celery -A src.worker flower --port=5555

# =============================================================================
# Code Quality
# =============================================================================

test:
	pytest tests/ -v --cov=src --cov-report=term-missing --cov-report=html

test-fast:
	pytest tests/ -v -x --tb=short

lint:
	ruff check src/ tests/

lint-fix:
	ruff check src/ tests/ --fix

format:
	ruff format src/ tests/

type-check:
	mypy src/

check: lint type-check test

# =============================================================================
# Docker
# =============================================================================

docker-build:
	docker-compose build

docker-up:
	docker-compose up -d

docker-down:
	docker-compose down

docker-logs:
	docker-compose logs -f

docker-restart:
	docker-compose restart

docker-shell:
	docker-compose exec api /bin/bash

# =============================================================================
# Database & Migrations (if needed in future)
# =============================================================================

# migrate:
# 	alembic upgrade head

# migrate-create:
# 	alembic revision --autogenerate -m "$(name)"

# =============================================================================
# GitHub Webhook Testing
# =============================================================================

webhook-test:
	@echo "Sending test webhook payload..."
	curl -X POST http://localhost:8000/webhooks/github \
		-H "Content-Type: application/json" \
		-H "X-GitHub-Event: pull_request" \
		-H "X-Hub-Signature-256: sha256=test" \
		-d @examples/sample_pr.json

# =============================================================================
# Documentation
# =============================================================================

docs:
	@echo "Documentation available in docs/ directory"
	@echo "  - ARCHITECTURE.md - System architecture"
	@echo "  - DEPLOYMENT.md - Deployment guide"
	@echo "  - CONFIGURATION.md - Configuration reference"
