.PHONY: help install dev-backend dev-frontend test-backend lint docker-up docker-down

help:
	@echo "Salon360 Management System - Developer Commands"
	@echo "------------------------------------------------"
	@echo "make install       - Install backend and frontend dependencies"
	@echo "make dev-backend   - Run FastAPI dev server locally on port 8000"
	@echo "make dev-frontend  - Run Next.js dev server locally on port 3000"
	@echo "make test-backend  - Run pytest suite for backend"
	@echo "make lint          - Lint backend code with ruff"
	@echo "make docker-up     - Start local PostgreSQL & Redis services via Docker Compose"
	@echo "make docker-down   - Stop Docker Compose services"

install:
	pip install -e backend/
	cd frontend && npm install

dev-backend:
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

test-backend:
	python -m pytest backend/tests

lint:
	python -m ruff check backend/

docker-up:
	docker compose -f infra/docker/docker-compose.dev.yml up -d postgres redis

docker-down:
	docker compose -f infra/docker/docker-compose.dev.yml down
