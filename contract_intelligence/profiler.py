"""Offline observations of saved OCDS releases; never a compiled-state merger."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .client import CollectorError, utc_now
from .collector import decode_json

MAX_FILE_BYTES = 32 * 1024 * 1024
DEFINITIONS = {
    "releases": "Identity is (ocid, release.id). Occurrences include repeated copies; duplicates are occurrences minus unique identities. Different release IDs under one OCID are historical versions, not duplicates.",
    "entity_counts": "Buyer, supplier, award and contract observations are counted across deduplicated, unambiguous releases, not latest states. Award/contract IDs and distinct buyer/supplier references are scoped by OCID; these are not distinct legal-entity counts.",
    "supplier_identifiers": "Denominator: one observation per supplier party ID per analysed release, from role=supplier or award supplier references, plus each reference/role supplier without a usable local ID. A primary OR additional identifier needs non-empty string scheme and id; a party display ID alone does not qualify. Unresolved references remain in the denominator. removedSupplier alone is excluded.",
    "contract_values": "Denominator: valid contract objects across analysed releases, including objects missing IDs. Missing/unusable means no finite numeric amount or amountGross together with a non-empty currency string. Zero and negative amounts are allowed; booleans and numeric strings are not. Tender and award values do not substitute.",
    "contract_expiry_dates": "Denominator: the same contract observations. Missing/unusable means no timezone-aware ISO date-time at contracts[].period.endDate. Award/lot periods, duration and maxExtentDate do not substitute. This measures reported end dates, not actual expiry or re-tender dates.",
    "conflicts": "Same-identity payloads differing after excluding release-level extensions are flagged and excluded from entity/tag/missingness analysis rather than choosing a winner. Identity/history totals still include them. Other differences might be representational, not business amendments.",
    "record_views": "Only releases[] and records[].releases[] are counted. compiledRelease and versionedRelease are never traversed or counted.",
    "empty_denominators": "Percentages are null when the denominator is zero. Missing optional arrays/nulls count as no observations; malformed containers or entries are reported as issues and valid siblings are retained.",
}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _identifier(value: Any) -> bool:
    return isinstance(value, dict) and _text(value.get("scheme")) and _text(value.get("id"))


def _has_identifier(party: dict) -> bool:
    additional = party.get("additionalIdentifiers")
    return _identifier(party.get("identifier")) or (
        isinstance(additional, list) and any(_identifier(item) for item in additional)
    )


def _value_present(contract: dict) -> bool:
    value = contract.get("value")
    if not isinstance(value, dict) or not _text(value.get("currency")):
        return False
    return any(isinstance(value.get(key), (int, Decimal)) and not isinstance(value[key], bool)
               and (not isinstance(value[key], Decimal) or value[key].is_finite())
               for key in ("amount", "amountGross"))


def _expiry_present(contract: dict) -> bool:
    period = contract.get("period")
    end = period.get("endDate") if isinstance(period, dict) else None
    if not isinstance(end, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})", end
    ):
        return False
    try:
        return datetime.fromisoformat(end).tzinfo is not None
    except ValueError:
        return False


def _metric(missing: int, denominator: int, definition: str) -> dict:
    return {"missing_or_unusable": missing, "denominator": denominator,
            "percent": round(100 * missing / denominator, 2) if denominator else None,
            "definition": definition}


def _objects(parent: dict, key: str, context: str, issues: list[dict]) -> list[tuple[str, dict]]:
    value = parent.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        issues.append({"source": context + "/" + key, "message": "Expected an array or null"})
        return []
    result = []
    for index, item in enumerate(value):
        location = f"{context}/{key}/{index}"
        if isinstance(item, dict):
            result.append((location, item))
        else:
            issues.append({"source": location, "message": "Expected an object"})
    return result


def _package_releases(data: Any, context: str, issues: list[dict],
                      ocids: set[str]) -> tuple[str, list[tuple[str, dict]]]:
    if not isinstance(data, dict) or ("releases" in data) == ("records" in data):
        raise CollectorError("Expected exactly one releases or records package array")
    key = "records" if "records" in data else "releases"
    if not isinstance(data[key], list):
        raise CollectorError(f"Expected a {key} array")
    if key == "releases":
        return key, _objects(data, key, context, issues)
    releases = []
    for location, record in _objects(data, key, context, issues):
        if not _text(record.get("ocid")):
            issues.append({"source": location, "message": "Record has no usable OCID"})
            continue
        ocids.add(record["ocid"])
        if "releases" not in record or record["releases"] is None:
            issues.append({"source": location, "message": "Record has no releases array; compiled/versioned views ignored"})
            continue
        for source, release in _objects(record, "releases", location, issues):
            if release.get("ocid") != record["ocid"]:
                issues.append({"source": source, "message": "Release OCID does not match enclosing record"})
            else:
                releases.append((source, release))
    return key, releases


def _observe_entities(release: dict, context: str, counts: Counter, tags: Counter,
                      references: dict[str, set], missing: Counter, issues: list[dict]) -> None:
    ocid = release["ocid"]
    tag_list = release.get("tag")
    if isinstance(tag_list, list):
        for tag in set(item for item in tag_list if _text(item)):
            tags[tag] += 1
        if any(not _text(item) for item in tag_list):
            issues.append({"source": context + "/tag", "message": "Non-string or empty release tag ignored"})
    elif tag_list is not None:
        issues.append({"source": context + "/tag", "message": "Expected a tag array"})

    buyer = release.get("buyer")
    if isinstance(buyer, dict) and (_text(buyer.get("id")) or _text(buyer.get("name"))):
        counts["buyer_observations"] += 1
        if _text(buyer.get("id")):
            references["buyer"].add((ocid, buyer["id"]))
    else:
        counts["releases_without_buyer"] += 1
        if buyer is not None and not isinstance(buyer, dict):
            issues.append({"source": context + "/buyer", "message": "Expected a buyer object or null"})

    parties: dict[str, dict] = {}
    suppliers: dict[str, dict] = {}
    anonymous: list[dict] = []
    for location, party in _objects(release, "parties", context, issues):
        local_id = party.get("id")
        roles = party.get("roles")
        is_supplier = isinstance(roles, list) and "supplier" in roles
        if roles is not None and not isinstance(roles, list):
            issues.append({"source": location + "/roles", "message": "Expected roles array"})
        if _text(local_id):
            if local_id in parties:
                issues.append({"source": location, "message": "Duplicate party ID; first party entry retained"})
                continue
            parties[local_id] = party
            if is_supplier:
                suppliers[local_id] = party
        elif is_supplier:
            anonymous.append(party)

    awards = _objects(release, "awards", context, issues)
    contracts = _objects(release, "contracts", context, issues)
    for location, award in awards:
        counts["award_observations"] += 1
        if _text(award.get("id")) or (isinstance(award.get("id"), int) and not isinstance(award["id"], bool)):
            references["award"].add((ocid, type(award["id"]).__name__, award["id"]))
        for _, reference in _objects(award, "suppliers", location, issues):
            local_id = reference.get("id")
            if _text(local_id):
                if local_id not in suppliers:
                    suppliers[local_id] = parties.get(local_id, reference)
            else:
                anonymous.append(reference)
    counts["unresolved_supplier_references"] += sum(local_id not in parties for local_id in suppliers)
    references["supplier"].update((ocid, local_id) for local_id in suppliers)
    observations = list(suppliers.values()) + anonymous
    counts["supplier_observations"] += len(observations)
    missing["supplier_identifiers"] += sum(not _has_identifier(party) for party in observations)

    if not contracts:
        counts["releases_without_contracts"] += 1
    for _, contract in contracts:
        counts["contract_observations"] += 1
        if _text(contract.get("id")) or (isinstance(contract.get("id"), int) and not isinstance(contract["id"], bool)):
            references["contract"].add((ocid, type(contract["id"]).__name__, contract["id"]))
        missing["contract_values"] += not _value_present(contract)
        missing["contract_expiry_dates"] += not _expiry_present(contract)


def profile_collection(path: Path) -> dict:
    """Read saved JSON recursively, ignoring record views and collector metadata."""
    path = Path(path)
    if not path.exists() or not (path.is_dir() or path.is_file()):
        raise CollectorError(f"Input does not exist or is not a file/directory: {path}")
    paths = sorted(path.rglob("*.json")) if path.is_dir() else [path]
    inputs: list[dict] = []
    issues: list[dict] = []
    runs: list[dict] = []
    unique: dict[tuple[str, str], tuple[dict, str]] = {}
    differing: set[tuple[str, str]] = set()
    ocids: set[str] = set()
    occurrences = 0
    for source in paths:
        try:
            if source.is_symlink():
                raise CollectorError("Symlink inputs are not followed")
            if not source.is_file():
                raise CollectorError("Expected a regular input file")
            if source.stat().st_size > MAX_FILE_BYTES:
                raise CollectorError(f"Input exceeds {MAX_FILE_BYTES} bytes")
            with source.open("rb") as file:
                body = file.read(MAX_FILE_BYTES + 1)
            if len(body) > MAX_FILE_BYTES:
                raise CollectorError(f"Input exceeds {MAX_FILE_BYTES} bytes")
            inputs.append({"path": str(source), "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
            data = decode_json(body)
            if (source.name == "manifest.json" and isinstance(data, dict)
                    and data.get("format_version") == 1 and "attempts" in data and "pages" in data):
                status, complete = data.get("status"), data.get("complete")
                if (status not in ("running", "complete", "limited", "failed")
                        or not isinstance(complete, bool)
                        or (status == "complete") != complete
                        or not isinstance(data["attempts"], list) or not isinstance(data["pages"], list)):
                    raise CollectorError("Malformed collection manifest status, completion flag or arrays")
                runs.append({"path": str(source), "status": data.get("status"), "complete": data.get("complete")})
                inputs[-1]["kind"] = "collection_manifest"
                continue
            kind, releases = _package_releases(data, str(source), issues, ocids)
            inputs[-1]["kind"] = kind
            for location, release in releases:
                if not _text(release.get("ocid")) or not _text(release.get("id")):
                    issues.append({"source": location, "message": "Release needs non-empty string ocid and id; excluded"})
                    continue
                key = release["ocid"], release["id"]
                ocids.add(key[0])
                occurrences += 1
                comparable = {field: value for field, value in release.items() if field != "extensions"}
                if key not in unique:
                    unique[key] = comparable, location
                elif unique[key][0] != comparable:
                    differing.add(key)
        except (OSError, CollectorError) as error:
            issues.append({"source": str(source), "message": str(error)})

    counts: Counter = Counter({name: 0 for name in (
        "buyer_observations", "supplier_observations", "award_observations", "contract_observations",
        "releases_without_buyer", "releases_without_contracts", "unresolved_supplier_references")})
    tags: Counter = Counter()
    missing: Counter = Counter()
    references: dict[str, set] = {key: set() for key in ("buyer", "supplier", "award", "contract")}
    histories: dict[str, set[str]] = defaultdict(set)
    for (ocid, release_id), (release, context) in unique.items():
        histories[ocid].add(release_id)
        if (ocid, release_id) not in differing:
            _observe_entities(release, context, counts, tags, references, missing, issues)
    counts.update(total_release_occurrences=occurrences, unique_releases=len(unique), unique_ocids=len(ocids),
                  duplicate_occurrences=occurrences - len(unique),
                  analysed_unique_releases=len(unique) - len(differing))
    for kind, values in references.items():
        counts[f"distinct_{kind}_references"] = len(values)
    return {
        "profile_version": 1, "generated_at": utc_now(), "input": str(path),
        "status": "partial" if issues or differing else "complete",
        "scope": "Local files only; completeness of source procurement history is not established.",
        "counts": dict(counts), "release_tags": dict(sorted(tags.items())),
        "missingness": {
            name: _metric(missing[name], counts["supplier_observations"] if name == "supplier_identifiers"
                          else counts["contract_observations"], DEFINITIONS[name])
            for name in ("supplier_identifiers", "contract_values", "contract_expiry_dates")
        },
        "multi_release_processes": [{"ocid": ocid, "release_count": len(ids), "release_ids": sorted(ids)}
                                    for ocid, ids in sorted(histories.items()) if len(ids) > 1],
        "differing_payload_identities": [{"ocid": ocid, "id": release_id} for ocid, release_id in sorted(differing)],
        "input_files": inputs, "collection_runs": runs, "issues": issues, "definitions": DEFINITIONS,
    }


def write_report(report: dict, path: Path) -> None:
    """Exclusive creation prevents a report from overwriting downloaded evidence."""
    path = Path(path)
    contents = json.dumps(report, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(contents)


def terminal_summary(report: dict) -> str:
    counts = report["counts"]
    lines = [f"Profile status: {report['status']} (local files only)",
             f"Releases: {counts['total_release_occurrences']} occurrences; {counts['unique_releases']} unique; "
             f"{counts['duplicate_occurrences']} duplicates; {counts['unique_ocids']} unique OCIDs.",
             f"Analysed unique releases: {counts['analysed_unique_releases']}; "
             f"differing payload identities excluded: {len(report['differing_payload_identities'])}.",
             f"Observations: {counts['buyer_observations']} buyers; {counts['supplier_observations']} suppliers; "
             f"{counts['award_observations']} awards; {counts['contract_observations']} contracts.",
             "Release tags: " + (", ".join(f"{tag}={count}" for tag, count in report["release_tags"].items()) or "none")]
    for name, metric in report["missingness"].items():
        percent = "N/A" if metric["percent"] is None else f"{metric['percent']:.2f}%"
        lines.append(f"Missing/unusable {name.replace('_', ' ')}: "
                     f"{metric['missing_or_unusable']}/{metric['denominator']} ({percent}).")
    lines.append(f"Processes with multiple historical release IDs: {len(report['multi_release_processes'])}.")
    for process in report["multi_release_processes"][:5]:
        lines.append(f"  {process['ocid']}: {process['release_count']} releases")
    lines.append(f"Releases without contract observations: {counts['releases_without_contracts']}.")
    if report["collection_runs"]:
        states = Counter(str(run["status"]) for run in report["collection_runs"])
        lines.append("Source collection states: " + ", ".join(f"{key}={value}" for key, value in sorted(states.items())))
    lines.append(f"Issues: {len(report['issues'])}; details and metric definitions are in the JSON report.")
    return "\n".join(lines)
