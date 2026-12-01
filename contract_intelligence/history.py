"""Evidence-backed core OCDS merge; extension arrays are explicitly uncertain."""

from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

RULES = json.loads(Path(__file__).with_name('merge_rules.json').read_text())['arrays']
COVERAGE = 'Only collected releases are available; missing earlier notices cannot be reconstructed.'


def timestamp(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Publication timestamps must include a timezone')
    return result


def _key(value):
    # Keep string and numeric local identifiers distinct, as ingestion does.
    return json.dumps(value, ensure_ascii=True, sort_keys=True)


def reconstruct(releases: list[dict], as_of: str | None = None) -> dict:
    cutoff = timestamp(as_of) if as_of else None
    eligible = [r for r in releases if cutoff is None or timestamp(r['date']) <= cutoff]
    eligible.sort(key=lambda r: (timestamp(r['date']), r['id']))
    state, evidence, changes, warnings, seen = {}, {}, [], {COVERAGE}, {}

    def forget(path):
        for key in list(evidence):
            if key == path or key.startswith(path + '/'):
                del evidence[key]

    def merge(old, new, path, schema_path, release):
        if isinstance(new, dict):
            result = deepcopy(old) if isinstance(old, dict) else {}
            for key, value in new.items():
                child = path + '/' + key.replace('~', '~0').replace('/', '~1')
                if value is None:
                    if key in result:
                        changes.append({'path': child, 'before': deepcopy(result[key]), 'after': None,
                                        'release_id': release['id'], 'published_at': release['date']})
                    result.pop(key, None)
                    forget(child)
                    evidence[child] = release['id']  # Explicit withdrawal is also evidence.
                else:
                    result[key] = merge(result.get(key), value, child, schema_path + '/' + key, release)
            return result
        if isinstance(new, list) and RULES.get(schema_path) == 'id':
            result = deepcopy(old) if isinstance(old, list) else []
            for item in new:
                if not isinstance(item, dict) or 'id' not in item:
                    raise ValueError(f'Identifier array has an item without id: {schema_path}')
                identity = _key(item['id'])
                index = next((i for i, v in enumerate(result) if _key(v.get('id')) == identity), len(result))
                previous = result[index] if index < len(result) else {}
                merged = merge(previous, item, path + '/@' + identity, schema_path + '/*', release)
                if index == len(result):
                    result.append(merged)
                else:
                    result[index] = merged
            return result
        if isinstance(new, list) and schema_path not in RULES:
            warnings.add(f'Unknown extension array replaced as a whole: {schema_path}')
        if old != new:
            changes.append({'path': path, 'before': deepcopy(old), 'after': deepcopy(new),
                            'release_id': release['id'], 'published_at': release['date']})
        forget(path)
        evidence[path] = release['id']
        return deepcopy(new)

    ocids = {r['ocid'] for r in eligible}
    if len(ocids) > 1:
        raise ValueError('Cannot reconstruct releases from different processes')
    previous_date = None
    for release in eligible:
        identity = (release['ocid'], release['id'])
        if identity in seen:
            if seen[identity] != release:
                raise ValueError('Conflicting payloads for one release identity')
            continue
        seen[identity] = release
        date = timestamp(release['date'])
        if date == previous_date:
            warnings.add('Equal publication timestamps ordered by release ID; relative chronology is uncertain.')
        previous_date = date
        state = merge(state, release, '', '', release)
    return {'state': state, 'evidence': evidence, 'changes': changes,
            'release_ids': [identity[1] for identity in seen], 'warnings': sorted(warnings),
            'as_of': as_of, 'coverage_complete': False}


def process_history(engine, ocid: str, as_of: str | None = None) -> dict:
    from sqlalchemy import select
    from .models import Release, ReleaseSource, SourceResponse, ReleaseConflict
    with engine.connect() as connection:
        releases = connection.execute(select(Release.payload).where(Release.ocid == ocid)).scalars().all()
        result = reconstruct(releases, as_of)
        result['ocid'] = ocid
        rows = connection.execute(select(Release.release_id, SourceResponse.source_url,
            SourceResponse.body_sha256, ReleaseSource.location)
            .join(ReleaseSource, ReleaseSource.release_pk == Release.id)
            .join(SourceResponse, SourceResponse.id == ReleaseSource.response_id)
            .where(Release.ocid == ocid)).mappings()
        result['sources'] = [dict(row) for row in rows if row['release_id'] in result['release_ids']]
        conflicts = connection.execute(select(ReleaseConflict.release_pk).join(Release,
            Release.id == ReleaseConflict.release_pk).where(Release.ocid == ocid)).first()
        if conflicts:
            result['warnings'].append('Conflicting captures exist; immutable first-seen payloads are used.')
    return result
