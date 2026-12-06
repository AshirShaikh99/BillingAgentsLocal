# Invoice Local — implementation progress

## Implementation plan and acceptance criteria

1. **Working vertical slice — historical validation before the Next.js migration.** `invoice` served a React/TypeScript local UI built with Vite; import structured records; reconcile the $5,000/$4,000 example; inspect original evidence; correct fields; approve/export a report and an unsent clarification. Acceptance: integration tests traverse import → persisted analysis → approval/export → correction invalidates approval. Passed at that earlier revision; these results do not validate the later Next.js migration.
2. **Local processing and durable agents — implemented; hardware validation incomplete.** FastAPI, Pydantic, SQLite, LangGraph checkpoints, isolated OCR, one shared MLX/llama.cpp provider, bounded read-only investigation and separate review, human interrupts, retries/cancellation/recovery. Acceptance: process and protocol tests; live downloaded-model OCR/extraction/tool/explanation benchmark. Contract/recovery tests pass; live model test blocked by disk space and missing LLM weights.
3. **Complete ingestion and financial contracts — in progress.** Add images/CSV, normalized/original values, units/discounts/taxes/subtotals, optional source bounding boxes/confidence; versioned tolerances and finding categories. Acceptance: golden CSV/image parsing tests, exact Decimal tax/discount checks, unit/tolerance/ambiguity regressions; preserve originals and extraction revisions.
4. **Operational CLI and queue controls — pending.** Shared services for init/check/watch/status/resume/export/doctor/stop; pinned uv environment; SQL migration files; exclusive worker ownership/leases, persisted backoff, complete public state transitions. Acceptance: CLI subprocess tests, simultaneous owner rejection, restart/lease recovery and cancellation tests, JSON output/exit codes.
5. **Privacy and setup — pending.** Rich model/offline setup diagnostics; deletion/retention controls; approved-folder boundaries; network-disabled integration check. Acceptance: offline end-to-end structured workflow with socket egress denied, provenance/path tests, retention and deletion approval gates. Honest reporting of model downloads/license/size/hardware test status.
6. **ML and comparative evaluation — partly implemented.** Supplier-held-out training, seed model/baselines/errors, reviewed feedback export, benchmark scripts. Add richer pair features, preparation/evaluation commands, abstention coverage, model card/promotion gate, provider benchmark tasks. Acceptance: leakage tests, deterministic reproductions and metadata/gating tests; report absence of real-world/hardware validation.
7. **Final verification — pending.** Python tests, lint/format, frontend production build and browser workflow/responsive review. Record remaining limitations; do not label untested OCR/native generation production-ready.

## Reused working functionality

The repository began empty. Implemented modules now include original-preserving storage, content deduplication, Decimal reconciliation, FastAPI upload/correction/approval APIs, local UI, LangGraph graphs with durable approval pause, Docling/MLX/llama.cpp adapters, model training, draft exports, optional offline voice adapters, and versioned synthetic evaluation fixtures.

## Verification recorded before the expanded brief

- 23 pytest tests passed; real PDF text parsing and loopback streaming protocol fixtures included.
- TypeScript check and Vite production build passed.
- 7 synthetic reconciliation cases × 3 repeats: 21/21 passed; details in benchmarks/results/rules.json.
- Abrupt-process-exit recovery benchmark passed; checkpoint survived restart and resumed after human approval: benchmarks/results/recovery.json.
- Seed matcher: 48 pairs, 24 supplier-held-out pairs; F1 0.88 with three reported errors. This is a pipeline demonstration, not production accuracy.
- Browser-tested import/example → investigation → evidence viewer → correction form → clarification draft → setup diagnostics.

## Decisions and limitations

- Financial arithmetic and evidence validity are deterministic; model agreement is never proof.
- No payment, accounting write, or message-sending integration exists.
- MLX needs a real downloaded local model; llama.cpp endpoint is loopback-only.
- OCR/MLX dependency installation exhausted disk space; the partial project-created environment was removed, restoring the tested core environment. Approximately 1.7 GB remained. No unrelated user files were removed.
- Live Docling OCR, MLX/GGUF quality, optional voice, offline model assets, and M1 8GB performance remain unvalidated. Asked for an existing local LLM path while continuing independent work.
- No benefit from an extra review agent has yet been demonstrated. Use the simpler single-agent mode by default; keep multi-agent mode available for controlled comparison.
- New brief's last sentence is incomplete; no automatic model promotion is allowed.

## Next

Implement stages 3–6 against the expanded brief, update this file after each verified stage, then run final verification.

## Latest user steering — 2026-12-06

Prioritize a hardware-independent open-source alpha with both the local web review experience and shared-service CLI. Treat M1/8 GB as a benchmark configuration, not the product ceiling. Community users should be able to select stronger local models and contribute structured compatibility/performance reports. See docs/product-direction.md for the researched interface recommendation and release direction.

A fresh Mac cache audit reports approximately 14 GB free before cleanup, so the earlier severe storage limit is no longer current. Preserve model weights and active runtimes; restrict cleanup to regenerable package-download caches. Native model and structured-decoding work interrupted in the previous turn still needs reconciliation and verification before any release claim.

