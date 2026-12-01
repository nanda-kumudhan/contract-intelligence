"""Synthetic fixtures: these are not observed government API responses."""

from email.message import Message
from io import BytesIO
import json
from unittest.mock import Mock
from urllib.error import HTTPError

from contract_intelligence.client import FindATenderClient, release_url

URL = release_url(updated_to="2026-11-28T22:00:00")
OCID = "ocds-h6vhtk-000001"


def release(number=1, ocid=OCID):
    return {"ocid": ocid, "id": f"synthetic-{number}",
            "date": "2026-01-01T00:00:00Z", "tag": ["tender"]}


def package(releases=None, next_url=None):
    data = {"uri": URL, "version": "1.1", "releases": [release()] if releases is None else releases}
    if next_url is not None:
        data["links"] = {"next": next_url}
    return data


def encode(data):
    return json.dumps(data, indent=1).encode()


class Response(BytesIO):
    def __init__(self, data=None, *, raw=None, url=URL, status=200, headers=None):
        self.payload = encode(package() if data is None else data) if raw is None else raw
        super().__init__(self.payload)
        self.status = status
        self.url = url
        self.headers = Message()
        for key, value in (headers or {"Content-Type": "application/json"}).items():
            self.headers[key] = str(value)

    def geturl(self):
        return self.url


def http_error(status, *, headers=None, url=URL):
    message = Message()
    for key, value in (headers or {}).items():
        message[key] = str(value)
    return HTTPError(url, status, "Synthetic HTTP error", message, BytesIO(b'synthetic error body'))


def client_with(*responses, **options):
    client = FindATenderClient(**options)
    client.opener.open = Mock(side_effect=responses)
    return client
