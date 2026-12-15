# Cortex

A personal study and research agent. You give it your Obsidian notes and the papers and documents you upload, and you ask it questions. It answers from those sources first, falls back to the web, cites where each claim came from, and asks before it does anything with side effects. It can also make flashcards from your material and review them with spaced repetition.

## What it does

- **Retrieval over your own material.** Obsidian notes (kept in sync by a file watcher) and uploaded PDF, DOCX, TXT and Markdown files, chunked, embedded and stored in Weaviate. Hybrid search, always filtered to the signed-in user.
- **Agent with tools.** A LangGraph agent with `search_documents`, `web_search`, `read_note`, `write_note`, `list_notes`, `remember`, `forget` and `make_flashcards`. Chats are checkpointed in Postgres.
- **Human in the loop.** In "Ask first" mode, sensitive tools (writing notes, web search) pause until you approve. "Read only" mode blocks note writes.
- **Guardrails.** Input checks (secrets, length, moderation), output checks (system prompt leak, secrets), untrusted-content tagging against prompt injection, and an eval suite for all of it.
- **Long-term memory.** Short facts about you that every new chat starts with. The agent saves them; you can edit them in the UI.
- **Flashcards.** Ask for cards on a topic. They are saved as decks and scheduled with FSRS; you review them in the Cards tab.
- **Accounts.** Register and sign in; a short-lived access token and a rotating refresh token in HttpOnly cookies, with revocation kept in Redis.
- **One run per chat.** A Redis lock stops two requests from writing to the same chat at once.
- **Clickable sources.** Uploaded files open through a short-lived presigned S3 link; vault notes open in Obsidian.

## Architecture

### The system

```mermaid
flowchart LR
    UI["React UI"] -->|"/api, cookies"| API["FastAPI"]
    API --> PG[("Postgres")]
    API --> RD[("Redis")]
    API --> WV[("Weaviate")]
    API --> S3[("S3 / LocalStack")]
    API --> EXT["OpenAI and Tavily"]
    S3 -->|"object created"| SQS[["SQS queue"]]
    SQS --> W["Worker"]
    W --> S3
    W --> WV
    W --> PG
    VAULT["Obsidian vault"] --> WATCH["Watcher"] --> WV
```

| Store | Holds |
|---|---|
| Postgres | users, chats and messages, the agent's checkpoints, document records, memories, flashcard decks and cards |
| Redis | refresh tokens, revoked sessions, sign-in attempt counters, per-chat locks |
| Weaviate | the text chunks and their embeddings, each tagged with its `user_id` |
| S3 (LocalStack in development) | the uploaded files |

### One question through the agent

```mermaid
flowchart TD
    IN["User message"] --> G{"Input guardrail"}
    G -->|"blocked"| REF["Refusal"]
    G -->|"ok"| C["compact: trim long history"]
    C --> A["agent: model call and output check"]
    A --> D{"Tool calls?"}
    D -->|"no"| OUT["Answer"]
    D -->|"yes"| P{"Mode and tool"}
    P -->|"needs approval"| H["Pause for the user"]
    H -->|"approved"| T["Run the tools"]
    H -->|"declined"| A
    P -->|"allowed"| T
    P -->|"denied in read only"| A
    T --> A
```

The graph is `compact`, `agent`, `approve`, `tools`. The system prompt and the memory block are rebuilt on every model call and are never saved; only the messages are checkpointed.

### A chat request and its lock

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Redis
    participant Run as Run thread
    UI->>API: POST /chat
    API->>Redis: SET lock:thread NX EX 90
    alt chat is busy
        API-->>UI: 409 busy
    else free
        API->>Run: start the run
        API-->>UI: stream events
        Run->>Redis: extend the lock every 30 s
        Run->>Redis: release when the run ends
    end
