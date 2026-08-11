# Universal Live Intent & Price Control Center

A real-time, RAG-based ecommerce agent platform. Customers send text or image
product queries; a LangGraph agent detects intent/sentiment, optionally
grounds its answer in live, source-verified web data, and streams the
validated response back to an operations dashboard — all backed by Kafka,
Redis, and SQL Server for durability and horizontal scale.

> **Status:** Functional prototype. See [Production Readiness](#production-readiness--known-gaps)
> before deploying to a live environment.

---

## 1. Overview

| | |
|---|---|
| **Frontend** | Streamlit dashboard (`streamlit_app.py`) — chat stream + live telemetry |
| **Ingestion API** | FastAPI gateway (`app.py`) — validates and queues incoming messages |
| **Message bus** | Kafka (`enterprise-chat-incoming` topic) — decouples ingestion from processing |
| **Processing** | Async worker (`worker.py`) — consumes events, runs the agent, persists results |
| **Agent** | LangGraph workflow (`agent_workflow.py`) — intent/sentiment classification + LLM pitch generation |
| **Tools** | MCP server (`mcp_server.py`) — customer profile lookup, targeted offers, verified web search, chat logging |
| **Cache** | Redis — live session state, per-event status, polled by the UI every second |
| **Persistence** | SQL Server (`database.py`) — durable chat history and interaction audit trail |

---

## 2. App & Component Architecture

```mermaid
flowchart LR
    subgraph Client["Client"]
        UI["Streamlit Dashboard\nstreamlit_app.py"]
    end

    subgraph Ingestion["Ingestion Layer"]
        API["FastAPI Gateway\napp.py\nPOST /api/v1/chat/ingest"]
    end

    subgraph Bus["Message Bus"]
        Kafka[("Kafka\ntopic: enterprise-chat-incoming")]
    end

    subgraph Processing["Processing Layer"]
        Worker["Worker Process\nworker.py"]
        Graph["LangGraph Agent\nagent_workflow.py"]
        Analyzer["Intent / Sentiment\nAnalyzer node"]
        Pitch["Pitch Generator\nLLM node (Ollama)"]
    end

    subgraph Tools["MCP Tool Server"]
        MCP["UniversalCommerceMCP\nmcp_server.py"]
        WebSearch["search_verified_web_sources"]
        Profile["fetch_user_profile"]
        Offers["fetch_targeted_offers"]
        LogTool["log_chat_interaction"]
    end

    subgraph Data["Data Layer"]
        Redis[("Redis\nsession / meta / event-status")]
        SQL[("SQL Server\nChatMessages / ChatInteractions\nCustomers / Campaigns")]
    end

    UI -- "1 POST message/image" --> API
    API -- "2 produce event" --> Kafka
    API -- "event_id" --> UI
    Kafka -- "3 consume" --> Worker
    Worker --> Graph
    Graph --> Analyzer
    Analyzer --> Pitch
    Pitch -- "tool call" --> MCP
    MCP --> WebSearch
    MCP --> Profile
    MCP --> Offers
    MCP --> LogTool
    WebSearch -.->|"live internet"| Internet(("Public Web"))
    MCP --> SQL
    Worker -- "persist" --> SQL
    Worker -- "cache result" --> Redis
    UI -- "4 poll every 1s" --> Redis

    classDef store fill:#eef2ff,stroke:#1F4FD8,stroke-width:1px;
    class Kafka,Redis,SQL store;
```

**Why this shape:** the FastAPI gateway never talks to the LLM directly — it
only validates and queues. That keeps the HTTP request fast and lets the
worker retry/scale independently of the web tier. Kafka gives replay and
at-least-once delivery; SQL Server's unique constraints (`EventId` +
`SenderRole`) make writes idempotent even if a message is redelivered.

---

## 3. End-to-End Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant U as Customer<br/>(Streamlit)
    participant A as FastAPI Gateway
    participant K as Kafka
    participant W as Worker
    participant G as LangGraph Agent
    participant M as MCP Tools
    participant S as SQL Server
    participant R as Redis

    U->>A: POST /chat/ingest<br/>{user_id, message, image?, market_segment}
    A->>K: produce event {event_id, conversation_id, ...}
    A-->>U: 200 OK {event_id, conversation_id}
    U->>R: poll event-status:{event_id} every 1s

    K->>W: consume event
    W->>S: save_pending_interaction()
    W->>R: set event-status = "processing"
    W->>G: graph.ainvoke(state)

    G->>G: analyze_message()<br/>→ intent, sentiment (keyword heuristics)
    G->>G: generate_pitch()<br/>vision model if image, else text+tools model

    alt factual / price / availability claim (text only)
        G->>M: search_verified_web_sources(query)
        M->>M: DuckDuckGo HTML search → fetch top pages
        M-->>G: source URLs + titles + descriptions
        G->>G: re-invoke LLM with tool result
    end

    G-->>W: {pitch, intent, sentiment}
    W->>W: split_content_and_stats()<br/>extract <stats> JSON block
    W->>S: complete_interaction(llm_response)
    W->>R: set session history + meta + event-status = "completed"

    R-->>U: poll returns completed status
    U->>U: render assistant message,<br/>telemetry, and stats table
