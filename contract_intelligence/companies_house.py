"""Optional cached company profiles. No requests occur without an explicit key."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener
from .client import NoRedirects


class CompaniesHouseClient:
    def __init__(self, key=None, cache=Path('.cache/companies-house'), timeout=15):
        self.key = key or os.environ.get('COMPANIES_HOUSE_API_KEY')
        self.cache, self.timeout = Path(cache), timeout
        self.opener = build_opener(NoRedirects())
        self.next_request = 0.0

    def profile(self, number: str) -> dict:
        if not re.fullmatch(r'(?:[0-9]{8}|[A-Z]{2}[0-9]{6})', number):
            raise ValueError('Expected an eight-character company number')
        path = self.cache / (number + '.json')
        if path.exists() and time.time() - path.stat().st_mtime < 86400:
            cached = json.loads(path.read_text())
            if cached['profile'].get('company_number') == number:
                return cached
        if not self.key:
            raise ValueError('COMPANIES_HOUSE_API_KEY is not configured; source identities remain unverified')
        # Serial use is deliberately below 600 requests per five minutes.
        time.sleep(max(0, self.next_request - time.monotonic()))
        self.next_request = time.monotonic() + 0.6
        url = 'https://api.company-information.service.gov.uk/company/' + number
        authentication = base64.b64encode((self.key + ':').encode()).decode()
        request = Request(url, headers={'Authorization': 'Basic ' + authentication, 'Accept': 'application/json'})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read(1024 * 1024 + 1)
            if len(body) > 1024 * 1024:
                raise ValueError('Company profile exceeds size limit')
        except HTTPError as error:
            if error.code == 429:
                raise ValueError('Companies House rate limited; stop and respect Retry-After: ' +
                                 str(error.headers.get('Retry-After', 'not supplied'))) from None
            raise ValueError(f'Companies House HTTP {error.code}; profile not verified') from None
        except (URLError, TimeoutError):
            raise ValueError('Companies House request failed; profile not verified') from None
        profile = json.loads(body)
        if not isinstance(profile, dict) or profile.get('company_number') != number:
            raise ValueError('Company profile identity does not match request')
        result = {'profile': profile, 'source_url': url, 'retrieved_at': time.time(),
                  'sha256': hashlib.sha256(body).hexdigest()}
        self.cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_suffix('.tmp')
        with open(temporary, 'w', opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
            json.dump(result, stream)
        temporary.replace(path)
        return result
