# Detailed local setup and operations

Run all commands below from the repository root. Start with the [project overview](../README.md) for the shortest setup path.

An open-source workspace that brings invoices, purchase orders, and delivery records together, prepares an evidence-linked investigation, and leaves decisions with a person. Run `invoice` to open the local Next.js interface. Originals, extractions, model provenance, workflow checkpoints, corrections, and approvals stay in your workspace directory.

## Run it

Python 3.11+ is required. Building and testing the frontend from source uses Node 24+. Installation downloads packages; subsequent operation uses local files and local model services.

```sh
uv sync --locked --extra dev
source .venv/bin/activate
npm --prefix web ci
npm --prefix web run build
invoice
```

Open <http://127.0.0.1:8420>. Choose **Try an example** in an empty workspace. The example reproduces invoice INV-1042: **$5,000 billed, $4,000 supported by deliveries, two items without delivery records**. No simulated live model outputs are shown.

```sh
invoice --workspace /path/to/my-workspace
invoice --workspace /path/to/my-workspace --watch /path/to/approved-folder
invoice --no-browser --port 8421
```

`--workspace` selects the storage folder; `--watch` explicitly authorizes ingestion from a folder. Watching is nonrecursive, skips symlinks, waits for files to settle, persists file signatures, and deduplicates byte-identical imports. Keep the computer awake and the process running. Stop with Ctrl+C; queued work and LangGraph checkpoints survive restart. Run one server per workspace.

You can also enable or pause folder ingestion from **Local setup → Watch an approved folder**. Enter the local folder path and explicitly approve it. The selection persists across launches; pausing preserves imported evidence. Clearing managed workspace data pauses watching so the folder is not immediately imported again.

Without a model, structured JSON/CSV reconciliation, PDF text preservation, manual extraction/correction, and report/email review work. The interface's **Local setup** page shows the actual configuration. OCR and language-model analysis require the setup below.

## Configure the local processing pipeline

**Local setup → Configure local processing** lets you select the provider, local model/endpoint, OCR assets, trained matcher, optional voice models, workflow mode, and processing budgets. Configuration is saved locally and applied without restarting the service. Reprocess an original document to replace its extraction. Configuration files remain available for CLI automation.

Inference/output/context/time budgets can be increased for stronger machines. MLX and compatible localhost inference servers share the same validation and evidence rules. There is no required tiny model and no automatic cloud fallback. If model analysis fails, explicitly select **Use deterministic checks** to prepare a new review package; report approval is still required.

Structured generation uses a compact decimal grammar and full field validation. A malformed response can receive one bounded schema correction; an extraction with unsupported source quotations can receive one additional source correction within the same call/time budgets. Unresolved documents stay marked for human input, with the earlier candidate retained in extraction history. Nonzero discounts, taxes and line totals are checked against source numbers as well as quantities and prices.

Rejected model explanations and questions produce a clearly labelled summary from current deterministic findings and source references. Previous generated notes and unaccepted match proposals are excluded from the verified-facts input. Local search ranks identifiers and query terms across approved records. A changed workflow contract or downloaded model manifest triggers fresh case analysis and clears affected approvals.

## Enable OCR and local inference

### 1. Download OCR assets separately

```sh
uv sync --locked --extra ocr --extra dev
docling-tools models download layout tableformer easyocr --output-dir /absolute/path/to/docling-models
```