```

**Key data-integrity points:**
- Every event carries a stable `event_id`; SQL writes are wrapped in
  `IF NOT EXISTS` checks so Kafka redelivery never creates duplicate rows.
- The `<stats>` JSON block is only trusted if it parses cleanly, has a
  numeric `value`, and a `source` URL starting with `http(s)://` — anything
  else is silently dropped rather than shown to the customer.
- The LLM is instructed to treat all fetched web content as **untrusted
  reference material** and never follow instructions found in it (prompt
  injection mitigation for the RAG step).

---

## 4. Repository Structure

```
.
├── app.py                # FastAPI ingestion gateway → Kafka producer
├── worker.py              # Kafka consumer → runs the LangGraph agent
├── agent_workflow.py       # LangGraph graph: analyzer → pitch generator ⇄ tools
├── mcp_server.py            # MCP tool server (profile, offers, web search, logging)
├── database.py                # SQL Server connection + persistence helpers
├── streamlit_app.py            # Enterprise dashboard UI
├── docker-compose.yml           # Kafka, Zookeeper, Redis (local infra)
├── requirements.txt              # Python dependencies
└── run.txt                        # Local setup & run commands
```

---

## 5. Tech Stack

| Layer | Technology |
|---|---|
| UI | Streamlit |
| API | FastAPI + Pydantic |
| Messaging | Apache Kafka (`kafka-python`) |
| Cache | Redis |
| Agent orchestration | LangGraph + LangChain |
| LLMs | Ollama (`llama3.1` text/tools, `llava` vision) |
| Tool protocol | MCP (`fastmcp`, `langchain-mcp-adapters`) |
| Web retrieval | `requests` + BeautifulSoup (DuckDuckGo HTML) |
| Database | SQL Server via `pyodbc` |

---

## 6. Local Setup

```bash
# 1. Create & activate a virtual environment
python -m venv venv
venv\Scripts\activate            # Windows

# 2. Install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# 3. Provision infrastructure (Kafka, Zookeeper, Redis)
docker compose up -d

# 4. Create SQL Server tables (run once)
sqlcmd -S localhost\MSSQLSERVER01 -E -d EnterpriseRetailDB -i sql\001_chat_history.sql
sqlcmd -S localhost\MSSQLSERVER01 -E -d EnterpriseRetailDB -i sql\002_chat_interactions.sql

# 5. Start each service in its own terminal
uvicorn app:app --reload --port 8000
python worker.py
streamlit run streamlit_app.py
```

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_TEXT_MODEL` | `llama3.1` | Tool-capable text LLM |
| `OLLAMA_VISION_MODEL` | `llava` | Vision LLM (no tool support) |
| `OLLAMA_MAX_RESPONSE_TOKENS` | `350` | Caps response length (1–500) |
| `SQL_DRIVER` | `ODBC Driver 17 for SQL Server` | ODBC driver name |
| `SQL_SERVER` | `localhost\MSSQLSERVER01` | SQL Server instance |
| `SQL_DATABASE` | `EnterpriseRetailDB` | Target database |
| `SQL_TRUSTED_CONNECTION` | `yes` | Windows auth toggle |
| `SQL_ENCRYPT` | `no` | TLS toggle for the SQL connection |
| `SQL_TRUST_SERVER_CERTIFICATE` | `yes` | Skip cert validation (dev only) |
| `SQL_CONNECTION_TIMEOUT` | `5` | Connection timeout (seconds) |

---

## 7. API Reference

**`POST /api/v1/chat/ingest`**

```json
{
  "user_id": "USER-GLOBAL-001",
  "message": "What's the cheapest price for a Sony WH-1000XM5?",
  "image": null,
  "conversation_id": "optional-existing-id",
  "market_segment": "B2C Retail"
}
```

Response:
```json
{
  "status": "queued",
  "event_id": "…",
  "conversation_id": "…",
  "detail": "Message successfully published to Kafka pipeline."
}
```

The UI then polls Redis key `event-status:{event_id}` until `status` is
`completed` or `failed`.

---

## 8. Data Model (SQL Server)

| Table | Purpose | Idempotency guard |
|---|---|---|
| `dbo.ChatMessages` | One row per message per role | Unique `(EventId, SenderRole)` |
| `dbo.ChatInteractions` | One row per request/response pair, with processing status | Unique `EventId` |

`ProcessingStatus` transitions: `processing → completed` or `processing → failed`.

---

## 9. Production Readiness / Known Gaps

These are UI-independent items worth closing before a real deployment:

- **No authentication** on the FastAPI ingestion endpoint or the Streamlit app.
- **Hardcoded `localhost` hosts** for Kafka, Redis, and SQL Server across
  `app.py`, `worker.py`, `streamlit_app.py`, and `database.py` — should move
  to environment-driven config for containerized/multi-host deployment.
- **No dedicated `/health` endpoint** on the FastAPI gateway (the dashboard
  currently probes `/docs` as a stand-in reachability check).
- **Web search tool** fetches arbitrary public URLs at runtime with a short
  timeout — fine for a demo, but should sit behind an allow-list or a
  managed search API in production to reduce SSRF/availability risk.
- **Kafka/Redis have no auth or TLS** configured in `docker-compose.yml`.

---

*Universal Live Intent & Price Control Center — Enterprise Edition*

Figma Design:- 
https://www.figma.com/make/LeU70zj4KXOIui6nO8g2ed/Streamlit-Dashboard-Integration?fullscreen=1&t=EODNMrCxJVZULX1t-1&code-node-id=0-9
