 <div align="center">

# ◈ AGENTOPS

### **ABYSSAL INTELLIGENCE**
**THE CONTROL PLANE FOR INTELLIGENT AGENTS**

*Build. Orchestrate. Observe. Evaluate. Improve.*

[![Next.js](https://img.shields.io/badge/Next.js-16.4.5-0A192F?style=for-the-badge&logo=next.js&logoColor=00E5FF)](https://nextjs.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-0A192F?style=for-the-badge&logo=typescript&logoColor=00E5FF)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.165.0-0A192F?style=for-the-badge&logo=fastapi&logoColor=00E5FF)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.12+-0A192F?style=for-the-badge&logo=python&logoColor=00E5FF)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.2+-0A192F?style=for-the-badge&logo=langchain&logoColor=00E5FF)](https://langchain-ai.github.io/langgraph/)
[![MongoDB](https://img.shields.io/badge/MongoDB-Atlas-0A192F?style=for-the-badge&logo=mongodb&logoColor=00E5FF)](https://www.mongodb.com/atlas)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-v4-0A192F?style=for-the-badge&logo=tailwindcss&logoColor=00E5FF)](https://tailwindcss.com/)

</div>

---

## Table of Contents

- [What is AgentOps?](#what-is-agentops)
- [Problem Statement & Product Vision](#problem-statement--product-vision)
- [Core Capabilities](#core-capabilities)
- [Architecture Overview](#architecture-overview)
- [Workflow Execution Lifecycle](#workflow-execution-lifecycle)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Implemented Features vs. Future Roadmap](#implemented-features-vs-future-roadmap)
- [Prerequisites](#prerequisites)
- [Windows Local Setup](#windows-local-setup)
- [Environment Variable Configuration](#environment-variable-configuration)
- [Backend Startup](#backend-startup)
- [Frontend Startup](#frontend-startup)
- [API Documentation & Endpoints](#api-documentation--endpoints)
- [Testing](#testing)
- [Current Limitations & Provider Requirements](#current-limitations--provider-requirements)
- [Security Considerations](#security-considerations)
- [Future Roadmap](#future-roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## What is AgentOps?

**AgentOps** by **Abyssal Intelligence** is a full-stack control plane for building, orchestrating, observing, and evaluating intelligent AI agents and multi-step workflows.

It pairs a **FastAPI** and **LangGraph** orchestration backend—backed by **MongoDB**—with a **Next.js** and **TypeScript** operations dashboard.

Together, they provide a unified interface for managing agent definitions, executing stateful graphs with conditional branching and retry recovery, inspecting step-by-step execution traces and token usage, and running dataset-driven evaluations.

---

## Problem Statement & Product Vision

### The Problem

Modern AI agent systems quickly outgrow ad-hoc scripts. Teams building multi-step agentic workflows face recurring operational gaps:

- **Opaque execution:** Hard to trace which step failed, what state was passed, or why a branch was taken.
- **Fragile orchestration:** Lack of structured retry policies, recovery paths, and deterministic state transitions.
- **Unmonitored costs & latency:** Limited visibility into token consumption, step latency, and failure rates across runs.
- **Ad-hoc evaluation:** No repeatable way to benchmark agent outputs against structured datasets and test cases.

### Product Vision

AgentOps provides a single, structured control plane—**Abyssal Intelligence**—where engineering teams can:

1. **Build** reusable agent configurations and multi-step workflow definitions.
2. **Orchestrate** stateful execution graphs with LangGraph, conditional routing, and controlled retries.
3. **Observe** executions through step-level traces, structured logs, latency breakdowns, and token metrics.
4. **Evaluate** agent quality systematically using datasets, test cases, scoring, and LLM-as-a-judge pipelines.
5. **Improve** reliability and cost efficiency based on empirical telemetry.

---

## Core Capabilities

| Capability | Description |
| :--- | :--- |
| **Agent Management** | CRUD lifecycle for agent definitions persisted in MongoDB. |
| **Workflow Management** | Create, inspect, update, and delete multi-step workflow definitions with structured steps and routing rules. |
| **Workflow Execution Engine** | Orchestrates workflow runs, persisting execution state, step outputs, and final status. |
| **LangGraph Orchestration** | Compiles and executes workflows as stateful LangGraph `StateGraph` pipelines with typed state propagation. |
| **Conditional Branching** | Supports dynamic edge routing between workflow steps based on step outcomes and state conditions. |
| **Controlled Retry & Recovery** | Configurable retry handling and failure tracking for resilient step execution. |
| **Execution Monitoring & Observability** | Monitoring endpoints for system overview, execution metrics, failure statistics, and latency distributions. |
| **Execution Traces** | Step-by-step execution trace inspection and paginated operational logs. |
| **Token Usage & Execution Metrics** | Tracks prompt/completion token usage and per-execution/per-step performance metrics when provider usage data is available. |
| **Agent Evaluation** | Runs evaluations against agents/workflows using evaluation, scoring, and LLM judge services. |
| **Evaluation Datasets & Test Cases** | Manages evaluation datasets and test cases through CRUD APIs and per-case evaluation results. |
| **Frontend Dashboard & API Integration** | Interactive Next.js dashboard with panels for Agents, Workflows, Execution Traces, Monitoring, and Evaluations. |

---

## Architecture Overview

AgentOps follows a decoupled client-server architecture.

The Next.js frontend communicates with the FastAPI REST API (`/api/v1`). The backend coordinates workflow execution through LangGraph, uses the configured LLM provider for inference-enabled steps, and persists application data and execution records in MongoDB.

Not every execution path requires a live LLM request. Deterministic and mocked paths can be used for testing and controlled execution scenarios.

```mermaid
flowchart TB
    subgraph Client["Frontend — Next.js 16 (TypeScript + Tailwind CSS v4)"]
        UI["Operations Dashboard"]
        API_Client["Typed API Clients"]
        UI --> API_Client
    end

    subgraph Backend["Backend — FastAPI"]
        Routes["API v1 Routers"]
        ExecEngine["Execution Engine"]
        Graph["LangGraph Orchestrator"]
        EvalEngine["Evaluation Engine"]
        MonService["Monitoring Service"]
        LLMProvider["LLM Provider"]
        Repos["MongoDB Repositories"]

        Routes --> ExecEngine
        ExecEngine --> Graph
        Routes --> EvalEngine
        Routes --> MonService
        Graph --> LLMProvider
        EvalEngine --> LLMProvider
        ExecEngine --> Repos
        EvalEngine --> Repos
        MonService --> Repos
    end

    subgraph External["External Services"]
        Mongo[("MongoDB Atlas / Local")]
        OpenAI["Configured OpenAI-compatible API"]
    end

    API_Client -- "HTTP / JSON" --> Routes
    Repos -- "PyMongo" --> Mongo
    LLMProvider -- "HTTPS when configured" --> OpenAI
```

### Execution Paths

- **Orchestration:** LangGraph manages workflow state, step transitions, conditional routing, and controlled recovery.
- **LLM-enabled execution:** Steps requiring model inference use the configured provider and require valid credentials.
- **Deterministic or mocked execution:** Tests and controlled scenarios can exercise execution and evaluation logic without paid live inference.
- **Persistence:** MongoDB repositories store application records, executions, evaluation data, and monitoring information.

---

## Workflow Execution Lifecycle

When a workflow execution is triggered via `POST /api/v1/executions/run`, the backend validates the workflow, initializes its execution state, invokes the orchestration engine, and records available telemetry.

The LLM provider is involved when a workflow step requires live model inference. Other controlled or mocked execution paths do not necessarily call an external provider.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Dashboard as Next.js Dashboard
    participant API as FastAPI
    participant Engine as Execution Engine
    participant Graph as LangGraph
    participant LLM as LLM Provider
    participant DB as MongoDB

    User->>Dashboard: Trigger Workflow
    Dashboard->>API: POST /api/v1/executions/run
    API->>DB: Fetch Workflow and Create Execution
    API->>Engine: Execute Workflow
    Engine->>Graph: Build and Invoke StateGraph

    loop Workflow Steps
        Graph->>Graph: Execute Step Logic

        alt LLM-enabled step
            Graph->>LLM: Request Model Inference
            LLM-->>Graph: Model Output and Usage
        else Deterministic or Mocked step
            Graph->>Graph: Produce Controlled Output
        end

        Graph->>Graph: Evaluate Conditional Routing

        opt Step Failure with Retries Remaining
            Graph->>Graph: Controlled Retry
        end
    end

    Graph-->>Engine: Final State, Traces and Metrics
    Engine->>DB: Persist Execution Results
    API-->>Dashboard: Execution Response
    Dashboard-->>User: Display Status and Traces
```

---

## Technology Stack

| Layer | Technology | Version / Details |
| :--- | :--- | :--- |
| **Frontend Framework** | Next.js App Router | `16.4.5` |
| **Frontend Language** | TypeScript | `^5` |
| **UI & Styling** | React, Tailwind CSS, Lucide React, Recharts | React `19.3.0`, Tailwind `^4` |
| **Backend Framework** | FastAPI + Uvicorn | FastAPI `0.165.0` |
| **Backend Language** | Python | `3.12+` |
| **Orchestration** | LangGraph | `>=1.2.25,<2.0.0` |
| **Data Validation** | Pydantic & Pydantic Settings | Pydantic `2.14.4` |
| **Database** | MongoDB / PyMongo | PyMongo `4.20.1` |
| **Observability** | OpenTelemetry API | `1.45.2` |
| **Security Dependencies** | PyJWT, Argon2-cffi, pwdlib | Configured dependencies; route-level authentication is not yet enforced. |

---

## Project Structure

```text
AgentOps/
├── .gitignore
├── sync-to-github.bat
├── README.md
├── backend/
│   ├── .env.example
│   ├── .gitignore
│   ├── requirements.txt
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── routes/
│   │   └── services/
│   ├── tests/
│   └── test_*.py
└── frontend/
    ├── .env.example
    ├── .gitignore
    ├── eslint.config.mjs
    ├── next.config.ts
    ├── package.json
    ├── tsconfig.json
    ├── app/
    │   ├── globals.css
    │   ├── layout.tsx
    │   └── page.tsx
    ├── components/
    │   ├── charts/
    │   ├── active-agents.tsx
    │   ├── agent-swarms-panel.tsx
    │   ├── demo-badge.tsx
    │   ├── evaluation-panel.tsx
    │   ├── execution-traces-panel.tsx
    │   ├── metric-card.tsx
    │   ├── monitoring-panel.tsx
    │   ├── recent-executions.tsx
    │   ├── sidebar.tsx
    │   ├── system-health.tsx
    │   ├── top-nav.tsx
    │   └── workflows-panel.tsx
    ├── lib/
    │   ├── agentops-api.ts
    │   ├── evaluation-api.ts
    │   ├── mock-data.ts
    │   └── monitoring-api.ts
    └── types/
        └── dashboard.ts
```

---

## Implemented Features vs. Future Roadmap

| Feature Area | Current Status | Notes |
| :--- | :--- | :--- |
| **Agent CRUD & Persistence** | Implemented | Agent API routes and MongoDB repository. |
| **Workflow CRUD & Persistence** | Implemented | Workflow API routes and MongoDB repository. |
| **LangGraph Execution Engine** | Implemented | Stateful execution, conditional branching, retry recovery. |
| **Monitoring & Telemetry APIs** | Implemented | Overview, execution metrics, logs, failures, latency, token usage. |
| **Evaluation Datasets & Runs** | Implemented | Dataset CRUD, evaluation execution, scoring, LLM judge service. |
| **Next.js Operations Dashboard** | Implemented | Panels for agents, workflows, traces, monitoring, and evaluations. |
| **JWT Authentication & RBAC Enforcement** | Planned | Security dependencies and configuration exist, but route-level authentication and authorization are not yet enforced. |
| **Multi-Provider LLM Routing** | Planned | Current provider integration targets OpenAI-compatible endpoints. |
| **Production Deployment Configuration** | Planned | Production hosting and deployment have not been provisioned or verified. |

---

## Prerequisites

- **OS:** Windows 10 / Windows 11
- **Python:** `3.12+` (tested with Python `3.12.10`)
- **Node.js:** `20+`
- **Package Manager:** npm
- **Database:** MongoDB Atlas cluster or local MongoDB instance
- **LLM Key:** Optional for tests; required for live OpenAI inference.

---

## Windows Local Setup

### 1. Clone the Repository

```powershell
git clone https://github.com/nimraa9090/AgentOps.git
cd AgentOps
```

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Configure the environment variables in `backend/.env`.

### 3. Frontend Setup

Open a new terminal in the repository root:

```powershell
cd frontend
npm install
copy .env.example .env.local
```

Configure `NEXT_PUBLIC_API_URL` in `frontend/.env.local`.

---

## Environment Variable Configuration

### Backend (`backend/.env`)

Defined in `backend/app/config.py` and `backend/.env.example`:

| Variable | Default / Example | Description |
| :--- | :--- | :--- |
| `PROJECT_NAME` | `"AgentOps API"` | FastAPI application title. |
| `VERSION` | `"1.0.0"` | API version string. |
| `ENVIRONMENT` | `"development"` | Runtime environment. |
| `DEBUG` | `True` | Enables debug mode. |
| `HOST` | `"0.0.0.0"` | Uvicorn bind host. |
| `PORT` | `8000` | Uvicorn bind port. |
| `CORS_ORIGINS` | Local frontend URLs | Comma-separated allowed CORS origins. |
| `MONGODB_URI` | Empty by default | MongoDB Atlas or local connection URI. |
| `DATABASE_NAME` | `"agentops_abyssal"` | Target MongoDB database name. |
| `SECRET_KEY` | Development placeholder | Secret key configuration; replace before deployment. |
| `ALGORITHM` | `"HS256"` | JWT algorithm configuration. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Configured token expiration window. |
| `OPENAI_API_KEY` | Optional | OpenAI API key for live inference. |
| `OPENAI_BASE_URL` | `"https://api.openai.com/v1"` | OpenAI-compatible API base URL. |
| `LLM_DEFAULT_MODEL` | `"gpt-4o-mini"` | Default configured model. |
| `LLM_REQUEST_TIMEOUT_SECONDS` | `30.0` | LLM request timeout. |

### Frontend (`frontend/.env.local`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | Base URL for the FastAPI backend API. |

---

## Backend Startup

From the `backend` directory with the virtual environment activated:

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- **API Root:** http://localhost:8000/
- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

---

## Frontend Startup

From the `frontend` directory:

```powershell
npm run dev
```

- **Dashboard:** http://localhost:3000

---

## API Documentation & Endpoints

All API routes are prefixed with `/api/v1`, except the root endpoint.

### Health & Root

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Root service information. |
| `GET` | `/api/v1/health` | Application health, version, environment, and timestamp. |
| `GET` | `/api/v1/health/database` | MongoDB connectivity check. |

### Agents (`/api/v1/agents`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/agents` | Create an agent. |
| `GET` | `/api/v1/agents` | List agents. |
| `GET` | `/api/v1/agents/{agent_id}` | Retrieve an agent. |
| `PATCH` | `/api/v1/agents/{agent_id}` | Update an agent. |
| `DELETE` | `/api/v1/agents/{agent_id}` | Delete an agent. |

### Workflows (`/api/v1/workflows`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/workflows` | Create a workflow. |
| `GET` | `/api/v1/workflows` | List workflows. |
| `GET` | `/api/v1/workflows/{workflow_id}` | Retrieve a workflow. |
| `PATCH` | `/api/v1/workflows/{workflow_id}` | Update a workflow. |
| `DELETE` | `/api/v1/workflows/{workflow_id}` | Delete a workflow. |

### Executions (`/api/v1/executions`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/executions/run` | Execute a workflow using the execution engine and LangGraph. |
| `POST` | `/api/v1/executions` | Create an execution record. |
| `GET` | `/api/v1/executions` | List executions. |
| `GET` | `/api/v1/executions/{execution_id}` | Retrieve an execution. |
| `PATCH` | `/api/v1/executions/{execution_id}` | Update an execution record. |
| `DELETE` | `/api/v1/executions/{execution_id}` | Delete an execution record. |

### Monitoring (`/api/v1/monitoring`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/monitoring/overview` | System-wide monitoring overview. |
| `GET` | `/api/v1/monitoring/executions` | Aggregated execution metrics. |
| `GET` | `/api/v1/monitoring/executions/{execution_id}` | Detailed execution metrics. |
| `GET` | `/api/v1/monitoring/executions/{execution_id}/steps` | Step-level execution metrics. |
| `GET` | `/api/v1/monitoring/logs` | Paginated operational logs. |
| `GET` | `/api/v1/monitoring/failures` | Failure statistics. |
| `GET` | `/api/v1/monitoring/latency` | Latency statistics. |
| `GET` | `/api/v1/monitoring/usage` | Token usage statistics. |

### Evaluations (`/api/v1/evaluations`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/evaluations/datasets` | Create an evaluation dataset. |
| `GET` | `/api/v1/evaluations/datasets` | List evaluation datasets. |
| `GET` | `/api/v1/evaluations/datasets/{dataset_id}` | Retrieve a dataset. |
| `PUT` | `/api/v1/evaluations/datasets/{dataset_id}` | Update a dataset. |
| `DELETE` | `/api/v1/evaluations/datasets/{dataset_id}` | Delete a dataset. |
| `POST` | `/api/v1/evaluations/run` | Run an evaluation. |
| `GET` | `/api/v1/evaluations/metrics` | Aggregated evaluation metrics. |
| `GET` | `/api/v1/evaluations` | List evaluation runs. |
| `GET` | `/api/v1/evaluations/{evaluation_id}` | Retrieve an evaluation. |
| `GET` | `/api/v1/evaluations/{evaluation_id}/results` | Retrieve per-case evaluation results. |

---

## Testing

### Backend Tests (`unittest`)

The backend uses Python's built-in `unittest` framework.

The repository contains root-level test modules and a separate `tests/` directory. These commands discover the two separate test locations:

Run from `backend/`:

```powershell
# Root-level test modules
python -m unittest discover -s . -p "test_*.py"

# Tests inside backend/tests/
python -m unittest discover -s tests -p "test_*.py"
```

Mocked and deterministic tests can run without a live OpenAI API key or paid API usage. Live provider inference requires valid credentials.

### Frontend Checks

Run from `frontend/`:

```powershell
# TypeScript type checking
npx tsc --noEmit

# ESLint
npm run lint

# Production build
npm run build
```

---

## Current Limitations & Provider Requirements

- **OpenAI API Key:** Live LLM inference and LLM-as-a-judge evaluations requiring provider inference need a valid `OPENAI_API_KEY` in `backend/.env`.
- **No Paid API Required for Mocked Tests:** Mocked and deterministic tests can run without paid model usage.
- **Database Dependency:** Full CRUD persistence, monitoring aggregations, and evaluation storage require a reachable MongoDB instance.
- **Local Development:** The project is currently configured for local development. Production deployment has not been provisioned or verified.
- **Authentication:** JWT-related configuration and security dependencies exist, but route-level JWT authentication and RBAC enforcement are not yet implemented.

---

## Security Considerations

- **Never commit `.env` or `.env.local`:** Keep credentials and local configuration out of version control.
- **Secret Key:** Replace the default `SECRET_KEY` with a cryptographically random value before any non-local deployment.
- **CORS:** Restrict `CORS_ORIGINS` to trusted domains in production.
- **API Keys:** Store `OPENAI_API_KEY` only in server-side environment variables, never in `NEXT_PUBLIC_*` frontend variables.
- **Authentication Status:** PyJWT, Argon2-cffi, pwdlib, and JWT configuration are present, but their presence does not mean route-level authentication or RBAC is enforced. These remain future implementation work.

---

## Future Roadmap

- Implement JWT authentication middleware and role-based access control.
- Add multi-provider LLM support, including Anthropic, Google Gemini, and local Ollama/vLLM.
- Add streaming execution traces using WebSockets or Server-Sent Events.
- Add Docker Compose and CI/CD deployment configuration.
- Expand evaluation metrics and agent performance comparisons.
- Improve production deployment and operational controls.

---

## Contributing

Contributions and suggestions are welcome.

1. Fork the repository.
2. Create a feature branch:

   ```bash
   git checkout -b feature/your-feature
   ```

3. Keep backend changes covered by `unittest` cases.
4. Verify frontend changes with TypeScript checks and a production build.
5. Open a pull request with a clear description of the changes.

---

## License

License status is currently **unspecified** because no `LICENSE` file is present in the repository.

All rights remain with the repository owner until a license is added.

---

<div align="center">
  <sub>Built by <strong>Abyssal Intelligence</strong> — AgentOps Control Plane</sub>
</div>