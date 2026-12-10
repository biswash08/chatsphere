.PHONY: help install install-dev dev up down logs test lint format health

help:
	@echo "ChatSphere API - common commands"
	@echo "  make install      Install runtime dependencies"
	@echo "  make install-dev  Install runtime + development dependencies"
	@echo "  make dev          Run the API with auto-reload"
	@echo "  make up           Start PostgreSQL and Redis containers"
	@echo "  make down         Stop containers"
	@echo "  make health       Query the readiness endpoint"
	@echo "  make test         Run the test suite"
	@echo "  make lint         Run Ruff lint checks"
	@echo "  make format       Format code with Ruff"

install:
	python -m pip install -r requirements.txt

install-dev:
	python -m pip install -r requirements-dev.txt

dev:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

up:
	docker compose up -d db redis

down:
	docker compose down

logs:
	docker compose logs -f

health:
	curl -fsS http://localhost:8000/health/ready

test:
	pytest

lint:
	ruff check .

format:
	ruff format .
