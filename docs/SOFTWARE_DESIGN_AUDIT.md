# FastAPI and Python software-design audit

Date: 2026-12-06. Scope: backend, domain calculations, workflow coordination, storage, local inference, OCR/voice, CLI, matching/training/evaluation, frontend state handling and distribution.

This was a source audit. No test suites, benchmark/model runs, application servers, browser sessions or computer-control tools were used. Static Ruff analysis and the frontend production build were used; these do not establish runtime behavior or model accuracy.

## Findings fixed

| Finding | Severity | Source change |
|---|---|---|
| Upload validation/writes and SSE SQLite reads executed directly in async handlers | High | `api.py` offloads blocking work with `run_in_threadpool`; upload handles close in `finally`. |
| Lifespan cleanup could be skipped on exceptions and synchronous joins blocked the event loop | High | Lifespan wraps startup/yield in `try/finally`; startup/shutdown run outside the async loop. |
| Server could accept work before the worker initialized or after it lost readiness | High | Worker readiness event, bounded startup wait, readiness health fields and mutation guards. |
| Ownership initialization/release could leak an OS-held lock when database operations failed | High | Failure cleanup and unconditional handle closure; heartbeat errors are logged. |
| Worker and graph cleanup could skip later resources after an earlier close failed | High | Nested finalization and `ExitStack`; graph cleanup is serialized and batch imports occur under ownership. |
| Content-Length alone did not bound chunked multipart parsing | High | Pinned FastAPI supports `max_body_size`; configured a 21 MiB whole-body limit and multipart field/file limits. Existing 20 MiB per-document limit remains. |
| Financial products/sums could exceed Decimal's default 28 significant digits | High | `finance.py` provides an isolated 80-digit context for the validated field sizes; rounding policy stays explicit. |
| Workflow-version literals were duplicated and upgrades could retain older approved calculations | High | Shared `versions.py` contract identity is advanced for this audit; startup refresh queues new analyses and invalidates affected approvals. |
| Invalid policy scales and non-finite values could reach calculation code | Medium | Policy input validates currency scales, finite tolerances and bounded nonempty versions. |
| Shared temporary settings filename and unsynchronized policy/provider updates could lose configuration changes | High | Unique same-directory temporary files, flush/fsync and atomic replacement; graph-lock serialization and current-policy preservation. |
| Native startup/close races accessed detached model handles | High | Startup/close synchronization, local process/pipe references, cancellation checks and failure cleanup. |
| Decoder cache writes depended on writable model directories | Medium | Parent-managed temporary cache is passed to the child before importing the decoder and removed on close. |
| Partial original-file writes could leave untracked evidence after failed insertion | High | Exclusive blob creation, flush/fsync, failure cleanup and duplicate-insert recovery. |
| Already-applied migrations still obtained a write transaction for read-only commands | Medium | Read existing migration versions first; open upgrade transaction only when needed. SQLite transaction mode is explicit across supported Python versions. |
| Retention purged all graph checkpoints while retained cases still referenced old approval pauses | High | Retained cases are requeued and approvals cleared; empty checkpoint storage is handled. Pending documents are protected. Missing checkpoint access prevents deletion. |
| SSE reconnects ignored Last-Event-ID and new clients replayed historical events | Medium | Honor reconnect cursors, validate IDs, start new live streams at the current event ID; explicit `after=0` still requests history. |
| Workspace snapshots redundantly loaded the full application status | Medium | Dedicated workflow-state query avoids the extra full status/document load. |
| Request schemas were nested inside route functions and core responses lacked explicit contracts | Medium | `api_contracts.py` separates HTTP contracts, rejects extra request fields and declares core response models. Citation contract is shared with workflows. |
| API concerns were registered as one undifferentiated route collection | Medium | Document, case/review, clarification and voice endpoints use grouped `APIRouter` instances, preserving URLs. |
| CSV parsing allocated every row before checking the 500-line budget | Medium | Bounded row consumption and duplicate/misaligned-column rejection. Approved reads reject replaced folder symlinks and detect files changing during reading. |
| Exported CSV formula prefixes and generated subject line breaks could affect downstream consumers | Medium | Spreadsheet-safe CSV by default, explicit raw training export option, and single-line bounded generated subjects. |
| Training/evaluation damaged embedded CSV newlines and relied on platform encodings | Medium | CSV parsing uses complete UTF-8 text streams; preparation opens files with explicit encoding/newline handling. |
| Independent evaluation excluded suppliers but could still contain related training pairs/templates | High | Artifacts retain hashed isolation keys; evaluation excludes connected supplier/pair/template/document groups, requires both labels and reports baselines. |
| Promotion accepted legacy incomplete isolation evidence or non-finite thresholds/scores | High | Promotion requires complete isolation metadata and finite, valid thresholds. Legacy artifacts require retraining for promotion. |
| Older frontend snapshots could overwrite newer data; delayed voice answers could appear under another case | Medium | Request ordering/mount guards; selected-case check before showing an answer and answer clearing on navigation. |
| Financial API responses could be browser-cached; default API docs pulled CDN scripts | Medium | API `no-store`, stricter local host/origin handling, and CDN-backed docs UI disabled. `/openapi.json` remains available locally. |

