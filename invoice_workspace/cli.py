"""Invoice Local command line. Exit 0 success, 1 failure, 2 review/input required."""

import argparse
import json
import os
import sys
import threading
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from .config import Settings
from .files import atomic_write_text
from .services import WorkspaceService


def emit(value, machine=False):
    if machine:
        print(json.dumps(value, default=str))
    elif isinstance(value, str):
        print(value)
    else:
        print(json.dumps(value, indent=2, default=str))


def parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--workspace",
        default=argparse.SUPPRESS,
        help="Local workspace storage directory (default: .workspace)",
    )
    common.add_argument(
        "--config", default=argparse.SUPPRESS, help="Local JSON settings file"
    )
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Machine-readable JSON output",
    )
    root = argparse.ArgumentParser(
        prog="invoice",
        description="Invoice Local: inspectable local reconciliation. Run without a subcommand to open the web interface.",
        parents=[common],
    )
    root.add_argument("--port", type=int, default=8420)
    root.add_argument("--no-browser", action="store_true")
    root.add_argument("--watch", help="Approved input folder to watch")
    commands = root.add_subparsers(dest="command")
    init = commands.add_parser(
        "init", parents=[common], help="Initialize local workspace and settings"
    )
    init.add_argument("path", nargs="?")
    check = commands.add_parser(
        "check",
        parents=[common],
        help="Import an approved document folder and process a batch",
    )
    check.add_argument("folder")
    check.add_argument("--timeout", type=int, default=300)
    watch = commands.add_parser(
        "watch",
        parents=[common],
        help="Run the web interface with a persistent folder watcher",
    )
    watch.add_argument("folder")
    watch.add_argument("--port", type=int, default=8420)
    watch.add_argument("--no-browser", action="store_true")
    commands.add_parser(
        "status",
        parents=[common],
        help="Show persistent jobs, findings, approvals and workflow states",
    )
    resume = commands.add_parser(
        "resume",
        parents=[common],
        help="Recover interrupted work and retry failed or cancelled extraction and analysis",
    )
    resume.add_argument("--timeout", type=int, default=300)
    export = commands.add_parser(
        "export", parents=[common], help="Export human-approved reconciliation reports"
    )
    export.add_argument("--case", help="Case ID; omit to export all approved reports")
    export.add_argument("--output", default="invoice-exports")
    commands.add_parser(
        "doctor",
        parents=[common],
        help="Inspect local dependencies, model assets, disk and offline readiness",
    )
    commands.add_parser(
        "stop",
        parents=[common],
        help="Stop the running local service for this workspace",
    )
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    root = Path(getattr(args, "workspace", ".workspace")).expanduser().resolve()
    if args.command == "init" and args.path:
        root = Path(args.path).expanduser().resolve()
    machine = getattr(args, "json", False)
    try:
        config = getattr(args, "config", None)
        settings = Settings.load(config) if config else None
        service = WorkspaceService(root, settings)
        if args.command == "init":
            emit(service.initialize(), machine)
            return 0
        if args.command == "status":
            emit(service.status(), machine)
            return 0
        if args.command == "doctor":
            from .diagnostics import diagnose

            result = diagnose(service.store, service.settings)
            emit(result, machine)
            return 0 if result["core_ready"] else 1
        if args.command in {"check", "resume"}:
            result = (
                service.process(args.timeout, folder=args.folder)
                if args.command == "check"
                else service.resume(args.timeout)
            )
            emit(result, machine)
            if any(
                j["state"] == "failed" for j in result["analysis_jobs"] + result["jobs"]
            ):
                return 1
            return (
                2
                if any(d["state"] != "ready" for d in result["documents"])
                or any(not c["approved"] and c["findings"] for c in result["cases"])
                else 0
            )
        if args.command == "export":
            cases = (
                [args.case]
                if args.case
                else [c["id"] for c in service.status()["cases"] if c["approved"]]
            )
            output = Path(args.output).resolve()
            output.mkdir(parents=True, exist_ok=True)
            files = []
            for ident in cases:
                result = service.export_report(ident)
                path = output / f"reconciliation-{ident}.json"
                path.write_text(json.dumps(result, indent=2))
                files.append(str(path))
            emit({"exported": files}, machine)
            return 0
        if args.command == "stop":
            connection = json.loads((root / "service.json").read_text())
            url = f"http://127.0.0.1:{connection['port']}"
            with httpx.Client(timeout=5, trust_env=False) as client:
                health = client.get(url + "/api/health")
                health.raise_for_status()
                if health.json().get("service_id") != connection["service_id"]:
                    raise ValueError(
                        "Port is occupied by a different service; no stop request was sent"
                    )
                response = client.post(url + "/api/service/stop")
                response.raise_for_status()
            emit({"stopping": str(root)}, machine)
            return 0
        watch = args.folder if args.command == "watch" else args.watch
        if watch and not Path(watch).is_dir():
            raise ValueError("Watch folder does not exist")
        from uuid import uuid4

        connection_path = root / "service.json"
        if connection_path.is_file():
            try:
                running = json.loads(connection_path.read_text())
                url = f"http://127.0.0.1:{running['port']}"
                with httpx.Client(timeout=2, trust_env=False) as client:
                    response = client.get(url + "/api/health")
                if (
                    response.status_code == 200
                    and response.json().get("service_id") == running["service_id"]
                ):
                    if watch:
                        raise ValueError(
                            "A service is already running. Stop it before changing its watch folder."
                        )
                    if not args.no_browser:
                        webbrowser.open(url)
                    emit(
                        {"already_running": True, "url": url, "workspace": str(root)},
                        machine,
                    )
                    return 0
            except (httpx.HTTPError, KeyError, json.JSONDecodeError):
                pass
        from .api import create_app

        app = create_app(root, watch, service.settings)
        server = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=args.port, timeout_graceful_shutdown=3
            )
        )
        identity = uuid4().hex
        app.state.service_id = identity
        app.state.shutdown_callback = lambda: setattr(server, "should_exit", True)
        connection = {"pid": os.getpid(), "port": args.port, "service_id": identity}
        atomic_write_text(root / "service.json", json.dumps(connection))
        if not args.no_browser:
            threading.Timer(
                1, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}")
            ).start()
        try:
            server.run()
        finally:
            path = root / "service.json"
            if (
                path.exists()
                and json.loads(path.read_text()).get("service_id") == identity
            ):
                path.unlink()
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        if isinstance(exc, KeyboardInterrupt):
            return 130
        emit({"error": str(exc), "type": type(exc).__name__}, machine)
        return 1


def entrypoint():
    sys.exit(main())


if __name__ == "__main__":
    entrypoint()
