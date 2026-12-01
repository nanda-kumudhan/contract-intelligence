"""Manifest-verified, transactional ingestion into immutable PostgreSQL snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import hashlib
from pathlib import Path
from typing import Iterator

from sqlalchemy import func, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from .client import CollectorError, validate_url
from .collector import decode_json, validate_package
from .database import exact_json
from .models import (Award, AwardSupplier, Base, Buyer, Contract, Party, PartyIdentifier,
                     Process, Release, ReleaseConflict, ReleaseSource, SourceResponse, Tender)


@dataclass(frozen=True)
class SavedResponse:
    path: Path
    source_url: str
    retrieved_at: datetime
    sha256: str
    byte_count: int
    package: dict


def _date(value, field: str, *, required: bool = False) -> datetime | None:
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise CollectorError(f"{field} needs a timezone-aware date-time")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError("No timezone")
        return parsed
    except ValueError as error:
        raise CollectorError(f"{field} needs a valid timezone-aware date-time") from error


def _text(value, field: str, *, required: bool = False) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        if not required and value == "":
            return None
        raise CollectorError(f"{field} needs a non-empty string")
    return value


def local_key(value) -> str:
    """JSON scalar encoding preserves the distinction between string and integer IDs."""
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise CollectorError("Award/contract ID needs a non-empty string or integer")
    return exact_json(value)


def payload_hash(payload: dict) -> str:
    comparable = {key: value for key, value in payload.items() if key != "extensions"}
    return hashlib.sha256(exact_json(comparable).encode()).hexdigest()


def _objects(parent: dict, key: str) -> list[dict]:
    value = parent.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise CollectorError(f"{key} must be an array of objects when present")
    return value


def _object(parent: dict, key: str) -> dict:
    value = parent.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise CollectorError(f"{key} must be an object when present")
    return value


def _money(parent: dict) -> dict:
    value = _object(parent, "value")
    result = {}
    for source, target in (("amount", "amount"), ("amountGross", "amount_gross")):
        amount = value.get(source)
        if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, Decimal))
                                   or isinstance(amount, Decimal) and not amount.is_finite()):
            raise CollectorError(f"{source} must be a finite exact JSON number")
        result[target] = amount
    result["currency"] = _text(value.get("currency"), "currency")
    return result


def _sources(path: Path, report: dict) -> Iterator[SavedResponse]:
    if not path.is_dir():
        raise CollectorError("Select a collector directory with provenance manifests")
    manifests = sorted(path.rglob("manifest.json"))
    if not manifests:
        raise CollectorError("No collector manifest found; source URLs/timestamps must not be invented")
    for manifest_path in manifests:
        try:
            if manifest_path.is_symlink():
                raise CollectorError("Manifest must not be a symlink")
            manifest = decode_json(manifest_path.read_bytes())
            if (not isinstance(manifest, dict) or manifest.get("format_version") != 1
                    or not isinstance(manifest.get("pages"), list)
                    or not isinstance(manifest.get("attempts"), list)):
                raise CollectorError("Malformed collector manifest")
            if (manifest.get("status") not in ("complete", "limited", "failed", "running")
                    or not isinstance(manifest.get("complete"), bool)):
                raise CollectorError("Malformed collection status")
            report["source_runs"].append({"path": str(manifest_path), "status": manifest.get("status"),
                                          "complete": manifest.get("complete") is True})
        except (CollectorError, OSError) as error:
            report["failed_inputs"] += 1
            report["errors"].append({"source": str(manifest_path), "error": str(error)})
            continue
        for page in manifest["pages"]:
            try:
                name = page.get("file") if isinstance(page, dict) else None
                if not isinstance(name, str) or Path(name).name != name or not name.endswith(".json"):
                    raise CollectorError("Manifest page must name a local JSON response file")
                source = manifest_path.parent / name
                if source.is_symlink() or not source.is_file():
                    raise CollectorError("Source response must be a regular, non-symlink file")
                attempts = [a for a in manifest["attempts"] if isinstance(a, dict) and a.get("file") == name]
                if len(attempts) != 1 or attempts[0].get("status") != 200 or attempts[0].get("truncated"):
                    raise CollectorError("Response has no unique successful, complete provenance attempt")
                attempt = attempts[0]
                if source.stat().st_size > 32 * 1024 * 1024:
                    raise CollectorError("Source response exceeds ingestion size limit")
                raw = source.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                if len(raw) != attempt.get("bytes") or digest != attempt.get("sha256"):
                    raise CollectorError("Source bytes or SHA-256 do not match the manifest")
                url = attempt.get("source_url")
                if not isinstance(url, str):
                    raise CollectorError("Missing source URL")
                validate_url(url)
                package = decode_json(raw)
                if not isinstance(package, dict) or ("releases" in package) == ("records" in package):
                    raise CollectorError("Expected exactly one release/record package")
                records = "records" in package
                key = "records" if records else "releases"
                if not isinstance(package[key], list):
                    raise CollectorError("Expected a package array")
                header = {"uri": package.get("uri"), "version": package.get("version"), key: []}
                validate_package(exact_json(header).encode(), records=records)
                yield SavedResponse(source, url, _date(attempt.get("retrieved_at"), "retrieved_at", required=True),
                                    digest, len(raw), package)
            except (CollectorError, OSError, ValueError) as error:
                report["failed_inputs"] += 1
                report["errors"].append({"source": str(manifest_path), "error": str(error)})


def _entries(package: dict):
    if "releases" in package:
        for index, release in enumerate(package["releases"]):
            yield f"/releases/{index}", release, None
    else:
        for index, record in enumerate(package["records"]):
            if not isinstance(record, dict) or not isinstance(record.get("releases"), list):
                raise CollectorError("Record must contain an explicit releases array")
            ocid = _text(record.get("ocid"), "record OCID", required=True)
            for offset, release in enumerate(record["releases"]):
                yield f"/records/{index}/releases/{offset}", release, ocid


def _insert_relations(connection, pk: int, release: dict) -> None:
    parties = {}
    for party in _objects(release, "parties"):
        key = _text(party.get("id"), "party ID", required=True)
        if key in parties:
            raise CollectorError("Duplicate party ID within a release")
        roles = party.get("roles") or []
        if not isinstance(roles, list) or any(not isinstance(role, str) for role in roles):
            raise CollectorError("Party roles must be strings")
        parties[key] = dict(release_pk=pk, local_id=key, name=_text(party.get("name"), "party name"),
                            roles=roles, reference_only=False, payload=party)

    def ensure_party(reference: dict) -> str:
        key = _text(reference.get("id"), "party reference ID", required=True)
        if key not in parties:
            parties[key] = dict(release_pk=pk, local_id=key, name=_text(reference.get("name"), "party name"),
                                roles=[], reference_only=True, payload=reference)
        return key

    buyer = _object(release, "buyer")
    buyer_id = ensure_party(buyer) if buyer.get("id") is not None else None
    awards = _objects(release, "awards")
    contracts = _objects(release, "contracts")
    for award in awards:
        for supplier in _objects(award, "suppliers"):
            ensure_party(supplier)
    for party in parties.values():
        connection.execute(insert(Party).values(**party))
        payload = party["payload"]
        identifiers = []
        if isinstance(payload.get("identifier"), dict):
            identifiers.append((True, payload["identifier"]))
        identifiers.extend((False, item) for item in _objects(payload, "additionalIdentifiers"))
        seen = set()
        for primary, identifier in identifiers:
            scheme, number = identifier.get("scheme"), identifier.get("id")
            if not isinstance(scheme, str) or not scheme.strip() or not isinstance(number, str) or not number.strip():
                continue  # An incomplete optional identifier is missing, not an invented entity.
            if (scheme, number) not in seen:
                connection.execute(insert(PartyIdentifier).values(release_pk=pk,party_id=party["local_id"],
                    scheme=scheme,identifier=number,is_primary=primary))
                seen.add((scheme, number))
    if buyer_id is not None:
        connection.execute(insert(Buyer).values(release_pk=pk, party_id=buyer_id))
    if release.get("tender") is not None:
        tender = _object(release, "tender")
        connection.execute(insert(Tender).values(release_pk=pk,title=_text(tender.get("title"), "tender title"),
                                                 payload=tender, **_money(tender)))
    actual_awards = set()
    for award in awards:
        award_id = local_key(award.get("id"))
        connection.execute(insert(Award).values(release_pk=pk, local_id=award_id,
            status=_text(award.get("status"), "award status"), payload=award, **_money(award)))
        actual_awards.add(award_id)
        for supplier in _objects(award, "suppliers"):
            connection.execute(pg_insert(AwardSupplier).values(release_pk=pk,award_id=award_id,
                party_id=supplier["id"]).on_conflict_do_nothing())
    for contract in contracts:
        award_id = local_key(contract["awardID"]) if contract.get("awardID") is not None else None
        if award_id is not None and award_id not in actual_awards:
            connection.execute(insert(Award).values(release_pk=pk,local_id=award_id,reference_only=True,payload={}))
            actual_awards.add(award_id)
        period = _object(contract, "period")
        connection.execute(insert(Contract).values(release_pk=pk,local_id=local_key(contract.get("id")),
            award_id=award_id,status=_text(contract.get("status"), "contract status"),
            start_date=_date(period.get("startDate"), "contract start"),
            end_date=_date(period.get("endDate"), "contract end"),
            date_signed=_date(contract.get("dateSigned"), "date signed"),payload=contract,**_money(contract)))


def _import_release(engine, source: SavedResponse, location: str, release: dict) -> str:
    digest = payload_hash(release)
    with engine.begin() as connection:
        source_values = dict(source_url=source.source_url,retrieved_at=source.retrieved_at,
            body_sha256=source.sha256,byte_count=source.byte_count,raw_file=str(source.path.resolve()))
        source_pk = connection.scalar(pg_insert(SourceResponse).values(**source_values)
            .on_conflict_do_nothing().returning(SourceResponse.id))
        if source_pk is None:
            source_pk = connection.scalar(select(SourceResponse.id).where(
                SourceResponse.source_url==source.source_url,SourceResponse.retrieved_at==source.retrieved_at,
                SourceResponse.body_sha256==source.sha256))
        connection.execute(pg_insert(Process).values(ocid=release["ocid"]).on_conflict_do_nothing())
        pk = connection.scalar(pg_insert(Release).values(ocid=release["ocid"],release_id=release["id"],
            published_at=_date(release["date"], "release date", required=True),tags=release["tag"],
            payload=release,payload_sha256=digest).on_conflict_do_nothing().returning(Release.id))
        result = "inserted"
        if pk is None:
            existing = connection.execute(select(Release.id, Release.payload_sha256).where(
                Release.ocid==release["ocid"],Release.release_id==release["id"])).one()
            pk = existing.id
            if existing.payload_sha256 != digest:
                connection.execute(pg_insert(ReleaseConflict).values(release_pk=pk,response_id=source_pk,
                    location=location,incoming_sha256=digest,incoming_payload=release).on_conflict_do_nothing())
                return "conflicting"
            result = "skipped"
        else:
            _insert_relations(connection, pk, release)
        connection.execute(pg_insert(ReleaseSource).values(release_pk=pk,response_id=source_pk,
                                                          location=location).on_conflict_do_nothing())
        return result


def ingest_collection(engine, path: Path) -> dict:
    report = {"inserted": 0, "skipped": 0, "conflicting": 0, "failed": 0,
              "failed_inputs": 0, "errors": [], "source_runs": []}
    for source in _sources(Path(path), report):
        try:
            for location, release, expected_ocid in _entries(source.package):
                try:
                    wrapper = {"uri":source.package["uri"],"version":source.package["version"],"releases":[release]}
                    validate_package(exact_json(wrapper).encode(), expected_ocid=expected_ocid)
                    outcome = _import_release(engine, source, location, release)
                    report[outcome] += 1
                except (CollectorError, ValueError, SQLAlchemyError) as error:
                    report["failed"] += 1
                    if isinstance(error, SQLAlchemyError):
                        original = getattr(error, "orig", None)
                        detail = f"Database transaction rolled back ({getattr(original, 'sqlstate', type(error).__name__)})"
                    else:
                        detail = str(error)
                    report["errors"].append({"source":str(source.path),"location":location,"error":detail})
        except CollectorError as error:
            report["failed_inputs"] += 1
            report["errors"].append({"source":str(source.path),"error":str(error)})
    return report


def database_counts(engine) -> dict[str, int]:
    with engine.connect() as connection:
        return {name: connection.scalar(select(func.count()).select_from(table))
                for name, table in sorted(Base.metadata.tables.items())}
