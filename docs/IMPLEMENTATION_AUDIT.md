# Implementation audit — 2026-12-06

This audit distinguishes implemented behavior from validated model quality. GitHub publication is deferred at the user's request. Hardware-independent local completion is the objective.

| # | Component | Status | Evidence and remaining work |
|---|---|---|---|
| 1 | Ingestion | Implemented, core-tested | PDF/JSON/CSV/images, immutable originals, hashes, duplicates, approved-folder reads, limits, reprocessing. More supplier/layout fixtures needed. |
| 2 | Parsing/OCR | Implemented, native smoke-tested | Docling process isolation, downloaded assets, page text/regions/confidence. M1 smoke run succeeded but DESK1 became DESKI; accuracy is not established. |
| 3 | Structured extraction | Implemented, partly validated | Pydantic schemas, source quotes, arithmetic, provenance, corrections and versions. Representative model-assisted extraction benchmark remains necessary. |
| 4 | Local inference | Implemented, native quality testing partial | Shared MLX process and streamed loopback llama.cpp endpoint, JSON constraints, cancellation and configurable budgets. The Qwen3 4B candidate passed three narrow source-grounded provider tasks; no model is silently selected for every user. Real GGUF/model compatibility matrix remains untested. |
| 5 | Multi-agent orchestration | Implemented, contract-tested | Typed extraction/matching/investigation/review graph with deterministic verification and durable human interrupt. Single/multi mode regression checks the same financial facts. Real-model single/multi runs retained identical financial findings and durable human pauses; the extra role added latency. No representative human-quality benefit is claimed. |
| 6 | Autonomous processing | Implemented, core-tested | Persisted queues, exclusive ownership/heartbeat, retries/backoff, watcher dedup/update recovery, cancellation and restart. A bounded two-minute ingestion/approval/export/restart run completed 59 cycles across 177 synthetic documents. This is not a multi-day reliability claim. |
| 7 | Trainable ML | Implemented, synthetic-tested | Preparation/training/evaluation/promotion commands, grouped supplier/template/duplicate split, feature versions, model card, feedback labels and abstention metrics. Real reviewed dataset and independent validation still required. |
| 8 | Reconciliation | Implemented, regression-tested | Decimal totals, discounts, taxes/rounding, units, tolerance policies, partial/split delivery, duplicate and ambiguity checks. Credit notes, compound tax/freight and cross-invoice payment allocation remain outside automatic scope. |
| 9 | Evidence | Implemented, core-tested | Original source links, page/excerpt grounding, optional parser regions, extraction versions, audit trail, invalid citation withholding. No OCR coordinate quality benchmark yet. |
| 10 | Human review | Implemented, integration-tested | Corrections, accept/reject/resolve, match decisions, explicit approval, stale-revision rejection, report and unsent email export. Failed analysis can explicitly switch to a fresh deterministic approval checkpoint. |
| 11 | Web UI | Implemented, built and browser-tested | Inbox, source viewer, correction forms, finding decisions, drafts, progress, setup, policy and retention. Editable local model/provider/budget settings, document reprocessing, and persistent web folder-watch approval/pause controls. Broader accessibility/device validation remains separate. |
| 12 | CLI | Implemented, integration-tested | launch/init/check/watch/status/resume/export/doctor/stop share application services. Cross-platform runtime matrix not yet executed. |
| 13 | Persistence | Implemented, recovery-tested | SQLite SQL migrations, extraction revisions, leases, workflow states, LangGraph checkpoints. Crash-recovery benchmark passed on synthetic records. |
| 14 | Evaluation | Implemented tooling, partial coverage | Deterministic baseline, matching metrics/errors, extraction/voice/provider scripts, recovery and offline evidence. Model-assisted comparative results and representative gold corpora remain outstanding. Benchmark now waits through retry/backoff and cannot count unfinished analysis as success. |
| 15 | Privacy/resource controls | Implemented, core-tested | Localhost/origin restrictions, no silent cloud, approved-path reads, limits, retention preview/managed deletion, telemetry disabled. Core integration passed with OS outbound networking denied. Real-model offline/network matrix remains incomplete. |
| 16 | Optional voice | Implemented adapters, experimental | Offline Whisper process and local TTS, WAV validation, recorded-audio questions/navigation. Malformed audio rejected before inference. Native local TTS→WAV→Whisper smoke passed in 5.87 seconds after fixing PyAV compatibility with direct validated PCM decoding. Representative STT/TTS accuracy and platform validation remain outstanding. |

