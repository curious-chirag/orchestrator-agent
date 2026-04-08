# OrchestrAI — Multi-Agent Productivity System

A multi-agent AI system built with **Google ADK** and **Gemini** that manages tasks, schedules, and notes through a single conversational interface. A primary orchestrator routes requests to three specialist sub-agents, which communicate with a persistent SQLite database exclusively via the **Model Context Protocol (MCP)**. Hosted on **Cloud Run** as an **A2A-compatible HTTP endpoint**.

---

## Architecture

```
User ──► orchestrator_agent (root_agent)
              │
    ┌─────────┼─────────┐
    ▼         ▼         ▼
task_agent  calendar_agent  notes_agent
    │         │         │
    └────┬────┘         │          (MCP Client — agent.py)
         │              │
         ▼              ▼
      MCP Protocol (stdio)
         │
         ▼
      server.py  ──►  orchestrator.db (SQLite)
                         (MCP Server)
```

### How it works

- **`agent.py`** — the ADK entry point. Defines the orchestrator and all three sub-agents. Each sub-agent connects to `server.py` as an MCP client via `MCPToolset`.
- **`server.py`** — a FastMCP server. Owns the SQLite database and exposes all CRUD operations as typed MCP tools. Spawned automatically by ADK as a subprocess.
- Agents **never** touch the database directly — all data access goes through the MCP protocol.

---

## Hackathon Requirements Checklist

| Requirement | Implementation |
|---|---|
| Primary agent coordinating sub-agents | `orchestrator_agent` routes to `task_agent`, `calendar_agent`, `notes_agent` |
| Structured database storage | SQLite via `server.py` with 3 normalized tables |
| MCP tool integration | All DB tools exposed via FastMCP; agents connect via `MCPToolset` |
| Multi-step workflows | Orchestrator calls multiple sub-agents in sequence and merges responses |
| API deployment | Google Cloud Run with A2A-compatible endpoint |

---

## Project Structure

```
orchestrator-agent/
├── agent.py          # ADK entry point — orchestrator + sub-agents (MCP clients)
├── server.py         # FastMCP server — SQLite tools exposed via MCP
├── agent.json        # A2A Agent Card (capabilities + endpoint metadata)
├── requirements.txt  # All Python dependencies
├── .env.example      # Environment variable template
└── README.md
```

> `orchestrator.db` is auto-generated on first run. Do not commit it.

---

## Sub-Agent Routing

| Sub-agent | Handles | MCP Tools |
|---|---|---|
| `task_agent` | Tasks, to-dos, deadlines | `create_task`, `list_tasks`, `complete_task`, `update_task`, `delete_task` |
| `calendar_agent` | Events, meetings, reminders | `create_event`, `list_events`, `reschedule_event`, `delete_event` |
| `notes_agent` | Notes, knowledge, summaries | `save_note`, `list_notes`, `summarize_notes`, `delete_note` |

---

## Setup

### Prerequisites

- Python 3.11+
- A Google Cloud project with **Vertex AI API** and **Cloud Run API** enabled
- `gcloud` CLI installed and authenticated

### Step 1 — Install dependencies

```bash
pip install -r requirements.txt
```

### Step 2 — Configure environment

```bash
cp .env.example .env
```

Edit `.env` and fill in your Vertex AI values:

```env
GOOGLE_GENAI_USE_VERTEXAI=TRUE
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
GOOGLE_CLOUD_LOCATION=us-central1
```

### Step 3 — Run locally with ADK Dev UI

ADK automatically spawns `server.py` as an MCP subprocess when `agent.py` loads. You only need to start the agent:

```bash
adk web
```

Open [http://localhost:8000](http://localhost:8000), select **orchestrator_agent**, and try:

```
Add a task to review the Q2 report by Friday
Schedule a team meeting tomorrow at 3pm for 1 hour
Note: the project budget has been approved at $50,000
What tasks do I have pending and do I have any meetings tomorrow?
Summarize my notes about budget
```

Expected routing:
```
"Add a task..."          → task_agent     → MCP → SQLite INSERT
"Schedule a meeting..."  → calendar_agent → MCP → SQLite INSERT
"Note: budget..."        → notes_agent    → MCP → SQLite INSERT
"Tasks and meetings..."  → task_agent + calendar_agent → merged response
```

---

## Deploy to Cloud Run

```bash
adk deploy cloud_run \
    --project your-gcp-project-id \
    --region us-central1 \
    --service_name orchestrator-agent \
    --a2a \
    orchestrator_agent
```

When prompted to allow unauthenticated access, enter `Y` for testing purposes. Deployment takes ~5–10 minutes.

> **Note:** SQLite is file-based and will reset if the Cloud Run container restarts. For production, replace the SQLite connection in `server.py` with **Cloud SQL (PostgreSQL)**.

### After deployment — update agent.json

Replace the placeholder URL in `agent.json`:

```json
"url": "https://orchestrator-agent-YOUR_PROJECT_NUMBER.us-central1.run.app/a2a/orchestrator_agent"
```

---

## Calling the Deployed Endpoint

```bash
curl -X POST \
  https://orchestrator-agent-YOUR_PROJECT_NUMBER.us-central1.run.app \
  -H "Content-Type: application/json" \
  -d '{
    "message": {
      "role": "user",
      "parts": [{ "text": "Add a task: prepare the deployment checklist" }]
    }
  }'
```

---

## A2A Agent Card

The agent exposes its capabilities at:

```
GET /a2a/orchestrator_agent/.well-known/agent.json
```

This allows other ADK agents to call this system as a remote sub-agent:

```python
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent

productivity_agent = RemoteA2aAgent(
    name="productivity_agent",
    agent_card_url="https://orchestrator-agent-YOUR_PROJECT_NUMBER.us-central1.run.app/a2a/orchestrator_agent/.well-known/agent.json",
)
```

---

## Built With

- [Google Agent Development Kit (ADK)](https://google.github.io/adk-docs/)
- Gemini 2.5 Flash via Vertex AI
- [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) — FastMCP
- Agent2Agent (A2A) Protocol
- Google Cloud Run
