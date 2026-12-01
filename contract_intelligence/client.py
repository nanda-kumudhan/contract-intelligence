"""Read-only HTTP access to the verified Find a Tender endpoints."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
import math
import re
import socket
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE_URL = "https://www.find-tender.service.gov.uk/api/1.0/"
OCID_PATTERN = r"ocds-h6vhtk-[0-9a-f]{6}"
RETRY_STATUSES = {429, 500, 502, 503, 504}
HEADER_NAMES = ("Content-Type", "Retry-After", "ETag", "Last-Modified", "Date")


class CollectorError(Exception):
    """An expected collection failure suitable for a CLI error message."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def positive_number(value: float, name: str, *, allow_zero: bool = False) -> None:
    if not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} must be {'non-negative' if allow_zero else 'positive'} and finite")


def validate_url(url: str) -> None:
    """Keep requests on the public API, without credentials or stage filtering."""
    try:
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError as error:
        raise CollectorError("Invalid API URL") from error
    path = r"/api/1\.0/(ocdsReleasePackages|ocdsRecordPackages)(/(" + OCID_PATTERN + r"|[0-9]{6}-[0-9]{4}))?"
    if (
        parts.scheme != "https"
        or parts.netloc != "www.find-tender.service.gov.uk"
        or parts.fragment
        or not re.fullmatch(path, parts.path)
        or set(query) - {"limit", "cursor", "updatedFrom", "updatedTo"}
        or any(len(values) != 1 for values in query.values())
        or any(ord(char) < 33 for char in url)
    ):
        raise CollectorError("Refusing an unexpected API URL, credentials or stage filter")


def validate_date(value: str) -> None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", value):
        raise ValueError("Date filters must use YYYY-MM-DDTHH:MM:SS")
    datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")


def release_url(*, limit: int = 5, updated_from: str | None = None,
                updated_to: str | None = None) -> str:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    # Freeze a cutoff before page one. Server filter timezone remains unconfirmed.
    cutoff = updated_to or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    validate_date(cutoff)
    query: dict[str, str | int] = {"limit": limit, "updatedTo": cutoff}
    if updated_from is not None:
        validate_date(updated_from)
        if updated_from > cutoff:
            raise ValueError("updated-from must not be later than updated-to")
        query["updatedFrom"] = updated_from
    return BASE_URL + "ocdsReleasePackages?" + urlencode(query)


def history_url(ocid: str, *, records: bool = True) -> str:
    if not re.fullmatch(OCID_PATTERN, ocid):
        raise ValueError("OCID must have the documented form ocds-h6vhtk- followed by six lowercase hex digits")
    endpoint = "ocdsRecordPackages" if records else "ocdsReleasePackages"
    return BASE_URL + endpoint + "/" + ocid


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CollectorError("API redirect refused; no redirected request was sent")


@dataclass
class Attempt:
    request_url: str
    source_url: str
    attempt: int
    requested_at: str
    retrieved_at: str
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes | None = None
    error: str | None = None
    truncated: bool = False


class FindATenderClient:
    """Reusable client. Retries GETs only; observers can persist every attempt."""

    def __init__(self, *, timeout: float = 30, max_retries: int = 2,
                 backoff: float = 1, max_retry_wait: float = 30,
                 max_response_bytes: int = 10 * 1024 * 1024):
        positive_number(timeout, "timeout")
        positive_number(backoff, "backoff", allow_zero=True)
        positive_number(max_retry_wait, "max_retry_wait", allow_zero=True)
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or not 0 <= max_retries <= 10:
            raise ValueError("max_retries must be an integer between 0 and 10")
        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int) or max_response_bytes < 1:
            raise ValueError("max_response_bytes must be a positive integer")
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.max_retry_wait = max_retry_wait
        self.max_response_bytes = max_response_bytes
        self.opener = build_opener(NoRedirects())

    def _read(self, response, attempt: Attempt, deadline: float) -> None:
        chunks: list[bytes] = []
        size = 0
        try:
            # read1 avoids waiting to fill a large buffer on a slowly streaming body.
            while True:
                if time.monotonic() >= deadline:
                    raise CollectorError("Collection time budget exhausted while reading a response")
                chunk = response.read1(min(65536, self.max_response_bytes + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > self.max_response_bytes:
                    raise CollectorError("Response exceeds max_response_bytes")
            length = response.headers.get("Content-Length")
            if length is not None:
                try:
                    declared = int(length)
                except ValueError as error:
                    raise HTTPException("Invalid Content-Length") from error
                if declared != size:
                    raise HTTPException(f"Content-Length mismatch: expected {declared}, received {size}")
        except IncompleteRead as error:
            chunks.append(error.partial[:self.max_response_bytes + 1 - size])
            attempt.truncated = True
            raise
        except (OSError, HTTPException, CollectorError):
            attempt.truncated = True
            raise
        finally:
            attempt.body = b"".join(chunks)

    def fetch(self, url: str, *, deadline: float | None = None,
              on_attempt: Callable[[Attempt], None] | None = None) -> Attempt:
        validate_url(url)
        if deadline is None:
            deadline = time.monotonic() + 120
        for number in range(1, self.max_retries + 2):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CollectorError("Collection time budget exhausted before request")
            attempt = Attempt(url, url, number, utc_now(), utc_now())
            retryable = False
            try:
                request = Request(url, headers={
                    "Accept": "application/json", "Accept-Encoding": "identity",
                    "User-Agent": "ContractIntelligence/0.1 (procurement research)",
                })
                try:
                    response = self.opener.open(request, timeout=min(self.timeout, remaining))
                except HTTPError as error:
                    response = error
                with response:
                    attempt.source_url = response.geturl()
                    validate_url(attempt.source_url)
                    if attempt.source_url != url:
                        raise CollectorError("Unexpected response URL")
                    attempt.status = response.status
                    attempt.headers = {key.lower(): response.headers[key] for key in HEADER_NAMES
                                       if response.headers.get(key) is not None}
                    self._read(response, attempt, deadline)
                if attempt.status == 200:
                    return attempt
                attempt.error = f"HTTP {attempt.status}"
                retryable = attempt.status in RETRY_STATUSES
            except (TimeoutError, socket.timeout, URLError, OSError, HTTPException) as error:
                attempt.error = f"{type(error).__name__}: {error}"
                retryable = True
            except CollectorError as error:
                attempt.error = str(error)
                raise
            finally:
                attempt.retrieved_at = utc_now()
                if on_attempt is not None:
                    on_attempt(attempt)
            if not retryable or number > self.max_retries:
                raise CollectorError(f"Request failed after {number} attempt(s): {attempt.error}")
            delay = self._retry_delay(attempt, number)
            if delay > self.max_retry_wait:
                raise CollectorError(f"Required retry wait {delay:g}s exceeds max_retry_wait; no retry sent")
            if delay >= deadline - time.monotonic():
                raise CollectorError("Retry delay exceeds remaining collection time budget; no retry sent")
            time.sleep(delay)
        raise AssertionError("Unreachable retry state")

    def _retry_delay(self, attempt: Attempt, number: int) -> float:
        value = attempt.headers.get("retry-after")
        if value is not None:
            if value.isascii() and value.isdigit():
                return float(value)
            try:
                when = parsedate_to_datetime(value)
                if when.tzinfo is None:
                    raise ValueError("Retry-After date has no timezone")
                return max(0, (when - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError) as error:
                # A malformed server instruction is not permission to retry sooner.
                raise CollectorError("Invalid Retry-After header; no retry sent") from error
        return self.backoff * (2 ** (number - 1))