## Work completed during this audit

- Re-ran the baseline: 44 backend tests passed with loopback networking available.
- Added independent neutral-language and monetary-claim checks for generated explanations.
- Removed the 8K-output/48K-character configuration ceiling as a product assumption: larger bounded budgets are configurable for stronger local hardware.
- Added editable provider/model/OCR/matcher/voice/budget configuration in the local web interface; changes rebuild the worker workflow and requeue affected analyses.
- Added explicit deterministic fallback for failed/cancelled model analysis, retaining a durable human approval pause and visible fallback reason.
- Added a reprocess-original action for ready documents.
- Fixed benchmark handling of delayed retries and unfinished analysis.
- Found and fixed exponential constrained-schema compilation: wire decoding enforces structure while full Pydantic checks continue enforcing field bounds.
- Added single/multi workflow parity, grounding, resource settings, malformed voice, configuration-update and fallback regression tests.

## Completion gates

1. Native constrained-decoding verification now completes without the previous DFA compilation explosion. The small candidate passes the narrow extraction check and fails tool/explanation checks; it remains unqualified.
2. Complete suite: 53 backend tests, 2 frontend tests, Python lint, TypeScript and Vite build passed. Configuration update and deterministic fallback have API integration coverage; the setup form was exercised before the user stopped further testing.
3. Run representative PDF/scanned/model-assisted workflows with a model that passes the task benchmark. Do not substitute tiny-model failures for general model support claims.
4. Compare single/multi-agent outcomes under identical tasks/model settings, including human explanation assessment.
5. Validate optional voice and additional OS/provider combinations before advertising them as supported rather than experimental.

The application is an experimental local product, not a validated financial decision system. No payments, accounting writes, or email sending are implemented.


## Real local end-to-end result

`benchmarks/results/local-pipeline.json` records a 43.44-second synthetic scanned-document run using actual Docling and MLX. The source-grounding guard rejected unsupported extracted fields. Simulated human correction then produced the expected 5000 billed / 4000 supported / 1000 difference, reached the durable approval pause, and exported an approved report with three supporting documents. Investigation was explicitly in deterministic mode; this result does not claim the small model passed investigation/review quality.

Native optional voice smoke: `benchmarks/results/voice-smoke.json`. The initial failure exposed PyAV 19 incompatibility with faster-whisper 1.2.1. The supported 16-bit PCM WAV path now decodes/downmixes/resamples locally before inference, avoiding that incompatible compressed-media API. The regression suite checks malformed input and stereo/rate conversion.

Remaining validation is specific: representative supplier/layout gold data, strong-model grounded investigation and single/multi quality comparison, cross-platform/provider execution, broader voice/accessibility testing, and long-duration worker soak. These are not described as completed merely because adapters exist.


## Final implementation work after user steering

The user instructed that testing and browser/computer-control actions stop. Work then focused on code and distribution. No further test suites, model runs or browser/computer-control actions were performed.

Subsequent reliability implementation adds bounded schema/source correction, a compact decimal grammar, source checks for additional financial fields, labelled deterministic explanation/question summaries, identifier-aware local search, model revision provenance and workflow-version invalidation. Existing generated notes and unaccepted suggestions are excluded from verified model facts. Latest changes are compiled without new test/model/browser runs.

- Added web controls to approve, change and pause a local watched folder. The selection persists across service restarts and is visible in CLI status.
- Synchronized folder scanning with configuration changes. Clearing managed workspace data pauses ingestion, preventing immediate re-import.
- Completed exact recorded-quantity wording at the model boundary and in the line-item UI; reject unsupported physical-delivery conclusions and existing documents listed as missing.
- Fixed concurrent model-service shutdown, terminal retry recovery, ownership-before-resume, repeated invalid-file activity, newer model chat-template downloads and compact decoding for questions.
- Completed source/wheel packaging metadata and contributor instructions. GitHub publication remains deferred.

Implementation covers the requested initial local application. Final changes were compiled without an additional test run, as requested. Historical benchmark files describe their own scope. Representative supplier accuracy, additional native provider/platform combinations and longer operational studies remain validation work; they are not represented as completed product accuracy claims.