Docling converts PDFs and scans locally, retaining text, tables, page provenance, and its complete structured output under `artifacts/`. EasyOCR model downloads are disabled during processing. Pre-download the English OCR models with the Docling model downloader; other languages require their own OCR assets and configuration. Offline mode is enforced for Hugging Face model loading, and Docling remote services are disabled. Configure `ocr_artifacts` to point at the downloaded assets. See [Docling offline setup](https://docling-project.github.io/docling/usage/advanced_options/).

Allow space for the OCR/PyTorch installation and your model weights. Exact requirements depend on the chosen models. The optional runtimes and assets have been exercised locally. A synthetic scanned-PDF OCR run succeeded but misread one product identifier; small-model task benchmarks also exposed incorrect outputs. See `benchmarks/results/` and [the current audit](IMPLEMENTATION_AUDIT.md). These smoke tests do not establish real-world accuracy or qualify a recommended default model.

### 2. Configure one shared language model

On Apple Silicon:

```sh
uv sync --locked --extra ocr --extra mlx --extra dev
# Download an MLX-compatible instruct model to a local directory separately.
# Edit model, ocr_artifacts, and matcher_path in your copy of this file.
cp examples/settings.mlx.json settings.local.json
invoice --config settings.local.json
```

`model` must be an existing local model directory. The MLX adapter loads one model into one worker process, reused across extraction, investigation, questions, and review. It streams bounded generation, records usage, and restarts the process after cancellation or failure. See [MLX LM](https://github.com/ml-explore/mlx-lm).

The locally tested candidate is [Qwen3-4B-Instruct-2507, MLX 4-bit](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit), with an Apache-2.0 model card. It passed the three synthetic extraction/tool/explanation checks; this is not a representative accuracy claim. Download its pinned weights and tokenizer assets explicitly:

```sh
python scripts/download_model.py mlx-community/Qwen3-4B-Instruct-2507-4bit --revision 50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b --output models/qwen3-4b-instruct-4bit
python scripts/benchmark_models.py examples/settings.benchmark-qwen3-4b.json
```

The benchmark profile does not enable OCR by itself. Choose your downloaded model, OCR assets and budgets in Local setup. You can select another local instruct model or localhost provider for your machine. Include every extra you want to retain in each `uv sync` command; omitted extras are removed during synchronization.

On other supported machines, run a local llama.cpp-compatible OpenAI chat server with your downloaded GGUF:

```sh
llama-server -m /absolute/path/to/model.gguf --host 127.0.0.1 --port 8080
cp examples/settings.llama.json settings.local.json
# Edit local paths in settings.local.json.
invoice --config settings.local.json
```

Only loopback HTTP model URLs are accepted. Proxy environment variables are ignored by the model client; redirects are disabled. No hosted inference service is called. `backend: "none"` runs the deterministic baseline. `mode` accepts `rules`, `single_agent`, or `multi_agent` for comparison. Modes keep financial verification identical; single-agent mode omits the separate review role.

### 3. Train a matching model

```sh
python scripts/train_matcher.py --data datasets/v1/matches.csv --output models/matcher.joblib
```

Set `matcher_path` in the configuration to the trained file. The scikit-learn model combines training-only character TF-IDF similarities, token overlap, edit similarity, numeric disagreement, and length features using logistic regression. Evaluation holds out related groups of suppliers, templates, and duplicate description pairs. Missingness-aware structured features also cover product IDs, supplier identity, units, quantity compatibility, and dimensionless price similarity when those fields are labeled. The output includes a version hash, model card, precision/recall/F1, uncalibrated abstention coverage, confusion matrices, simple baselines, and every held-out error. The seed corpus does not populate every structured feature; collect representative reviewed examples before drawing conclusions about those features.

```sh
python scripts/prepare_dataset.py datasets/v1/matches.csv reviewed-matches.csv --output datasets/reviewed.csv
python scripts/evaluate_matcher.py --data datasets/reviewed.csv --model models/matcher.joblib
python scripts/promote_matcher.py --model models/matcher.joblib --evaluation benchmarks/results/matcher-evaluation.json --acknowledge-error-review
```

Promotion validates the artifact hash, minimum held-out count, precision/recall thresholds, and explicit error-review acknowledgement. Training and the watcher never promote or activate a model.

The checked-in 48-pair seed dataset demonstrates a reproducible pipeline; it is **not evidence of production accuracy**. See [its dataset card](../datasets/v1/README.md). Model candidates are suggestions. Accepting or rejecting one creates a reviewed label. Accepted links preserve original extracted SKUs and trigger fresh verification. Export reviewed pairs from **Local setup**, combine them with your training corpus, retrain, and evaluate again. Load only trusted locally trained `.joblib` artifacts.

Reviewed CSV downloads escape spreadsheet-formula prefixes. For byte-faithful description values in a programmatic training workflow, request `/api/feedback.csv?spreadsheet_safe=false`; treat that raw CSV as training data rather than opening it in spreadsheet software. Dataset preparation preserves UTF-8 and multiline CSV fields. New model artifacts retain hashed supplier/pair/template/document-group isolation keys. Independent evaluation excludes connected training overlaps and requires both labels. Legacy artifacts lacking this metadata cannot be promoted until retrained; normal reviewed matching remains available.

### 4. Import and review

- Import PDFs or structured JSON through the interface, or use an approved watch folder.
- PDFs pass through Docling OCR (when enabled), typed local-model extraction, and independent source-quote/page/number checks. Text-only PDFs can also use the built-in PDF parser. Extraction failures wait for input; provisional fields remain editable. Invalid quotes or missing header evidence hold the document for correction.
- Invoice lines match exact SKUs or explicit reviewer-approved mappings. The model proposes wording-based candidates; it cannot silently resolve a match.
- Quantities, prices, arithmetic, currencies, duplicate document identities, overbilling, missing documents, and source references are checked deterministically with `Decimal`.
- The investigation role may run one read-only local document search. The independent review role assesses its explanation. Invalid citations withhold the explanation. A second model agreeing never overrides a deterministic finding.
- Inspect originals next to findings, correct fields, or import missing records. New evidence produces a new analysis revision and invalidates approvals. The workflow pauses at a durable human-decision checkpoint.
- Explicitly approve a report to export JSON, or review/edit/approve a clarification draft to export an unsent `.eml`. The system has no payment or email-sending integration.


## Operational commands

All commands accept `--workspace PATH`, `--config FILE`, and `--json` where a result is returned. The CLI and web interface use the same `WorkspaceService`, validation, queue, workflow, and reconciliation code.

| Command | Behavior |
| --- | --- |
| `invoice` | Launch localhost service and open the interface; reuse an already-running service. |
| `invoice init [PATH]` | Create SQLite schema and a local settings file. |
| `invoice check ./documents` | Explicitly approve/import that folder and process persisted jobs. |
| `invoice watch ./documents` | Launch the interface and watch that approved folder for new/changed records. |
| `invoice status --json` | Report jobs, public workflow states, cases, approvals, and worker lease. |
| `invoice resume` | Recover interrupted work under exclusive ownership and retry failed or cancelled extraction and analysis. Missing-input jobs still wait for correction or documents. |
| `invoice export --case CASE_ID --output ./reports` | Export a human-approved report; omit `--case` for all approved reports. |
| `invoice doctor --json` | Inspect dependencies, disk, local model metadata/license, assets and measured test status. |
| `invoice stop` | Verify the service identity and request graceful shutdown for this workspace. |

Exit codes: **0** success, **1** command/processing failure, **2** review or input required, **130** keyboard interruption. Use `invoice COMMAND --help` for arguments. Batch deadlines preserve remaining jobs for resume. Exclusive OS-held ownership plus a persisted heartbeat prevents two workers from processing the same workspace. Transient retries use persisted exponential backoff and bounded attempts. Read-only status does not requeue live work.

The public workflow records `queued`, `parsing`, `matching`, `investigating`, `validating`, `awaiting_documents`, `awaiting_review`, `completed`, `failed`, and `cancelled`. Low-level queue states and LangGraph checkpoints are also retained. An interruption in the chat does not cancel an application job; cancellation requires an explicit application action.

## Policies, finding decisions, and retention

**Local setup** exposes amount, price, quantity, and tax tolerances. Changed settings require a new policy version and invalidate affected approvals. Reports retain that version. Units use explicit aliases only; currency conversion is never inferred. Tax rounding follows configured currency minor units and half-up/half-even policy.

Findings distinguish confirmed numerical discrepancies, missing supporting evidence, ambiguous matches, extraction uncertainty, policy exceptions, and reviewer-resolved findings. **Review finding** accepts, rejects, or resolves with a note. The original deterministic detail, category, and citations remain inspectable; disposition never changes the checked amount or authorizes a payment.

**Storage & retention** previews old documents eligible for removal while protecting evidence supporting unreviewed cases. Deletion requires a current preview and explicit confirmation. Full managed-data removal requires typing `DELETE` and confirming the current count. Managed originals, artifacts, histories, labels, drafts, and checkpoints are removed; unrelated files, model downloads, exported files, and OS backups are preserved. These controls do not promise secure erasure. Application storage is not automatically encrypted.

## Document format

See [example invoice](../examples/INV-1042.json), [purchase order](../examples/PO-2088.json), and [delivery](../examples/DEL-0916.json).

```json
{
  "kind": "invoice",
  "number": "INV-1042",
  "supplier": "Northstar Supply Co.",
  "order_number": "PO-2088",
  "currency": "USD",
  "date": "2026-11-24",
  "total": "5000",
  "lines": [
    {"sku": "DSK-01", "description": "Oak desk", "quantity": "10", "unit_price": "500", "page": 1}
  ]
}
```

`kind` is `invoice`, `purchase_order`, or `delivery`. CSV imports support purchase orders and deliveries; [CSV columns](../examples/order.csv) repeat the header fields on each item row. PDFs and PNG/JPEG/TIFF/WebP scans preserve originals. Images are validated with a 40-megapixel budget and at most 100 frames/pages.

 Amounts and quantities are decimal strings; quantities must be positive, prices nonnegative. Dates are ISO calendar dates. Structured JSON is a single source record, so its page references must be 1. PDF lines also include an exact `evidence` quote for automated source checks. Manual corrections explicitly record human verification.

This version supports one order reference and one currency per document. Each line can include a unit, absolute discount, fractional tax rate, stated tax amount, and stated line total. Documents can state subtotal, tax total, and an absolute document discount. Line tax is rounded by currency minor units with the versioned policy (half-up by default); document discounts apply after line tax and are allocated proportionally to supported value. Returns, negative credit notes, compound taxes, freight allocation, and complex payment allocation require review and are not automatically resolved. Charges represented as ordinary goods lines may require review when no delivery supports them. Delivery-supported value is calculated at invoice unit prices and capped at billed quantity. Repeated SKUs share delivery quantities. Multiple invoices against the same order always require allocation review; the app does not infer payment eligibility. Supplier and order references must agree, and automatic matching never guesses supplier identity.

## Optional voice, evaluated separately

```sh
uv sync --locked --extra ocr --extra mlx --extra voice --extra dev
# Download a faster-whisper model separately; set voice_model to its local directory.
```

When `voice_model` is configured, **Ask with audio** accepts a recorded 16-bit PCM WAV (up to 60 seconds, mono/stereo, at most 48 kHz). Say an invoice number to navigate, or open an invoice and upload a spoken question about it. Transcription runs locally in an isolated process. Answers cite current evidence and use the same shared language model; without one, the app reads deterministic findings. **Read aloud locally** uses macOS `say` or a configured local Piper model (`piper_model`, plus the `piper` executable). Browser/cloud speech recognition is not used. One native local TTS/STT smoke check passed; representative audio accuracy, spoken invoice navigation, and other TTS platforms remain unvalidated.

```sh
python scripts/evaluate_voice.py --manifest /path/to/voice-manifest.json --model /path/to/whisper
```

The manifest is a JSON array of `{ "wav": "clip.wav", "text": "human reference transcript" }`. The evaluation reports word error rate and latency separately from reconciliation.

## Verification and benchmarks

```sh
pytest -q
npm --prefix web run build
python scripts/benchmark.py --mode rules --repeats 3
python scripts/benchmark.py --mode single_agent --config settings.local.json --output benchmarks/results/single-agent.json
python scripts/benchmark.py --mode multi_agent --config settings.local.json --output benchmarks/results/multi-agent.json
python scripts/evaluate_extraction.py --manifest /path/to/manifest.json --config settings.local.json
python scripts/benchmark_modes.py settings.local.json
python scripts/soak_worker.py --seconds 120
```

The extraction manifest is an array of `{ "pdf": "source.pdf", "golden": "reviewed.json" }`, relative to the manifest. It compares actual PDF extraction fields with human-reviewed gold records, retaining errors, source metadata, and latency. Exact line comparison includes page and evidence fields; curate your gold schema consistently. No real-world extraction scores are claimed before representative PDFs are evaluated.

[Measured baseline results](../benchmarks/results/rules.json) cover 7 synthetic discrepancy scenarios, repeated 3 times: 21/21 passed. The recorded run's median was approximately 35 ms after startup, with a process high-water RSS of approximately 189 MB. These exclude model loading/OCR and **do not establish M1 or 8GB performance**. See the result's environment and limitations. [Seed matcher results](../benchmarks/results/matcher-seed.json) include three held-out errors. Multiple agents cannot be said to improve results until blinded human assessment of explanations and representative extraction/recovery benchmarks show a benefit.

Tests cover arithmetic, partial/split deliveries, repeated SKUs, currencies, duplicate records, evidence withholding, actual PDF text parsing, HTTP token streaming against a local protocol fixture, restart/checkpoint recovery, corrections, stale approval rejection, export gates, and supplier-held-out training. Model fixtures test contracts; they do not substitute for testing downloaded model weights.

Pinned Python direct and transitive dependencies are recorded in `uv.lock`; frontend versions are in `web/package-lock.json`. Core installation uses `uv sync --locked --extra dev`. Add optional extras explicitly; do not sync all model stacks unless you intend to install them.

## Persistent implementation progress

[PROGRESS.md](../PROGRESS.md) records acceptance criteria, implemented phases, verification, model/hardware results, current limitations, and next steps.

## Development and architecture

```sh
INVOICE_DEV_ORIGIN=http://127.0.0.1:3000 uv run --no-sync invoice --no-browser
# In a second terminal:
npm --prefix web run dev
```

Open `http://127.0.0.1:3000` for Next.js development. The development server proxies `/api` to the local backend on port 8420. The backend accepts this exact development origin only when `INVOICE_DEV_ORIGIN` is set as above; unset it for normal use. In PowerShell, use `$env:INVOICE_DEV_ORIGIN = 'http://127.0.0.1:3000'` before launching the backend. The Next.js static export is copied into `invoice_workspace/static/` by the build command; ordinary use needs only FastAPI, with no separate Node server. Build it before building a Python wheel. See [architecture and state model](architecture.md) and [contribution guide](../CONTRIBUTING.md).

Build and verify a distributable with:

```sh
npm --prefix web run build
uv build
uv run python scripts/verify_package.py dist/invoice_workspace-0.1.0-py3-none-any.whl
```

The wheel includes the compiled web interface, SQL migrations and measured verification inventory. Installing a wheel does not require Node. Model weights and private workspace data are excluded. The source archive includes the frontend, scripts, synthetic fixtures and lockfiles. CI is configured for macOS, Linux and Windows; native model/OCR support still depends on the chosen runtime and hardware.

Licensed under [MIT](../LICENSE).


## Current implementation and validation status

See [the 16-component audit](IMPLEMENTATION_AUDIT.md) for verified behavior, implemented-but-partial areas, and remaining validation gates. The application supports editable local provider/model/resource settings, explicit deterministic fallback after model failure, and reprocessing originals. OCR acceleration (`cpu`, `auto`, `cuda`, `mps`), thread count, and timeout are configurable; support and speed depend on the installed runtime and hardware. No tiny model or M1-specific resource ceiling is required.

The [FastAPI/Python design audit](SOFTWARE_DESIGN_AUDIT.md) documents the source review and fixes. The service waits for worker readiness, performs blocking upload/database work outside the async loop, enforces actual request-body limits, and shuts down through lifespan cleanup. API contracts are in a separate module and document/case/draft/voice endpoints are grouped with `APIRouter`. Financial arithmetic has an isolated 80-digit Decimal context. Retention protects pending documents; purging historical checkpoints requeues retained analyses and clears their approvals. The local OpenAPI schema is available at `/openapi.json`; CDN-backed Swagger/ReDoc pages are disabled to keep documentation access offline.
