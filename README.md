# BillingAgentsLocal

**Understand what was billed, what was ordered, and what the delivery records support — on your own machine.**

BillingAgentsLocal is an **open-source, local-first invoice reconciliation workspace**. It compares invoices, purchase orders and delivery records, explains discrepancies with source references, and prepares reports and clarification drafts for a person to review.

Run the web interface locally, or use the CLI for batch work. Choose a compatible local language model for your hardware; structured reconciliation also works without an LLM. There is no required model brand, cloud inference account or hosted workspace.

[Get started](#get-started) · [How it works](#how-the-engine-works) · [Local models](#choose-your-local-model) · [Contribute](CONTRIBUTING.md) · [MIT license](LICENSE)

## The problem it solves

An invoice can look reasonable while disagreeing with the order, the delivery records, or its own arithmetic. Checking those documents manually means moving between PDFs, spreadsheets and email, then repeating the work when another delivery note arrives.

This project brings the evidence into one inspectable workspace. It helps operations teams, small businesses and developers spot differences, check the underlying documents, and keep a record of corrections and decisions. AI helps extract and explain; deterministic rules check the financial numbers. **A person decides what to accept and export.**

For example, the included synthetic case shows **$5,000 billed and $4,000 supported by delivery records**, with two items lacking delivery evidence. The app flags the $1,000 difference and links the records. Missing evidence means a record needs checking; it does not prove that goods were never delivered.

## How the engine works

![Animated workflow: import records, extract fields, match lines, verify amounts, investigate differences, validate sources, pause for human review, then export approved results.](docs/assets/engine-workflow.gif)

*Workflow illustration, not a recording of live inference. Prefer no animation? [View the static diagram](docs/assets/engine-workflow.png).*

1. **Import:** add PDFs, scans, structured JSON, or purchase-order/delivery CSVs through the UI or an explicitly approved watch folder. Originals remain unchanged.
2. **Extract:** parse text or use optional local OCR and model extraction. Check typed fields and source quotations; uncertain extractions wait for correction.
3. **Match:** use exact identifiers and human-approved mappings. An optional trained ML classifier proposes additional matches for review.
4. **Verify:** compare quantities, prices, totals, taxes, currencies and delivery support using decimal arithmetic and versioned policies.
5. **Investigate:** an optional local agent explains findings and can perform bounded, read-only searches over workspace records.
6. **Validate:** check citations and claims. In multi-agent mode, a separate review role critiques the explanation using the same shared local model.
7. **Review:** inspect originals, correct fields, review proposed matches and resolve findings. New evidence triggers fresh analysis and invalidates old approvals.
8. **Export:** explicitly approve a report or clarification draft, then export JSON or an **unsent** email file. The app has no email-sending or payment integration.

The roles are bounded workflow steps, not unrestricted autonomous agents. Jobs can process automatically after import, recover from interruption, and pause durably for human input. Additional model reviewers cannot override financial checks.

## What is included

| Capability | What you can do |
| --- | --- |
| Local web workspace | Browse invoices, view evidence, correct extraction fields, review findings and approve exports. |
| Shared CLI | Import folders, watch for records, inspect jobs, resume work and export approved reports using the same engine. |
| OCR and document extraction | Preserve source text, page references, extraction history and available parser-derived bounding boxes. |
| Configurable AI orchestration | Choose rules, single-agent or multi-agent mode; configure model, context, token and time budgets. |
| Trainable line matching | Collect reviewed labels, train/evaluate a scikit-learn classifier, and explicitly promote a candidate. |
| Evidence and approvals | Retain source references, corrections, case revisions, policy versions and approval history. |
| Durable local processing | Persist queues and LangGraph checkpoints; support retries, cancellation and recovery. |
| Optional local voice | Transcribe audio questions and read answers with separately configured local speech models/tools. |
| Local data controls | Inspect storage and preview retention actions before confirming removal. |

## Get started

**Requirements:** Python 3.11+, [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 24+ and Git. Node is needed to build the web interface from source. Package installation and downloading optional model/OCR assets require internet access; processing uses local files and local services.

```sh
git clone https://github.com/AshirShaikh99/BillingAgentsLocal.git
cd BillingAgentsLocal
uv sync --locked
npm --prefix web ci
npm --prefix web run build
uv run --no-sync invoice
```

Open **<http://127.0.0.1:8420>** and choose **Try an example**. This starts with synthetic structured documents and deterministic checks, so you do not need to download an LLM to explore the review flow.

For your own workspace:

```sh
uv run --no-sync invoice --workspace /path/to/my-workspace
```

Stop with Ctrl+C. Keep one application process per workspace. The interface may still use the name **Invoice Local**; the Python package is `invoice-workspace` and its CLI command is `invoice`.

**Want scanned PDFs or AI explanations?** Open **Local setup → Configure local processing** and follow the [detailed setup guide](docs/LOCAL_SETUP.md). Plain text PDFs can preserve text without OCR; automatic extraction of unstructured documents needs the relevant local processing configuration, or human-entered verified fields.

## Choose your local model

The application supports **MLX-compatible local instruct models on Apple Silicon** and a **loopback llama.cpp-compatible chat server**, including suitable GGUF models. Model weights are downloaded separately and are not bundled with this repository. The server must support the structured chat requests used by the adapter; arbitrary model formats and every OpenAI-compatible server are not automatically supported.

| Setup | Use it for |
| --- | --- |
| No model (`backend: "none"`) | Structured reconciliation, manual corrections and deterministic review. |
| MLX (`backend: "mlx"`) | Inference from an existing local model directory on Apple Silicon. |
| Local HTTP (`backend: "llama_cpp"`) | Inference through a compatible server bound to `127.0.0.1`. |

Choose model size, quantization, OCR acceleration and processing budgets for your machine. **There is no M1/8GB target limit and no hard-coded Qwen requirement.** Larger models remain subject to the same evidence checks and human approvals. Model capability, runtime compatibility, memory use and speed vary; local operation is not a promise that every model fits every machine.

See [MLX settings](examples/settings.mlx.json), [local server settings](examples/settings.llama.json), and [OCR/model installation](docs/LOCAL_SETUP.md#enable-ocr-and-local-inference). Optional voice and matcher training are documented there too. Downloaded models, datasets and dependencies have their own licenses.

## Architecture

```mermaid
flowchart TD
    BUILD[Next.js App Router static export] --> ASSETS[Packaged HTML / CSS / JavaScript]
    ASSETS --> UI[Local Next.js web UI]
    UI --> API[FastAPI routes]
    CLI[CLI commands] --> SERVICE[Shared WorkspaceService]
    API --> SERVICE
    SERVICE --> QUEUE[Persisted jobs and workspace ownership]
    QUEUE --> EXTRACT[Parse / optional OCR / typed extraction]
    EXTRACT --> SOURCE[Verify source evidence]
    SOURCE -->|Needs correction| HUMAN[Human review and corrections]
    SOURCE -->|Verified fields| MATCH[Exact and reviewed matching / optional ML suggestions]
    MATCH --> VERIFY[Deterministic Decimal reconciliation]
    VERIFY --> AGENT[Optional investigation / citation checks / reviewer]
    AGENT --> HUMAN
    HUMAN -->|New evidence| QUEUE
    HUMAN -->|Explicit approval| EXPORT[JSON report / unsent email export]
    MODEL[Shared local inference adapter] -.-> EXTRACT
    MODEL -.-> AGENT
    STORE[Local SQLite / originals / artifacts / LangGraph checkpoints] --- SERVICE
```

**Next.js App Router with TypeScript** provides the web interface. Next.js builds a static export that is packaged with Python and served locally by FastAPI alongside the API; users do not need a separate Node server at runtime. Next.js uses React for its components. SQLite stores records and jobs, LangGraph manages resumable workflows, and optional Docling, scikit-learn and local inference adapters handle OCR, matching and generation. The UI and CLI share the same application service and financial rules. Read the [architecture and state model](docs/architecture.md) for concurrency, budgets and storage boundaries.

## Local by design

Documents, corrections, model provenance and workflow state stay in the selected workspace. The application uses loopback access, accepts only local model endpoints, and does not enable application telemetry or cloud fallback. Download required assets before offline use. A separate model server must also be configured to operate locally.

This is a single-user local application. Do not expose the API directly to a network. Workspace data is **not automatically encrypted**, and deletion does not guarantee secure erasure. Use appropriate OS permissions and disk encryption for sensitive records.

## Status and limitations

**Early-stage software for community evaluation and contribution.** The implementation includes the workflow above, but representative invoice accuracy, broad hardware coverage and all native model/OCR combinations have not been established. Historical synthetic fixtures and smoke measurements are documented; they are not production certification or real-world accuracy scores.

- One order reference and one currency per document are supported. Currency conversion is not inferred.
- Returns, negative credit notes, compound taxes, freight allocation and complex payment allocation need review; the app does not automatically settle them.
- OCR can misread identifiers. Model extraction and explanations can fail source checks and require correction or deterministic fallback.
- Multiple invoices against the same order need allocation review. A report approval never authorizes payment.
- Extra agents have not been shown to improve representative results. Matching scores are uncalibrated suggestions, not probabilities of correctness.

See the [implementation audit](docs/IMPLEMENTATION_AUDIT.md), [software design audit](docs/SOFTWARE_DESIGN_AUDIT.md), and [synthetic dataset card](datasets/v1/README.md) for scope and remaining validation work.

## Contribute and get help

**Contributions are welcome, including documentation, usability feedback and model compatibility reports.** You do not need a powerful GPU or an ML background to help.

- Found a problem? [Open an issue](https://github.com/AshirShaikh99/BillingAgentsLocal/issues/new/choose) with reproduction steps and redacted environment details.
- Tried a local model? Share the model revision, runtime, hardware, settings and observed errors using the model compatibility template.
- Want to build? Read [CONTRIBUTING.md](CONTRIBUTING.md), fork the repository, create a branch and open a pull request. Useful areas include onboarding, accessibility, local adapters, recovery behavior and representative synthetic fixtures.
- Need a larger change? Discuss the proposal in an issue first so maintainers and contributors can agree on scope.

Please follow the [code of conduct](CODE_OF_CONDUCT.md). Never post private invoices, credentials or customer data in issues or pull requests. For security concerns, see [SECURITY.md](SECURITY.md). The repository owner, [Ashir Shaikh](https://github.com/AshirShaikh99), maintains the project with community contributions.

## Documentation

| Guide | Contents |
| --- | --- |
| [Local setup and operations](docs/LOCAL_SETUP.md) | OCR, local models, voice, matcher training, CLI, policies, retention and benchmarks. |
| [Architecture](docs/architecture.md) | Service boundaries, persistence, concurrency and workflow state. |
| [Contributing](CONTRIBUTING.md) | Development setup, change guidelines and pull requests. |
| [Implementation audit](docs/IMPLEMENTATION_AUDIT.md) | Implemented components and remaining validation. |
| [Software design audit](docs/SOFTWARE_DESIGN_AUDIT.md) | FastAPI/Python source review and design fixes. |

## License

BillingAgentsLocal is available under the [MIT license](LICENSE). You can use, study, modify and redistribute the project under its terms. Model weights and third-party dependencies retain their respective licenses.
