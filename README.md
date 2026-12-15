# Salon360 — AI-Powered Salon Management System

> Production-grade, multi-branch salon operations platform with autonomous WhatsApp receptionist, mobile booking web app, double-booking prevention, auditable wallet ledger, and owner business intelligence.

---

## 1. Project Overview

Salon360 unifies five operational surfaces onto a single authoritative backend:
1. **Public Mobile-First Booking Web App** (No app installation required; customer booking in ≤ 5 taps).
2. **AI WhatsApp Receptionist** (24/7 enquiry handling, availability checking, booking, and advance payment generation).
3. **Owner / Staff Dashboard** (Resource calendar with staff columns, appointments, inventory, and analytics).
4. **AI Owner Business Assistant** (Data-backed natural language Q&A and 2-step confirmed promotions).
5. **Background Automations** (Automated reminders, follow-ups, win-back journeys, and nightly ledger reconciliations).

---

## 2. Architecture & Monorepo Layout

```
salon360/
├── docs/                     # Project audit, specifications, and architecture records
│   └── PROJECT_AUDIT.md      # Approved baseline audit & gap analysis
├── backend/                  # FastAPI Application (Python 3.11+)
│   ├── app/
│   │   ├── api/v1/           # API v1 routes (/health, /ready, etc.)
│   │   ├── core/             # Pydantic Settings, JSON logging, error envelopes
│   │   ├── schemas/          # Pydantic v2 validation models
│   │   └── main.py           # FastAPI factory & middleware configuration
│   ├── tests/                # Pytest unit & integration test suite
│   ├── pyproject.toml        # Backend dependencies & tool config
│   └── Dockerfile
├── frontend/                 # Customer Landing & Booking Web App (Next.js 14, port 3000)
├── frontend-owner/           # Owner Portal (Next.js 14, port 3001)
├── frontend-branch-manager/  # Branch Manager Portal (Next.js 14, port 3002)
├── frontend-receptionist/    # Receptionist Front-Desk Portal (Next.js 14, port 3003)
├── frontend-stylist/         # Stylist Self-Service Portal (Next.js 14, port 3004)
├── packages/
│   └── portal-shared/        # Shared API client, auth/RBAC helpers, types, validators & UI kit
├── infra/
│   └── docker/
│       └── docker-compose.dev.yml  # Local PostgreSQL 16 & Redis 7 services
├── .env.example              # Sanitized environment configuration blueprint
├── .gitignore                # Comprehensive secret & cache exclusion rules
├── Makefile                  # Developer workflow automation
└── IMPLEMENTATION_PLAN (1).md # Detailed 15-day technical blueprint
```

---

## 3. Prerequisites

Ensure the following tools are installed on your host system:
- **Python:** Version 3.11 or higher
- **Node.js:** Version 18.x or 20.x+ (Node 24 LTS compatible) & npm
- **Docker & Docker Compose:** For running local PostgreSQL and Redis containers
- **Git:** Version 2.40+

---

## 4. Local Quickstart Guide

### 4.1 Clone and Environment Setup
```bash
# Clone the repository
git clone <repository-url>
cd salon360

# Initialize environment configuration from template
cp .env.example .env
```

### 4.2 Start Local Database & Redis (Docker Compose)
```bash
# Start PostgreSQL 16 and Redis 7 in the background
make docker-up
# Or directly via docker compose:
docker compose -f infra/docker/docker-compose.dev.yml up -d postgres redis
```

### 4.3 Backend Setup & Startup
```bash
# Install backend dependencies
cd backend
pip install -e ".[dev]"

# Run backend unit tests
python -m pytest tests

# Start FastAPI development server (runs at http://localhost:8000)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- **API Health Liveness Check:** `http://localhost:8000/health`
- **API Readiness Check:** `http://localhost:8000/ready`
- **Interactive OpenAPI Documentation:** `http://localhost:8000/docs`

### 4.4 Frontend Portals Setup & Startup

All portals share the single FastAPI backend (`http://localhost:8000`) via `/api/v1` rewrites configured in each portal's `next.config.mjs`.

| Portal | Folder | Port | Dev Command | Build Command |
|---|---|---|---|---|
| Customer Web App | `frontend/` | `3000` | `npm --prefix frontend run dev` | `npm --prefix frontend run build` |
| Owner Portal | `frontend-owner/` | `3001` | `npm --prefix frontend-owner run dev` | `npm --prefix frontend-owner run build` |
| Branch Manager Portal | `frontend-branch-manager/` | `3002` | `npm --prefix frontend-branch-manager run dev` | `npm --prefix frontend-branch-manager run build` |
| Receptionist Portal | `frontend-receptionist/` | `3003` | `npm --prefix frontend-receptionist run dev` | `npm --prefix frontend-receptionist run build` |
| Stylist Portal | `frontend-stylist/` | `3004` | `npm --prefix frontend-stylist run dev` | `npm --prefix frontend-stylist run build` |

```bash
# Install dependencies for any portal (example: Branch Manager Portal)
cd frontend-branch-manager
cp .env.example .env.local
npm install
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) in your browser to view the application shell.

---

## 5. Developer Command Reference (`Makefile`)

| Command | Description |
|---|---|
| `make install` | Installs dependencies for both backend and frontend. |
| `make dev-backend` | Runs the FastAPI development server with hot reload on port `8000`. |
| `make dev-frontend` | Runs the Next.js development server on port `3000`. |
| `make test-backend` | Executes the backend test suite via `pytest`. |
| `make lint` | Performs code formatting and lint verification via `ruff`. |
| `make docker-up` | Starts local PostgreSQL 16 (`5432`) and Redis 7 (`6379`) containers. |
| `make docker-down` | Stops local container services. |

---

## 6. Security & Conventions

- **Zero Secret Commits:** All secrets, `.env` files, credentials, and certificates are strictly ignored by `.gitignore`.
- **Append-Only Auditing:** Financial and wallet transactions are designed as append-only ledgers to prevent data tampering.
- **Double-Booking Prevention:** Guaranteed at the database level using PostgreSQL GiST exclusion constraints on `(staff_id, occupied)`.
- **Grounded AI:** The AI receptionist operates exclusively through schema-validated tool calls and cryptographically signed slot tokens.

---

## 7. Project Status & Roadmap

- **Step 1: Repository & Reference Audit** — Complete (`docs/PROJECT_AUDIT.md`).
- **Step 2: Project Foundation & Scaffolding** — Complete.
- **Next: Step 3** — Database Schema Migrations, RBAC, Tenancy, and Auth Foundation.