## Current audited status

See docs/IMPLEMENTATION_AUDIT.md for the current 16-component inventory; earlier phase labels above are historical and superseded by that audit. The user has deferred GitHub publication and requested completion of the hardware-independent local app. Current work adds editable local model configuration, independent explanation grounding, larger configurable budgets, explicit deterministic fallback, reprocessing controls and comparative workflow regression coverage. Native OCR has run successfully with a documented SKU error. Small-model output quality remains inadequate; none is silently selected as the default.

## Verification after the completion audit

- Full suite: 53 backend tests passed; 2 frontend money-format tests passed; Ruff, Prettier, TypeScript and production build passed.
- Native constrained decoding no longer fails from exponential DFA compilation; generated content is still independently validated. The small candidate is not qualified for default investigation/review use.
- Real scanned-document local pipeline passed in 43.44 seconds with an explicitly simulated human correction, durable report approval and export (three documents, 5000 billed / 4000 supported / 1000 difference).
- Optional native TTS → PCM WAV → offline STT smoke passed in 5.87 seconds. Fixed a PyAV compatibility failure by decoding the supported PCM input directly. General voice quality remains unmeasured.
- Added local web provider/model/OCR/matcher/voice/budget settings, configurable OCR devices/threads/timeouts, ready-document reprocessing, model-failure deterministic fallback, claim-neutrality checks and configuration/policy concurrency protection.
- GitHub publication remains deferred. Remaining work is recorded in docs/IMPLEMENTATION_AUDIT.md; representative strong-model quality, comparative human assessment, cross-platform execution and long-duration testing are not claimed complete.


## Latest user instruction and implementation completion — 2026-12-06

Stopped testing, native model runs and all browser/computer-control actions at the user's request. Continued application code and packaging only.

Implemented persistent folder-watch controls in Local setup, including explicit folder approval, pause/resume, unavailable-folder status, restart persistence and CLI status. Workspace clearing pauses ingestion; watch configuration changes are synchronized with scanning. Finished model input semantics for recorded delivery quantities, invalid missing-record withholding, concurrent shutdown serialization, retry recovery, schema handling for questions, and local-model tokenizer template downloads.

The local web/CLI application covers the initial brief. No new tests were run after this instruction; latest source changes are compiled into the application. GitHub remains deferred. Real-world model accuracy and cross-platform native compatibility remain qualifications for users to assess with their chosen models and documents, not hidden implementation claims.

## Reliability implementation completion

Added a compact decimal-output grammar to prevent textual null/non-numeric monetary values; full Pydantic validation remains authoritative. Added one bounded structured-response correction and one bounded source-quotation correction, retaining the earlier extraction candidate and preserving call/time budgets. Unresolved source issues continue to require human input. Nonzero line discounts, taxes, line totals and document amounts receive additional source-number checks.

Rejected model explanations/questions now provide a labelled deterministic summary with current source citations. Generated notes and unaccepted proposals are excluded from model facts. Read-only local search ranks literal identifiers and query terms. Amount checks include the selected currency and suffix notation. Workflow contract/model-manifest fingerprints invalidate stale analyses and approvals, and downloaded model revisions are recorded in extraction/report provenance.

These are implementation changes, not new accuracy claims. Testing and browser/computer-control actions remain stopped at the user's instruction; only source editing, formatting and application/distribution builds continue.

## Official FastAPI/Python design audit — 2026-12-06

Completed a source audit against official FastAPI concurrency, lifespan, body/file limits, router and response-contract guidance, and Python asyncio, threading, multiprocessing, context-manager, SQLite, Decimal and filesystem documentation. See `docs/SOFTWARE_DESIGN_AUDIT.md` for findings, code changes, sources and qualifications.

Implemented lifecycle/readiness cleanup, off-loop blocking I/O, actual body limits, atomic synchronized configuration writes, high-precision financial contexts, ownership/process failure cleanup, checkpoint-purge reanalysis, protected pending documents, transport-contract separation, grouped routers, reconnect cursors, safe CSV exports, source-read bounds and stale frontend-response guards. Independent ML evaluation now excludes linked training groups and promotion refuses legacy incomplete isolation evidence. Existing model files were not retrained or replaced.

Advanced a shared workflow contract so the next launch reanalyses existing cases and clears affected approvals. Static Ruff analysis and the frontend production build passed. No tests, benchmarks, model runs, server launches, browser sessions or computer-control tools were used. No production-readiness or model-accuracy certification is inferred from static review.

## Next.js migration

The frontend now uses Next.js App Router instead of Vite. The Python service serves the Next.js static export, retaining the single-process local runtime. README diagrams and development instructions reflect this structure. No application tests or browser/computer control were performed during this migration; historical validation above predates it.

Migration verification: Next.js 16.5.0 production export and TypeScript compilation passed, along with frontend formatting and static Python lint. The export was copied into the local Python package assets. No runtime, browser, model or test-suite validation was performed.