```

The run lives in its own thread, so closing the tab does not free the lock early: the run finishes, saves its answer, then releases.

### Getting documents in

```mermaid
flowchart LR
    subgraph Upload["Upload path"]
        U["UI"] -->|"1. ask to upload"| A["API"]
        A -->|"row: pending_upload"| PG[("Postgres")]
        A -->|"presigned form"| U
        U -->|"2. file"| S3[("S3")]
        S3 -->|"event"| Q[["SQS"]]
        Q --> W["Worker"]
        W -->|"download"| S3
        W -->|"parse, chunk, embed"| WV[("Weaviate")]
        W -->|"ready or failed"| PG
    end
    subgraph Vault["Vault path"]
        V["Obsidian vault"] -->|"change, wait 2 s"| WA["Watcher"]
        WA -->|"re-chunk and embed, or drop the chunks"| WV2[("Weaviate")]
    end
```

The browser sends the file straight to S3, so the API never handles the bytes. The worker retries a failed file up to three times, then the message goes to a dead-letter queue; a file it can never read (corrupt PDF) fails at once.

## Running it

### Everything in Docker

```
cp .env.example .env        # then fill it in, see "Settings" below
docker compose up -d        # postgres, redis, weaviate, localstack, backend, worker, web
```

The UI is on http://localhost:3000 and the API on http://127.0.0.1:8000. Set `VAULT_HOST_DIR` in `.env` to your Obsidian folder so the containers can read it.

### Development (services in Docker, code on your machine)

```
docker compose up -d postgres redis weaviate localstack
uv sync
uv run python -m cortex.api            # the API, port 8000
uv run python -m cortex.worker         # processes uploads
uv run python -m cortex.utils.watcher  # keeps the vault indexed
cd web && npm install && npm run dev   # the UI, port 5173
```

The tables are created at startup (`schema.sql`, under a Postgres advisory lock so processes starting together do not race).

LocalStack loses its S3 buckets and queues when its container is recreated (persistence is a paid feature). The API recreates the bucket and queue at startup; files uploaded before are gone, and their records stay.

### Settings

Everything is read from `.env` (see `src/cortex/settings.py`). Required: `OPENAI_API_KEY`, `TAVILY_API_KEY`, `LOCALSTACK_API_KEY`, `POSTGRES_DB_URI`, `JWT_SECRET` (a long random string: `python -c "import secrets; print(secrets.token_hex(32))"`). Useful ones: `VAULT_DIR`, `VAULT_NAME`, `VAULT_OWNER_EMAIL` (the one account that can use the vault), `ALLOW_REGISTRATION`, `COOKIE_SECURE` (true behind HTTPS).

If you used the app before accounts existed, register an account and run `uv run python -m cortex.adopt you@example.com` to move the old data to it.

## Tests, evals and CI

```
uv run pytest tests/                                   # needs postgres, redis and weaviate running
uv run python evals/ingest.py --suite poison           # build the eval collection
uv run python evals/run.py --suite poison              # adversarial and behaviour cases, scored by code
```

- **Tests** cover sign-in and session revocation, the chat lock, per-user isolation and flashcards. They never call OpenAI.
- **Evals** run the real agent. The `poison` suite (15 cases) covers prompt injection through documents, system prompt leaks, secrets in input, routing, memory and flashcards. The `corpus` suite scores retrieval and answers against a reference set. Both write to a separate Weaviate collection and a throwaway vault, never your real ones.
- **CI** (`.github/workflows`): every push and pull request runs the tests, the frontend build and the Docker builds. The evals run only when started by hand, because they cost money. See `.github/workflows/README.md`.

## Layout

```
src/cortex/        the app: api.py, auth.py, agent_lg.py, tools/, ingestion/, worker.py, flashcards.py, memory.py, ...
src/cortex/schema.sql   every table the app owns
web/               React, Vite and Tailwind UI
tests/             integration tests
evals/             eval scripts, cases and poisoned documents
docs/              older hand-drawn diagrams (superseded by the ones above)
```

## Roadmap

Done: web search, tools, the LangGraph agent, guardrails and prompt-injection defence, evals, S3 and SQS ingestion, long-term memory, per-chat Redis locks, accounts, flashcards, Docker, CI.

Still open:
1. Monitoring and observability beyond the one log line per request
2. Chunking strategies, and complex parsing (tables, slides, audio, images)
3. Query rewriting for retrieval, if the evals show it helps
4. Deployment (CD), TLS and production secrets
5. Cost handling per user
