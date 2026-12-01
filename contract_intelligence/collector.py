"""Collect bounded packages, preserving response bytes and provenance."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .client import Attempt, CollectorError, FindATenderClient, positive_number, utc_now, validate_url


def atomic_write(path: Path, data: bytes) -> None:
    """A manifest must never be replaced with a partly written JSON document."""
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = file.name
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def _nonempty_string(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise CollectorError(f"Expected a non-empty {name}")


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON constant: {value}")


def decode_json(body: bytes) -> Any:
    """Parse captured JSON without losing decimal precision or allowing NaN."""
    try:
        return json.loads(body, parse_float=Decimal, parse_constant=_reject_constant)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise CollectorError(f"Malformed JSON: {error}") from error


def validate_package(body: bytes, *, records: bool = False,
                     expected_ocid: str | None = None) -> tuple[dict, list[dict]]:
    """Validate identity/container fields, not the full extensible OCDS schema."""
    package = decode_json(body)
    if not isinstance(package, dict):
        raise CollectorError("Expected a JSON package object")
    _nonempty_string(package.get("version"), "package version")
    _nonempty_string(package.get("uri"), "package URI")
    key = "records" if records else "releases"
    if not isinstance(package.get(key), list):
        raise CollectorError(f"Expected a {key} array")
    groups = package[key] if records else [{"ocid": expected_ocid, "releases": package[key]}]
    releases: list[dict] = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("releases"), list):
            raise CollectorError("Expected a record object with a releases array")
        ocid = group.get("ocid")
        if records:
            _nonempty_string(ocid, "record OCID")
            if expected_ocid is not None and ocid != expected_ocid:
                raise CollectorError("Record OCID does not match requested process")
            for field in ("compiledRelease", "versionedRelease"):
                if field in group and not isinstance(group[field], dict):
                    raise CollectorError(f"Expected {field} to be an object when present")
        for release in group["releases"]:
            if not isinstance(release, dict):
                raise CollectorError("Expected each release to be an object")
            for field in ("ocid", "id", "date"):
                _nonempty_string(release.get(field), f"release {field}")
            tags = release.get("tag")
            if not isinstance(tags, list) or not tags or any(not isinstance(tag, str) or not tag for tag in tags):
                raise CollectorError("Expected a non-empty release tag array of strings")
            if ocid is not None and release["ocid"] != ocid:
                raise CollectorError("Release OCID does not match requested process or record")
            releases.append(release)
    links = package.get("links")
    if links is not None and not isinstance(links, dict):
        raise CollectorError("Expected links to be an object when present")
    if links is not None and links.get("next") is not None:
        _nonempty_string(links["next"], "next-page URL")
    return package, releases


def _next_url(package: dict, initial_url: str, seen_cursors: set[str]) -> str | None:
    next_url = (package.get("links") or {}).get("next")
    if next_url is None:
        return None
    validate_url(next_url)
    initial, following = urlsplit(initial_url), urlsplit(next_url)
    if following.path != initial.path:
        raise CollectorError("Pagination changed API resource")
    query = parse_qs(following.query, keep_blank_values=True)
    for key, value in parse_qs(initial.query, keep_blank_values=True).items():
        if key != "cursor" and query.get(key) != value:
            raise CollectorError(f"Pagination changed collection parameter {key}")
    cursor = query.get("cursor", [""])[0]
    if not cursor or len(cursor) > 300:
        raise CollectorError("Next-page URL requires a cursor of 1–300 characters")
    if cursor in seen_cursors:
        raise CollectorError("Repeated pagination cursor detected")
    seen_cursors.add(cursor)
    return next_url


def collect(client: FindATenderClient, url: str, *, output: Path = Path("data/raw"),
            max_pages: int = 2, max_seconds: float = 120, records: bool = False,
            expected_ocid: str | None = None) -> tuple[Path, dict]:
    """Save a new run; failures also leave an explicit, inspectable manifest."""
    validate_url(url)
    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
        raise ValueError("max_pages must be a positive integer")
    positive_number(max_seconds, "max_seconds")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="collection-", dir=output))
    manifest: dict[str, Any] = {
        "format_version": 1, "started_at": utc_now(), "finished_at": None,
        "initial_url": url, "package_kind": "records" if records else "releases",
        "status": "running", "complete": False, "stop_reason": None,
        "limits": {"max_pages": max_pages, "max_seconds": max_seconds,
                   "timeout": client.timeout, "max_retries": client.max_retries,
                   "backoff": client.backoff, "max_retry_wait": client.max_retry_wait,
                   "max_response_bytes": client.max_response_bytes},
        "pages": [], "attempts": [], "release_occurrences": 0,
        "unique_releases": 0, "processes": 0, "next_url": url,
    }

    def save_manifest() -> None:
        atomic_write(run / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())

    def save_attempt(attempt: Attempt) -> None:
        metadata = asdict(attempt)
        body = metadata.pop("body")
        if body is not None:
            suffix = "json" if attempt.status == 200 and not attempt.truncated else "body"
            name = f"response-{len(manifest['attempts']) + 1:04d}.{suffix}"
            atomic_write(run / name, body)
            metadata.update(file=name, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        manifest["attempts"].append(metadata)
        save_manifest()

    seen_cursors = set(parse_qs(urlsplit(url).query).get("cursor", []))
    identities: set[tuple[str, str]] = set()
    processes: set[str] = set()
    deadline = time.monotonic() + max_seconds
    save_manifest()
    try:
        while manifest["next_url"] is not None:
            response = client.fetch(manifest["next_url"], deadline=deadline, on_attempt=save_attempt)
            package, releases = validate_package(response.body, records=records, expected_ocid=expected_ocid)
            manifest["pages"].append({"file": manifest["attempts"][-1]["file"],
                                      "releases": len(releases),
                                      "records": len(package.get("records", []))})
            identities.update((release["ocid"], release["id"]) for release in releases)
            processes.update(release["ocid"] for release in releases)
            if records:
                processes.update(record["ocid"] for record in package["records"])
            manifest["release_occurrences"] += len(releases)
            manifest["unique_releases"] = len(identities)
            manifest["processes"] = len(processes)
            manifest["next_url"] = _next_url(package, url, seen_cursors)
            if manifest["next_url"] is None:
                manifest.update(status="complete", complete=True, stop_reason="exhausted")
                break
            if len(manifest["pages"]) >= max_pages:
                manifest.update(status="limited", stop_reason="max_pages")
                break
            save_manifest()
    except (CollectorError, OSError, KeyboardInterrupt) as error:
        manifest.update(status="failed", complete=False, stop_reason="error", error=str(error) or type(error).__name__)
        raise CollectorError(f"{manifest['error']}; partial manifest: {run / 'manifest.json'}") from error
    finally:
        manifest["finished_at"] = utc_now()
        save_manifest()
    return run, manifest
