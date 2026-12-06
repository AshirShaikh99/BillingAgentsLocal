"""Invoice Local: evidence-first reconciliation, with telemetry disabled."""

import os

os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
