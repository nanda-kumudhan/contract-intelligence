"""Command-line entry point for collection and offline profiling."""

import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

from .client import CollectorError, FindATenderClient, history_url, release_url
from .collector import collect
from .profiler import profile_collection, terminal_summary, write_report


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="Collect and profile Find a Tender OCDS packages")
    commands = root.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("collect", help="Collect all procurement stages")
    listing.add_argument("--limit", type=int, default=5, help="Releases per page, 1–100 (default: 5)")
    listing.add_argument("--updated-from", help="API last-updated filter: YYYY-MM-DDTHH:MM:SS")
    listing.add_argument("--updated-to", help="Same format; defaults to a frozen UTC cutoff (server timezone unconfirmed)")
    history = commands.add_parser("history", help="Retrieve a procurement process history")
    history.add_argument("ocid")
    history.add_argument("--format", choices=("records", "releases"), default="records")
    profile = commands.add_parser("profile", help="Profile a local collection directory or package, offline")
    profile.add_argument("path", type=Path)
    profile.add_argument("--json-report", type=Path, help="New JSON output file; existing files are never overwritten")
    evaluation = commands.add_parser("evaluate", help="Evaluate matching rules and the labelled local retrieval sample")
    evaluation.add_argument("--json-report", type=Path, required=True)
    evaluation.add_argument("--collection", type=Path, help="Benchmark first and repeated ingestion in a disposable isolated PostgreSQL schema")
    evaluation.add_argument("--skip-retrieval", action="store_true", help="Run only the synthetic matching evaluation")
    embedding = commands.add_parser("embed", help="Generate bounded CPU embeddings (downloads pinned model if needed)")
    embedding.add_argument("--max-documents", type=int, default=1000)
    commands.add_parser("index", help="Build reconstructed PostgreSQL search documents")
    commands.add_parser("resolve-suppliers", help="Associate source-declared supplier identifiers conservatively")
    reconstruction = commands.add_parser("reconstruct", help="Reconstruct collected process history from PostgreSQL")
    reconstruction.add_argument("ocid")
    reconstruction.add_argument("--as-of", help="Publication cutoff including timezone")
    ingestion = commands.add_parser("ingest", help="Import a manifest-verified collection into PostgreSQL")
    ingestion.add_argument("path", type=Path)
    ingestion.add_argument("--json-report", type=Path, help="Optional new JSON report file")
    for command in (listing, history):
        command.add_argument("--output", type=Path, default=Path("data/raw"))
        command.add_argument("--max-pages", type=int, default=2)
        command.add_argument("--timeout", type=float, default=30, help="Blocking HTTP operation timeout, seconds")
        command.add_argument("--max-retries", type=int, default=2, help="Retries after the initial request, 0–10")
        command.add_argument("--backoff", type=float, default=1)
        command.add_argument("--max-retry-wait", type=float, default=30)
        command.add_argument("--max-seconds", type=float, default=120, help="Run budget checked between I/O operations")
        command.add_argument("--max-response-bytes", type=int, default=10 * 1024 * 1024)
    return root


def main(argv: list[str] | None = None) -> int:
    arguments = parser()
    args = arguments.parse_args(argv)
    if args.command == "evaluate":
        from .database import make_engine
        from .evaluation import evaluate
        if args.json_report.exists():
            raise FileExistsError("Choose a new report path")
        engine = make_engine()
        try:
            result = evaluate(engine, retrieval=not args.skip_retrieval)
            from .evaluation import benchmark_ingestion, historical_checks
            result['historical_correctness'] = historical_checks(engine)
            if args.collection:
                result['ingestion'] = benchmark_ingestion(engine, args.collection)
            write_report(result, args.json_report)
            print(f"Evaluation report: {args.json_report}")
        finally:
            engine.dispose()
        return 0
    if args.command == "embed":
        from .database import make_engine
        from .retrieval import embed_documents
        engine = make_engine()
        try:
            print(json.dumps(embed_documents(engine, max_documents=args.max_documents), indent=2))
        finally:
            engine.dispose()
        return 0
    if args.command == "index":
        from .database import make_engine
        from .search import build_index
        engine = make_engine()
        try:
            print(json.dumps(build_index(engine), indent=2))
        finally:
            engine.dispose()
        return 0
    if args.command == "resolve-suppliers":
        from .database import make_engine
        from .matching import resolve_suppliers
        engine = make_engine()
        try:
            print(json.dumps(resolve_suppliers(engine), indent=2))
        finally:
            engine.dispose()
        return 0
    if args.command == "reconstruct":
        from .database import make_engine, exact_json
        from .history import process_history
        engine = make_engine()
        try:
            print(exact_json(process_history(engine, args.ocid, args.as_of)))
        finally:
            engine.dispose()
        return 0
    if args.command == "ingest":
        try:
            from .database import make_engine
            from .ingest import ingest_collection
            from sqlalchemy.exc import SQLAlchemyError
        except ImportError:
            print("Install the optional database dependencies from requirements-db.txt first.", file=sys.stderr)
            return 1
        try:
            if args.json_report and (args.json_report.exists() or args.json_report.is_symlink()):
                raise FileExistsError("Report destination already exists; choose a new path before importing")
            engine = make_engine()
            try:
                result = ingest_collection(engine, args.path)
            finally:
                engine.dispose()
            if args.json_report:
                write_report(result, args.json_report)
        except (CollectorError, OSError, ValueError) as error:
            print(f"Ingestion failed: {error}", file=sys.stderr)
            return 1
        except SQLAlchemyError:
            print("Ingestion failed: PostgreSQL connection or transaction error; check local configuration.", file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2))
        return 1 if any(result[key] for key in ("conflicting", "failed", "failed_inputs")) else 0
    if args.command == "profile":
        try:
            report = profile_collection(args.path)
            destination = args.json_report or Path("data/profiles") / f"profile-{uuid4().hex}.json"
            write_report(report, destination)
        except (CollectorError, OSError, ValueError) as error:
            print(f"Profiling failed: {error}", file=sys.stderr)
            return 1
        print(terminal_summary(report))
        print(f"JSON report: {destination}")
        return 0 if report["status"] == "complete" else 1
    try:
        client = FindATenderClient(timeout=args.timeout, max_retries=args.max_retries,
                                  backoff=args.backoff, max_retry_wait=args.max_retry_wait,
                                  max_response_bytes=args.max_response_bytes)
        records = args.command == "history" and args.format == "records"
        url = (history_url(args.ocid, records=records) if args.command == "history"
               else release_url(limit=args.limit, updated_from=args.updated_from, updated_to=args.updated_to))
        run, result = collect(client, url, output=args.output, max_pages=args.max_pages,
                              max_seconds=args.max_seconds, records=records,
                              expected_ocid=args.ocid if args.command == "history" else None)
    except ValueError as error:
        arguments.error(str(error))
    except (CollectorError, OSError) as error:
        print(f"Collection failed: {error}", file=sys.stderr)
        return 1
    print(f"Saved {len(result['pages'])} page(s); {result['release_occurrences']} release occurrence(s); "
          f"{result['unique_releases']} unique release(s); {result['processes']} process(es).")
    if result["complete"]:
        print("Status: complete (no next page in the API response).")
    else:
        print("Status: limited (max-pages reached; more data is available).")
    print(f"Manifest: {run / 'manifest.json'}")
    return 0
