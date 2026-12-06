.PHONY: setup build test run benchmark package
setup:
	uv sync --locked --extra dev
	npm --prefix web ci
build:
	npm --prefix web run build
test:
	.venv/bin/pytest -q
	npm --prefix web test
	npm --prefix web run build
run:
	.venv/bin/invoice
benchmark:
	.venv/bin/python scripts/benchmark.py --repeats 3
package: build
	uv build
	uv run --no-sync python scripts/verify_package.py dist/invoice_workspace-0.1.0-py3-none-any.whl