## Design areas retained

| Area | Source-review conclusion |
|---|---|
| Local architecture | Appropriate separation between FastAPI/Next.js transport, shared services, workflow engine, domain calculations and persistence. No additional distributed service is required for the initial local product. |
| Deterministic verification | Monetary checks remain outside LLM decisions; human mappings preserve original extractions. |
| Agent coordination | Typed handoffs, read-only bounded search, call/time limits and durable approval pauses remain explicit. |
| Local inference | MLX runs in a spawned process; llama.cpp transport is loopback-only with proxy bypass and redirects disabled. |
| Blocking compute | OCR, matching and transcription run in isolated processes; their disposable pipes are not reused after cancellation/termination. |
| Human decisions | Revision/fingerprint checks, approval invalidation, report gates and unsent drafts remain in place. |
| SQLite | Parameterized values, SQL migrations, explicit commit/rollback and connection closure remain appropriate for a single owned local workspace. |
| ML artifacts | Joblib loading remains limited to explicitly chosen trusted artifacts; matching suggestions never approve themselves. |
| Frontend money | Decimal strings/BigInt formatting remain separate from numeric controls for page numbers and resource budgets. |
| Offline/privacy | No cloud fallback or telemetry is added; local storage is not represented as encrypted or securely erased. |
| Distribution | Python/Node lockfiles, packaged static assets/migrations, source distribution and optional runtime dependencies remain explicit. |

## Official documentation used

- [FastAPI concurrency](https://fastapi.tiangolo.com/async/): synchronous path operations and directly called utilities have different scheduling behavior.
- [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/): coordinated application startup and resource cleanup.
- [FastAPI request-body limits](https://fastapi.tiangolo.com/advanced/request-body-limits/): count bytes actually read, including chunked uploads and multipart overhead. API availability was also inspected in the installed pinned package source.
- [FastAPI file uploads](https://fastapi.tiangolo.com/tutorial/request-files/): spooled uploads and asynchronous file methods.
- [FastAPI larger applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/): organize endpoint groups with routers.
- [FastAPI response models](https://fastapi.tiangolo.com/tutorial/response-model/): validate/document/filter transport outputs.
- [Python asyncio development](https://docs.python.org/3.11/library/asyncio-dev.html): keep blocking work off the event-loop thread.
- [Python threading](https://docs.python.org/3.11/library/threading.html): explicit signalling and cleanup for resource-owning threads.
- [Python multiprocessing](https://docs.python.org/3.11/library/multiprocessing.html): process ownership, joining and the consequences of termination with pipes.
- [Python context managers and ExitStack](https://docs.python.org/3.11/library/contextlib.html#contextlib.ExitStack): cleanup during partial initialization and exceptions.
- [Python sqlite3](https://docs.python.org/3/library/sqlite3.html): transaction control and explicit connection closure. The implementation keeps Python 3.11 compatibility and explicitly selects legacy transaction control on 3.12+.
- [Python Decimal](https://docs.python.org/3.11/library/decimal.html): significant-digit contexts and explicit rounding for accounting calculations.
- [Python filesystem operations](https://docs.python.org/3.11/library/os.html#os.replace): same-filesystem replacement semantics.

These sources establish language/framework behavior. Severity, architecture choices, frontend fixes and ML leakage findings are engineering conclusions from the application source, not claims that the documentation mandates a particular invoice architecture.

## Verification boundary and remaining qualifications

Static analysis and frontend compilation do not prove concurrency behavior, crash recovery, model quality or native compatibility. No runtime verification was performed in this audit, at the user's instruction. Existing historical results predate these fixes.

The application remains a single trusted local-user/workspace service, not an authenticated multi-user network deployment. Workspace snapshots are not yet a paginated large-catalog API; large workspaces may need that redesign. Native process shutdown is bounded and can forcibly terminate disposable workers; filesystem deletion and two SQLite stores are not one atomic transaction, and no secure-erasure guarantee is made. Representative supplier data, additional native OS/provider execution, longer reliability runs and broader accessibility remain validation qualifications.

The matching metadata change does not automatically retrain, promote or replace the currently selected artifact. An older artifact can continue producing reviewed suggestions, but cannot be promoted using incomplete isolation evidence.

At the next launch, the new workflow contract causes existing cases to be reanalysed and affected reports/drafts to require fresh approval. This audit itself did not start the application or modify a user's live workspace database.
