# Product direction — 2026-12-06

Invoice Local is a hardware-independent local application. The M1/8 GB configuration is one measured test target, not a maximum supported capability or a requirement that all users select tiny models.

The primary experience is a localhost web interface launched with `invoice`: imports, source pages beside findings, extraction correction, review decisions, approvals, and exports. A complete CLI shares the same services for init, batch checking, watching, status, recovery, exports, diagnostics, and stopping. Do not build a second independent terminal reconciliation engine or a rich TUI before the review workflow is reliable.

Model selection is configurable. Support MLX on Apple Silicon and compatible localhost inference endpoints for other machines; allow stronger models and larger bounded contexts when hardware supports them. Distinguish measured, estimated, and untested configurations. No silent cloud fallback and no mandatory bundled model weights.

Release the product as an experimental open-source alpha once the runnable workflow, installation, critical checks, and known limitations are verified. Community testing supplements a verified baseline. Include issue templates for installation failures, parser errors, model compatibility, and benchmark reports. Ask testers for OS, CPU/GPU, RAM/VRAM, provider/model/quantization, context settings, dependency versions, latency/memory, and redacted or synthetic reproductions. Never ask for private invoices by default.

Keep source, tests, schemas, migrations, synthetic fixtures, model/dataset cards, and lockfiles in GitHub. Exclude model weights, private workspaces, local configuration, caches, credentials, and unreviewed user documents. Publish small-model benchmark failures honestly; do not present failed candidates as recommended defaults.

Evidence informing this direction:
- Open WebUI provides a web interface with multiple configurable model providers: https://docs.openwebui.com/getting-started/
- Paperless-ngx is a community-supported document-management product with a web frontend: https://github.com/paperless-ngx/paperless-ngx
- Aider is a terminal-first tool built around developer/code workflows: https://aider.chat/
- Ollama documents hardware-dependent model placement and configurable context: https://docs.ollama.com/faq
