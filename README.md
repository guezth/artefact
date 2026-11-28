# Empório da Música — Customer Service Agent

**Repository:** https://github.com/guezth/artefact

A prototype customer service agent in **Python** for the fictional store *Empório da Música*
(Campo Grande/MS, Brazil). The agent assumes the store's persona, answers based on real data
(catalog, stock, orders, promotions) and the policy manual, and knows **when to query data**
(price/stock/status) versus **policies** (returns, shipping, payment, business hours).

## Architecture

The agent is **hybrid: function calling (ReAct) + RAG**, in a single loop:

1. The LLM (`kimi-k2.5:cloud`) decides which tool(s) to call;
2. We run the tool and return its result;
3. Repeat until the model produces the final answer.

There are two kinds of tools:

- **Structured data** — deterministic queries over the CSVs via `pandas` (`search_products`,
  `get_product_price`, `check_stock`, `get_order_status`, `get_active_promotions`). Price/stock
  data **never** comes straight from the model: this avoids hallucination and satisfies the
  explicit manual rule (*"never report price/stock without querying the system"*).
- **Policies** — RAG over the manual PDF (`search_policies`), using `embeddinggemma` embeddings
  (dim 768) + cosine similarity in `numpy` (no external vector DB).

**Why this split?** Tabular data (price, stock, orders) calls for deterministic, exact queries;
the manual is unstructured text, where semantic search makes more sense. A single model decides
the routing, which simplifies the flow (no explicit orchestrator).

### Flow

```
user ─► /chat ─► ReAct loop ─► LLM (tool_calls?) ─► run tool ─► LLM ─► answer
                        ▲                                │
                        └────────────────────────────────┘
```

## Project structure

```
README.md
requirements.txt
.env.example            # OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_EMBED_MODEL
Dockerfile              # API image
Dockerfile.nginx        # nginx image (reverse proxy)
docker-compose.yml      # API (port 8000) + nginx UI (port 8080)
nginx.conf              # UI -> API proxy
portainer-stack.yml     # deploy stack for Portainer
data/                   # CSVs + politicas_da_loja.pdf
app/
  config.py             # env reading
  llm.py                # Ollama HTTP client (chat + embeddings)
  data_loader.py        # CSVs -> DataFrames (pandas)
  rag.py                # PDF parsing (pymupdf), chunk by section, embed, retrieve
  tools.py              # tool definitions + implementations
  agent.py              # function calling (ReAct) loop
  prompts.py            # system prompt / persona
  guardrails.py         # PII redaction + prompt injection detection
  observability.py      # Langfuse traces/spans (opt-in)
  main.py               # FastAPI (/chat, /health) + serves the UI
static/index.html       # chat UI (vanilla HTML/CSS/JS)
examples/               # 5 example conversations
eval/eval_agent.py      # evaluation harness (6 scenarios with assertions)
tests/test_unit.py      # deterministic unit tests (no LLM)
```

## Tools (function calling)

| Tool | Description |
|---|---|
| `search_products(query, max_price, category, in_stock_only)` | catalog search |
| `get_product_price(product_name)` | price (with active promotion, if any) |
| `check_stock(product_name)` | qualitative availability + status (available/out of stock/discontinued/coming soon) |
| `get_order_status(order_id, email)` | status, tracking, items, estimated delivery (requires email to confirm identity) |
| `get_active_promotions()` | active promotions (`is_active == 1`) |
| `search_policies(query)` | RAG over the manual (returns, shipping, payment, hours, address) |

## How to run

### Prerequisites

- Python 3.11+ and an accessible Ollama server (configured in `.env`).

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure (optional)

```bash
cp .env.example .env   # adjust OLLAMA_BASE_URL if needed
```

### 3. Start the API

```bash
uvicorn app.main:app --reload --port 8000
# or
python -m app.main
```

### 4. Open the chat

Go to `http://localhost:8000` in your browser.

### 5. Test with curl

```bash
curl -s http://localhost:8000/health

curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "What is the price of the Yamaha C40?", "session_id": "test"}'
```

## Configuration (environments)

The URLs differ between **local** and **production** and are set via environment variables
(in `.env`, git-ignored):

| Variable | Local (dev) | Production |
|---|---|---|
| `OLLAMA_BASE_URL` | your Ollama server (e.g. `http://localhost:11434` or a remote one) | the production Ollama |
| `API_BASE_URL` | empty (same-origin / localhost) | `https://artefact-api.t2o.com.br` |

> The real Ollama address never lives in the repository: `.env.example` only carries the
> `localhost` default, and each environment sets its own in the local `.env`.

