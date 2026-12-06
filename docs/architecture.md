# Architecture and operating model

```mermaid
flowchart TD
    B[Next.js App Router build] --> S[Static HTML / CSS / JS packaged with Python]
    S --> UI[Local Next.js web interface]
    UI --> API[FastAPI /api routes]
    CLI[CLI] --> SERVICE[Shared WorkspaceService]
    API --> SERVICE
    SERVICE --> I
    I[Upload or approved watch folder] --> Q[SQLite document queue]
    Q --> E[Extraction agent]
    E --> D[Docling process / PDF text / structured JSON]
    D --> X[Typed extraction and source verification]
    X -->|invalid evidence| W[Wait for correction]
    W --> X
    X --> M[Matching agent + trained candidates]
    M --> V[Deterministic reconciliation]
    V -->|differences| A[Investigation agent + bounded read-only search]
    V -->|no differences| H[Human review]
    A --> C[Citation verifier]
    C --> R[Independent review agent]
    R --> H
    H -->|approval| O[Approved report or unsent email export]
    N[New evidence / correction / accepted match] --> V
    N --> Z[Invalidate old approvals]
```

## Boundaries

- Next.js App Router builds the TypeScript interface as a static export. The root layout owns metadata and global styles; a client component owns interactive workspace state and browser-only API/event access. Build-time rendering never reads a private workspace. FastAPI serves the exported assets and local APIs on one origin; packaged operation does not require a Next.js server. Synchronous database and model work stays off the asyncio event loop; OCR and native model execution are isolated in processes. The worker thread serializes agent workflows. One shared inference service limits simultaneous model residency.

## Web build and development

`npm --prefix web run build` runs `next build` and copies the completed `web/out/` export into `invoice_workspace/static/`. The copy step replaces the previous frontend only after export succeeds. Python wheels include these assets; generated exports, Next.js caches and Node dependencies are ignored by Git and excluded from source archives.

For hot reload, set `INVOICE_DEV_ORIGIN=http://127.0.0.1:3000` when launching the backend, and run `npm --prefix web run dev` in a second terminal. The Next.js development server binds `127.0.0.1:3000` and proxies `/api` to `127.0.0.1:8420`. That exact origin is accepted by the backend only when explicitly enabled; other cross-origin and cross-site requests remain rejected. No CORS is enabled. Unset the variable for ordinary packaged use. The production export contains no proxy or server-side API routes. CLI wrappers disable Next.js build/development telemetry. System fonts avoid build-time font downloads.
- SQLite `workspace.sqlite3` stores documents, original hashes, jobs, case revisions, match labels, explicit mappings, drafts, and the audit history. Originals are immutable blobs named by generated IDs under `originals/`. Filenames never become paths.
- LangGraph `checkpoints.sqlite3` stores typed extraction and case graph checkpoints. Each case uses an invoice ID plus an evidence/configuration/matcher fingerprint. `interrupt()` creates a persistent human approval pause. A new evidence revision starts a new graph while retaining the old trace.
- Docling's complete export and extracted page text are stored under `artifacts/`. Human corrections retain before/after values in the event history. Generated text never overwrites originals.
- Currency and amount comparisons use Python `Decimal`. LLM roles cannot alter verified totals, approve reports, send email, issue payment, or access arbitrary tools. Their only investigation tool is bounded document search over the already loaded workspace records.

## Durable state

Document jobs: `queued → running → complete`, or `waiting` for missing/invalid extraction, `cancelled` by the reviewer, or `superseded` by correction. Startup requeues interrupted jobs. Errors considered transient retry at most three attempts; schema/evidence failures wait for input. Explicit retry creates a new extraction checkpoint identity.

Case jobs: `queued → running → awaiting_approval`, with at most three automatic attempts before `failed`. The UI exposes failures and retry. An accepted source mapping or new document changes the fingerprint, clears old approval, and queues a fresh analysis. Resuming a LangGraph checkpoint after a crash is idempotent for stored document/case results; event logs may include repeated attempts.

Evidence-changing mutations use the store lock for a coherent case refresh. Long inference does not hold that lock. Before committing model results, the worker rechecks both job state and fingerprint, so a cancellation or concurrent correction cannot publish superseded analysis. Report approval requires the exact current case revision. Model and graph access are serialized by a separate lock, acquired before the store lock during approval.

