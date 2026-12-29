# Development guide

Use synthetic, non-sensitive data only. Keep the service on localhost. Commands use the repository root and an activated Python 3.14 environment.

## Backend

Copy .env.example to .env. Replace sample credentials, choose available provider model IDs and verify database and Milvus settings. Use a new collection prefix when changing embedding dimensions. Use the default pypdf for text PDFs or install the full environment with uv sync --frozen for the optional Docling parser. Both feed the same page-based splitter. OCR is disabled.

    uv venv --python 3.14
    uv pip install -r requirements-text.txt

Activate .venv/bin/activate on Unix or .venv/Scripts/Activate.ps1 in PowerShell.

## Identity and local infrastructure

Use a fresh database. Set JWT_SECRET to a random value generated locally with python -c "import secrets; print(secrets.token_hex(32))". Fill DB_PASSWORD and MINIO_ROOT_PASSWORD separately. Keep .env private. Configure an available OpenRouter embedding ID before indexing.

    docker compose --env-file .env -f deploy/docker-compose.yml up -d postgres redis

Omit the last two service names to include Milvus, etcd, MinIO and Attu. Ports bind to loopback. If using an existing VM, keep its database and Milvus addresses in .env and run only missing services. The initialization SQL runs on first volume creation. Existing tutorial databases with chat_threads need the 03-roles.sql change after backup. Do not reuse a singular chat_thread database without migrating its rows. The remaining commerce tables are schema only. No sample credentials or customer records are seeded.

Register at POST /api/v1/auth/register with username, email and password. Login takes username and password. Use Authorization Bearer for /api/v1/users/me and all conversation operations. Passwords use Argon2. Access JWTs expire in 15 minutes. POST /api/v1/auth/refresh accepts refresh_token and rotates the seven-day token atomically. Logout removes the session and blacklists the current token. Redis loss invalidates sessions. Web tokens live only in memory.

The server reads roles from PostgreSQL. A database operator can assign admin to a trusted test account. Only admins may DELETE /api/v1/products/cache. Even admins cannot read another account's chats. The public catalogue cache expires after five minutes. Invalidation increments its generation. Chat uses a per-user fixed window starting at first use, default 10 requests per minute. Auth registration and login share 20 attempts per minute per client IP. Reverse proxies may share this bucket. A 429 includes Retry-After in seconds.

For integration tests use only disposable databases, set POLICYLENS_INTEGRATION=1 and configure DB_* and REDIS_URL as in the CI workflow. Tests insert users and invalidate catalogue entries. The default test command skips external services.

Start the API after initializing PostgreSQL, Redis and Milvus.

    python -m app.main

Visit http://127.0.0.1:8001/docs. You can skip catalogue import and use private uploads immediately after registration.

## Sample catalogue

Review these incomplete Sun Life samples and save both under data/kb with their original filenames. These are examples, never evidence of a particular customer's coverage.