## Docker (two ports: API + UI)

To run in Portainer (or `docker compose up`), `docker-compose.yml` starts two services:

- **`api`** — FastAPI on port **8000** (accessible directly via curl);
- **`web`** — nginx (reverse proxy) on port **8080**, forwarding everything to the `api`
  container — which serves the UI with the public API URL injected.

```bash
docker compose up -d --build
```

Then: UI at `http://localhost:8080` and API at `http://localhost:8000`.

> The containers reach the remote Ollama via `OLLAMA_BASE_URL` (there is no Ollama in the compose).

### Images and Portainer

To build the images (locally, no push):

```bash
docker compose build              # produces artefact-api:latest and artefact-web:latest
docker save artefact-api:latest artefact-web:latest -o dist/artefact-images.tar
```

In Portainer, use the `portainer-stack.yml` file (adjust `OLLAMA_BASE_URL`).

### Production URLs

- **UI (chat):** https://artefact.t2o.com.br
- **API:** https://artefact-api.t2o.com.br

The frontend calls the API through the public URL set in `API_BASE_URL` (in `.env`). In local
development this variable is empty (same-origin); in production, point it to
`https://artefact-api.t2o.com.br`.

## Observability (Langfuse)

The agent sends **traces** to [Langfuse](https://langfuse.com) — opt-in and non-blocking:
without credentials, tracing is disabled and service works normally; Langfuse network/SDK
failures are logged and never break an answer.

**What is captured** per conversation:

```
trace "chat" (agent, with session_id)
├── generation "llm"   — one per model attempt (kimi and/or gemma), with model,
│                         tokens (input/output) and output or error
└── tool "check_stock" / "get_product_price" / ... — arguments and result
```

**Configuration** (environment variables):

| Variable | Description |
|---|---|
| `LANGFUSE_PUBLIC_KEY` | project public key |
| `LANGFUSE_SECRET_KEY` | project secret key |
| `LANGFUSE_HOST` | optional — only for self-hosted (e.g. `http://localhost:3000`) |

Two ways to use it:

1. **Langfuse Cloud** — create a free project, generate the keys and set
   `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`.
2. **Self-hosted (Docker)** — `docker-compose.yml` ships a Langfuse + Postgres service behind
   the `observability` profile:

   ```bash
   docker compose --profile observability up -d
   ```

   Then go to `http://localhost:3000`, create the project keys and set
   `LANGFUSE_HOST=http://langfuse:3000` (internal network) on the `api` service.

## End-to-end verification

1. `pip install -r requirements.txt`
2. `uvicorn app.main:app --reload`
3. Open `http://localhost:8000` → chat HTML.
4. Check the 5 scenarios in `examples/` via `curl` — the called tools appear in the logs
   (`tool call -> ...`) and in the response's `tool_calls` field.
5. Run the evaluation harness: `python eval/eval_agent.py` (expect 6/6 scenarios PASS).

## Decisions and rationale

- **Model**: `kimi-k2.5:cloud` (default, configurable via `OLLAMA_MODEL`), with
  `gemma4:31b-cloud` as automatic fallback. Embeddings via `embeddinggemma:latest`.
  The primary model was chosen through a **comparative quality/cost test**: we ran the same
  challenge scenarios (price, stock, order status, return and out-of-scope) on
  `deepseek-v4-pro:cloud` and `kimi-k2.5:cloud`. Kimi won on quality — it called the tools more
  precisely, with less price/stock hallucination and better adherence to the persona tone —
  while keeping latency and cost equivalent (or lower) for the demo's volume. That made it the
  default, while `deepseek` remained the comparison reference. The `gemma4:31b-cloud` fallback
  covers outages of the primary model without interrupting service.
- **Timeout**: the agent has a `RESPONSE_TIMEOUT` time budget (default **20s**) to produce the
  answer. The chain tries kimi and, on failure, gemma, respecting the remaining time; a reserve
  (`FALLBACK_RESERVE`) guarantees time for the secondary model, and the deadline is also
  propagated to embedding generation (RAG). If the deadline passes (or both models fail), it
  returns a friendly message (*"I couldn't answer right now. Could you try again?"*).
- **Conversation language**: the agent **follows the customer's language** — if the conversation
  starts in Portuguese, it answers in Portuguese; if it starts in English (or another language),
  it follows that language. There is no forced translation: the rule lives in the system prompt,
  and Portuguese is the default when the language is unclear. The data (catalog, manual) stays in
  Portuguese, and retrieval (RAG + token search) is multilingual enough to match terms such as
  "guitar"→"guitarra" and "return policy"→manual sections.
- **History**: in memory per `session_id` (sliding window of 40 messages). Enough for the demo;
  disk/Redis persistence is a future improvement.
- **Data**: `price_brl` → float; `specs` (JSON string) → dict; name normalization (lowercase +
  diacritics removal) for search; product status distinction (`active`+stock>0, `active`+stock=0,
  `discontinued`, `coming_soon`) per policy 7.3 (out of stock/discontinued → suggest alternative).
- **RAG**: chunking by manual section (1–10), cosine retrieval with a minimum relevance
  threshold. Embeddings are pre-computed once at startup (`lru_cache`).
- **Observability**: Langfuse traces/spans (agent → LLM generation → tool), with model, tokens
  and latency per attempt. It is opt-in (no keys = disabled) and non-blocking — Langfuse failures
  never affect the service.
- **Guardrails (defense in depth)**: prompt-injection protection in two layers — (1) safety
  instructions in the system prompt (input treated as untrusted data) and (2) deterministic PII
  redaction on the output (`guardrails.redact_pii` removes customer emails and names, even if the
  model hallucinates). Sanitization is applied across the **whole flow** — answer, public
  `tool_calls`, logs and Langfuse spans (`guardrails.sanitize`). Suspicious input is flagged by a
  heuristic (`detect_injection`).
- **Anti-hallucination (grounding)**: before delivering the answer,
  `guardrails.validate_grounding` checks whether quoted prices came from a price tool. The
  comparison is **exact** (Decimal, no tolerance), uses only the tool *results* as evidence (not
  the arguments) and associates the price with the mentioned product. If a value is not grounded,
  the answer is discarded in favor of a fallback.
- **Minimal API exposure**: the `tool_calls` field (tool trace) is only returned with `DEBUG=1`;
  in production the response contains only the final text. The Ollama server address is not in the
  repository (default `localhost`; use the local `.env` for the real address).
- **Deterministic unit tests** (no LLM) in `tests/test_unit.py`, covering PII redaction,
  injection detection, grounding (exact comparison/association), product search and invalid
  arguments (`python -m unittest tests.test_unit -v`).
- **Memory strategy**: price/stock are dynamic data — the agent **always re-queries** the tool
  on each question (history is context, never a source of price). This avoids false negatives in
  grounding and keeps information up to date.
- **Evaluation**: harness in `eval/eval_agent.py` running 6 scenarios against the agent and
  checking observable properties (tool routing, no PII, no exact stock quantity, out-of-scope and
  injection refusal), with pass/fail output and exit code.

## Known limitations

- **PDF encoding**: the manual's font does not map accented characters correctly, so extraction
  produces `�` in accents. `rag.py` removes the `U+FFFD` and normalizes accents (NFC/NFKD)
  consistently **in chunks and queries**, preserving semantic retrieval; the raw text is never
  shown to the client (it only guides the LLM's answer).
- **Product search**: token-overlap heuristic (no inverted index/Levenshtein), adequate for the
  dataset size.
- **No streaming** of the response to the frontend (the UI waits for the full answer).

## What I would do with more time

- **Session management**: real customer authentication (login/JWT) tied to the session. Today the
  conversation is identified only by an ephemeral `session_id`; email is used only to validate
  identity for order lookups.
- **Memory**: persist the history in Redis/Postgres instead of in memory (currently lost on
  restart), with a configurable sliding window and optional conversation summarization.
- **Human escalation**: when the agent cannot resolve (timeout, uncertainty or an explicit
  request), hand off to a human agent via WhatsApp/phone (contacts already in the manual).
- **More tests**: expand unit-test coverage (guardrails, search, tools) and turn the `eval/`
  harness into an automated `pytest` suite, with coverage reporting.
- **GitHub quality gates**: CI with lint (ruff/mypy), unit tests and the evaluation harness on
  every PR, blocking merge on failure (branch protection).
- **Automated deploy**: a CI/CD pipeline with GitHub Actions to build the Docker image and deploy
  automatically across environments (staging → production) on every merge to `main`.

## Use of Claude Code in this project

The project was developed with Claude Code, in small steps followed and tested by the author, who
made the commits. The AI wrote most of the code and tests under the author's direction, who
defined the stack, the models, the rules and the order of work, and reviewed the result.
Design decisions (structured-data vs RAG split, model choice, normalization) were validated by a
human against the AI's suggestion before being locked in. Review was done, besides manual QA, by
other models such as GLM and Deepseek.
