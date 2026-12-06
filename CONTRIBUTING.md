# Contributing to BillingAgentsLocal

Contributions are welcome: code, documentation, accessibility improvements, synthetic examples, bug reports and local-model compatibility reports. You do not need an LLM or a GPU to work on the deterministic engine or the interface.

## Start here

1. Read the [README](README.md), [architecture](docs/architecture.md), and [code of conduct](CODE_OF_CONDUCT.md).
2. Check existing issues. For a substantial feature or new adapter, open an issue describing the problem and proposed behavior before implementing it.
3. Fork the repository, clone your fork, and create a branch with `git switch -c describe-your-change`.
4. Make a focused change. Explain its user-facing effect, update relevant documentation, and add meaningful regression coverage where behavior changes.
5. Open a pull request against `main`. Describe the problem, the change, checks actually performed and remaining limitations. It is fine to report checks you could not run; do not label unperformed checks as passing.

Useful first contributions include clearer setup instructions, keyboard accessibility, better error messages, model/runtime compatibility notes, and synthetic fixtures for previously uncovered invoice layouts. See [local setup](docs/LOCAL_SETUP.md) for optional runtimes; avoid installing all model stacks unless needed.

## Development setup

Install Python 3.11+ and Node 24+, then run `uv sync --locked --extra dev` and `npm --prefix web ci`. Run `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `npm --prefix web test`, `npm --prefix web run format:check`, and `npm --prefix web run build` before submitting changes. The HTTP streaming integration test opens a loopback port. Optional model validation needs separately downloaded local assets.

Use a separate synthetic workspace for development. The frontend uses **Next.js App Router**. For hot reload, launch the backend with `INVOICE_DEV_ORIGIN=http://127.0.0.1:3000 uv run --no-sync invoice --no-browser` (POSIX shell), then run `npm --prefix web run dev` in a second terminal and open `http://127.0.0.1:3000`. In PowerShell, set `$env:INVOICE_DEV_ORIGIN = 'http://127.0.0.1:3000'` before launching the backend. The development server proxies `/api` to port 8420, including streams and uploads. The exact development origin is opt-in; unset this variable for ordinary local use.

`npm --prefix web run build` generates the Next.js static export and copies it into the Python package. `npm --prefix web run typecheck` performs standalone TypeScript checking. Production runs use FastAPI to serve the interface on port 8420 and do not need a Node server, SSR, Server Actions or hosted services.

To regenerate README diagram assets after editing their source, run `uv run --no-sync python scripts/render_workflow_diagram.py`. This renders documentation only; it does not start the application or any model.

Build distributables with `uv build` after the web build, then run `uv run python scripts/verify_package.py dist/invoice_workspace-0.1.0-py3-none-any.whl`. This checks the wheel outside the source checkout, including web assets, migrations, CLI, API and worker startup. Core CI is configured for macOS, Linux and Windows; a configured matrix is not a claim that native model adapters were tested on all three systems.

## Design requirements

Keep source documents immutable. Any evidence change must invalidate the relevant report/draft approval. Use Decimal for all quantities and amounts. Preserve extraction provenance and reviewed labels. Model-generated claims must remain distinguishable from deterministic findings. Do not introduce hosted inference, telemetry, sending email, or payment actions into the local default flow.

Include a regression test for changes to reconciliation, checkpoint recovery, extraction grounding, or approval gates. New model or OCR adapters need a contract test plus separately reported real-model evaluation. Add representative, consented, de-identified gold fixtures only; do not commit private invoices or downloaded weights.

For a representative extraction benchmark, create the manifest described in the [setup guide](docs/LOCAL_SETUP.md#verification-and-benchmarks) and report extraction errors, discrepancy metrics, recovery behavior, wall time, and peak memory. For agent changes, compare the simpler baseline and separate human explanation assessment from model agreement.

## Reporting problems and model compatibility

Use the [issue templates](https://github.com/AshirShaikh99/BillingAgentsLocal/issues/new/choose). Include the operating system, architecture, app revision, relevant runtime/model revision, configuration budgets and a minimal synthetic reproduction. Remove credentials, private paths, customer names and invoice contents from logs before sharing. State whether outputs were inspected by a person and distinguish a smoke check from a representative evaluation.

Report vulnerabilities through [SECURITY.md](SECURITY.md), rather than a public exploit report. Do not commit private workspaces, model weights, API keys, local settings or downloaded datasets. Large model files belong in their original model repositories, with their licenses respected.

Contributions are made under the project's [MIT license](LICENSE). Keep attribution and license notices for third-party material. Maintainers review changes; opening a pull request does not guarantee acceptance or a response deadline.