## Budgets and cancellation

Defaults: 5 generation calls per workflow attempt, 2,048 generated tokens per call, 48,000 serialized prompt characters, 90 seconds per inference, 300 seconds per job, one investigation search, 20 MB per document, 100 PDF pages. OCR has an isolated process deadline. The entire retry budget is bounded by three attempts; explicit user retry is a fresh run. These are configuration limits, not guarantees that every model fits an 8GB machine.

MLX uses a long-lived spawned process and offline model loading. Cancellation/deadline kills the model process; the next call loads it afresh. llama.cpp runs as a separately managed local service; the app stops consuming a cancelled stream, while resource release depends on that server's implementation. FastAPI remains responsive during inference, and server-sent events expose workflow/token progress. Token events report progress counts, not unverified claims.

## Matching and evaluation

The trainable pair classifier proposes matches. Reviewers accept/reject and create labels. Explicit mappings are applied as a reconciliation view, preserving original SKUs. Corrections delete potentially stale line-index mappings and cause re-verification. Supplier-held-out training fits vectorizers only on training rows. Artifacts include a dataset hash and feature version. Scores are uncalibrated, so they are not displayed as probability of correctness.

`rules`, `single_agent`, and `multi_agent` modes use the same deterministic financial checks. The separate review role can critique explanations, but it cannot establish their truth by agreement. Human adjudication and representative gold datasets must measure whether extra roles help. Benchmarks record dependencies, model configuration, latency, errors, and process/child high-water memory.

## Local access and data

The server binds loopback, accepts local hostnames, rejects cross-origin/browser cross-site requests, does not enable CORS, and restricts model URLs to loopback. It does not implement accounts or network deployment. It is intended for one trusted local OS user and one server per workspace. Local data is not encrypted by this application. Use OS disk permissions/encryption appropriate to your environment. No telemetry or LangSmith tracing is enabled by application code.

No external message or financial-change tool exists. Exported clarification files contain `X-Unsent: 1`; exporting does not send. Report approval means a human reviewed the report, including unresolved findings, and never means approval to pay.

## Remaining validation

Live Docling, MLX and local voice have native smoke results in `benchmarks/results`; see the implementation audit for their scope and observed failures. Representative supplier/layout accuracy, additional native GGUF/provider combinations and broad hardware validation remain separate from implementation completion. Synthetic smoke results do not establish production accuracy.

## Expanded operational contract

Versioned SQL files under `invoice_workspace/migrations/` upgrade the schema transactionally. A schema-version table records applied migrations. Workspace ownership is an OS-held exclusive lock with a persisted worker heartbeat; only its holder performs recovery. Read-only CLI commands do not reset running jobs. Both web and batch paths call `WorkspaceService` and the same engine functions.

Public workflow states are stored separately from implementation queue states. Case revisions preserve the exact reconciliation policy. Units and supplier IDs are explicit; no conversion is guessed. Line taxes use Decimal with currency minor-unit rounding. Repeated deliveries, multiple orders/invoices, ambiguous/missing identities, and duplicate submissions remain reviewable. A human finding disposition preserves the deterministic failure and original category.

Model-driven coordinates and confidence are discarded. Evidence boxes come only from Docling provenance; unavailable coordinates remain null. Full Docling exports and page-level confidence reports are retained. Original text, normalized fields and raw field values are stored separately. Successful, uncertain and corrected extractions are versioned. Byte-identical imports reuse the immutable blob and create an observable duplicate event.

CPU-heavy pair featurization and ranking run in a bounded worker process. The optional low-memory mode unloads the resident MLX process before OCR, then shares the reloaded model across the downstream logical roles. Context, generation, wall-time, search count and candidate-pair budgets are explicit. Cancelling a task differs from a superseding correction or chat interruption.

Retention previews protect unreviewed evidence. Purges remove associated extraction/history copies and graph checkpoints, preserve model/unmanaged files, and make no secure-erasure guarantee. Setup diagnostics expose unknown model download/license/resource information honestly and show measured configurations separately.
