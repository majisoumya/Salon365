.PHONY: help install dev-backend dev-frontend dev-owner dev-branch-manager dev-receptionist dev-stylist test-backend lint docker-up docker-down

help:
	@echo "Salon360 Management System - Developer Commands"
	@echo "------------------------------------------------"
	@echo "make install              - Install backend and all frontend portal dependencies"
	@echo "make dev-backend          - Run FastAPI dev server locally on port 8000"
	@echo "make dev-frontend         - Run Customer Web App on port 3000"
	@echo "make dev-owner            - Run Owner Portal on port 3001"
	@echo "make dev-branch-manager   - Run Branch Manager Portal on port 3002"
	@echo "make dev-receptionist     - Run Receptionist Portal on port 3003"
	@echo "make dev-stylist          - Run Stylist Portal on port 3004"
	@echo "make test-backend         - Run pytest suite for backend"
	@echo "make lint                 - Lint backend code with ruff"
	@echo "make docker-up            - Start local PostgreSQL & Redis services via Docker Compose"
	@echo "make docker-down          - Stop Docker Compose services"

install:
	pip install -e backend/
	cd frontend && npm install
	cd frontend-owner && npm install
	cd frontend-branch-manager && npm install
	cd frontend-receptionist && npm install
	cd frontend-stylist && npm install

dev-backend:
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

dev-owner:
	cd frontend-owner && npm run dev

dev-branch-manager:
	cd frontend-branch-manager && npm run dev

dev-receptionist:
	cd frontend-receptionist && npm run dev

dev-stylist:
	cd frontend-stylist && npm run dev

test-backend:
	python -m pytest backend/tests

lint:
	python -m ruff check backend/

docker-up:
	docker compose -f infra/docker/docker-compose.dev.yml up -d postgres redis

docker-down:
	docker compose -f infra/docker/docker-compose.dev.yml down