- [Standard](https://www.sunlife.ca/content/dam/sunlife/regional/canada/documents/cxo/142002-142003-phi-standard-en-sample.pdf)
- [Standard with Semi-private Hospital and Dental](https://www.sunlife.ca/content/dam/sunlife/regional/canada/documents/cxo/142002-142003-phi-standard-sp-hospital-en-sample.pdf)


A database operator must first grant a test user the admin role. Set ADMIN_ID to that user's numeric ID. The importer publishes PDFs from data/kb as public documents for active products with a clause filename. Inspect the directory and catalogue first.

    python -m scripts.seed_canada
    python -m scripts.ingest_rag --admin-id "$ADMIN_ID"

## Upgrading the original catalogue

The service only queries the versioned collection ending in _documents. Existing versioned library content remains available. Old parent_chunks rows and the legacy vector collection are left untouched. Old vectors cannot establish the required page, version and authorization metadata. Republish original PDFs via the admin UI or importer. A changed file imported by digest can create a separate document. Use New version to replace a specific existing policy. Verify ready versions before retiring external legacy data.

## Web client

Keep the FastAPI server running on 127.0.0.1:8001. In a second terminal with Node 22 or 24:

    cd frontend
    npm ci
    npm run dev

Open http://localhost:5173. Vite proxies /api to FastAPI. Override VITE_BACKEND_HOST and VITE_BACKEND_PORT in frontend/.env.local if needed. The frontend Dockerfile builds a static Nginx image with BACKEND_HOST and BACKEND_PORT settings. Do not expose this demo publicly. Register and sign in. Reloading clears the in-memory tokens. The catalogue and chat require the backend. Select two sample cards to draft a comparison, then review and send. Open Policy library to analyze uploaded PDFs. Purchases and live claims are unavailable.

The web client adapts the supplied React tutorial's Markdown renderer, Vite proxy and Nginx configuration. Check redistribution rights before publishing.

## Policy library

For an existing Phase 3 database, apply deploy/postgres/init/04-documents.sql once with psql. A new Compose database runs all five files. Install the updated requirements and restart the backend. This feature needs one Milvus collection named after MILVUS_COLLECTION with the suffix _documents. No existing collection is overwritten.

1. Sign in and expand **Policy library**. Upload a synthetic text PDF (12 MiB, 1–150 nonempty pages). The library reads physical pages using the configured parser. OCR and password-protected documents are unsupported.
2. Admins can create or edit public products, then select **Publish** as the destination. All signed-in users can read public documents. Only the owner can access private documents, even when another user is an admin.
3. Select one to four ready documents, ask a question and inspect each side-by-side finding. Click a PDF page to open that specific version in a browser PDF viewer. Only the last question is used for follow-ups. Standalone library results are separate from saved chat history. Sending a chat message with selected documents uses the workflow below.
4. Choose **New version** to replace a document. Reindex creates a fresh build. A digest match reuses a ready version within the same account or public product. Metadata is reserved under PostgreSQL advisory locks. Only a completed build becomes searchable in a transaction. Failed and archived files can consume space until the whole document is deleted. Retry an interrupted upload after 15 minutes. Storage deletion across systems is not transactional.

POST /api/v1/library/analyze accepts document_ids, question and optional previous_question. The server authorizes every document before model calls. Each active build has its own server-generated filter, hybrid dense/BM25 retrieval, reciprocal rank fusion and reranking. EVIDENCE_BYTES caps UTF-8 excerpt bytes across documents, excluding prompt overhead. EVIDENCE_MIN_SCORE is an uncalibrated Cohere cutoff. On transient reranker failure the service labels results as degraded and requires lexical overlap. Exact quoted text must occur on the assigned page. This check does not establish that the summary follows from the quote. Verify the original.

Storage defaults to data/policies outside Git. For MinIO create a private bucket, set DOCUMENT_STORAGE=minio, MINIO_ENDPOINT, MINIO_BUCKET, MINIO_ACCESS_KEY, MINIO_SECRET_KEY and MINIO_SECURE. Keep a stable backend for already uploaded files. Use TLS outside local development. Do not upload personal data. Embedding, reranking and answer providers may receive policy text. Files are processed synchronously within the request. Use only trusted sample PDFs.

Library integration tests use real PostgreSQL, Redis, PDF parsing and local storage with deterministic doubles for Milvus and external AI providers. MinIO, live model quality and OCR are not covered.

## Supervised policy chat

For an existing Phase 4 database, apply `deploy/postgres/init/05-drafts.sql` once. Refresh the Python dependencies and rebuild the web client. The local MCP server runs as a Python subprocess over stdio.

1. Select up to four ready PDFs in the library. The selection also applies to the next chat message. Try “Compare the exclusions and list what I need for a claim.” Reopening a conversation clears the selection.
2. For a draft, select **Prepare a local claim draft for review** before sending. A draft requires cited evidence. Review it in the current thread or reopen the thread later. Save or discard before continuing. Saving only writes to PostgreSQL. No claim is submitted.
3. Chat history and checkpoints may retain excerpts after a source document changes. Use synthetic inputs. The provider checklist, status, quote and eligibility tools are simulations. They receive no policy text. Configured AI services may receive questions and excerpts.

The router handles simple turns. The supervisor selects a bounded task list, then one research step gathers authorized evidence. Comparison, claim and recommendation workers can run in parallel. Their reports merge by task name before a single final response. The planner receives recent user questions and an extractive digest of older goals. This limits model input without deleting the transcript.

The chat API accepts `document_ids` and `draft_requested`. An SSE `approval` event includes the draft body and action ID. Recover pending reviews with `GET /api/v1/chat/{thread_id}/approval`. Send `thread_id`, `action_id` and a boolean `approved` to `POST /api/v1/chat/resume`. List saved drafts via `GET /api/v1/chat/{thread_id}/drafts`. A Redis lock serializes chat and review per thread. PostgreSQL enforces unique action IDs.

Workflow tests use a deterministic model and retrieval fixtures. They check parallel result merging, cancellation, replay rejection, checkpoint recovery with a rebuilt graph and local MCP discovery. They do not measure live model quality.

## Observability and reliability

For optional LangSmith metadata traces set `POLICYLENS_TRACING=true`, `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT`. Keep automatic tracing off. HTTP responses include an X-Request-ID. The exporter records linked operation timings, generic failures, status codes and available chat token counts. It omits document contents, prompts, exception details and user IDs. Token counts depend on provider metadata. Costs are not inferred.

Read-only calls have bounded retries with jitter. Long Retry-After responses skip an immediate retry. A transient rewrite failure uses the original question. Degraded retrieval still requires verified quotations. The document screen blocks selected instruction patterns and can miss paraphrases or reject legitimate text. Backend authorization and per-role tool restrictions remain mandatory.
