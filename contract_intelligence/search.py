"""Versioned procurement documents and currency-aware PostgreSQL search."""

from datetime import datetime
from decimal import Decimal
import hashlib
import json
import re

from sqlalchemy import select, delete, func, or_
from sqlalchemy.dialects.postgresql import insert
from .database import exact_json
from .history import reconstruct, timestamp
from .models import SearchDocument as D, Release


def _date(value):
    if not value:
        return None
    try:
        return timestamp(value)
    except (ValueError, TypeError):
        return None


def _text(value):
    # Source descriptions contain HTML. Treat it as plain untrusted text everywhere.
    import html
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]*>', ' ', str(value or '')))).strip()


def documents(releases):
    if not releases:
        return []
    dates = sorted({r['date'] for r in releases}, key=timestamp)
    result = []
    for index, date in enumerate(dates):
        history = reconstruct(releases, date)
        state = history['state']
        tender = state.get('tender') or {}
        parties = {str(p['id']): p for p in state.get('parties', []) if 'id' in p}
        awards = {json.dumps(a['id']): a for a in state.get('awards', []) if 'id' in a}
        contracts = state.get('contracts') or []
        items = [('contract', c) for c in contracts] or [('award', a) for a in awards.values()] or [('tender', tender)]
        for kind, item in items:
            local_id = json.dumps(item.get('id', 'tender'))
            award = awards.get(json.dumps(item.get('awardID')), {}) if kind == 'contract' else item if kind == 'award' else {}
            suppliers = [parties.get(str(s.get('id')), s).get('name') or s.get('name') for s in award.get('suppliers', [])]
            suppliers = sorted({name for name in suppliers if name})
            buyer = state.get('buyer') or {}
            buyer_name = parties.get(str(buyer.get('id')), buyer).get('name') or buyer.get('name')
            title = _text(item.get('title') or tender.get('title') or 'Untitled procurement')
            categories = set()
            for entry in (tender.get('items') or []) + (award.get('items') or []) + (item.get('items') or []):
                for classification in [entry.get('classification') or {}] + (entry.get('additionalClassifications') or []):
                    categories.update(str(classification[k]) for k in ('id', 'description') if classification.get(k))
            categories.update(str(v) for v in tender.get('additionalProcurementCategories') or [])
            value = item.get('value') or {}
            amount = value.get('amount')
            if isinstance(amount, bool) or not isinstance(amount, (int, Decimal)):
                amount = None
            period = item.get('period') or {}
            body = '\n'.join(filter(None, [title, _text(item.get('description')), _text(tender.get('description')),
                                           buyer_name, ' '.join(suppliers), ' '.join(sorted(categories))]))
            doc_id = hashlib.sha256(exact_json([state['ocid'], kind, local_id, timestamp(date).isoformat()]).encode()).hexdigest()
            # Include evidence and content in the fingerprint; re-embedding checks this exact version.
            payload = {'record': item, 'buyer': buyer, 'supplier_names': suppliers,
                       'warnings': history['warnings'], 'value_kind': kind,
                       'value_note': 'Contract amount' if kind == 'contract' else 'Award amount' if kind == 'award' else 'Estimated tender amount'}
            content_hash = hashlib.sha256(exact_json([body, payload, history['evidence']]).encode()).hexdigest()
            result.append(dict(id=doc_id, ocid=state['ocid'], local_id=local_id, kind=kind,
                valid_from=timestamp(date), valid_to=timestamp(dates[index + 1]) if index + 1 < len(dates) else None,
                title=title, body=body, buyer_name=buyer_name, supplier_names=suppliers, categories=sorted(categories),
                amount=amount, currency=value.get('currency'), start_date=_date(period.get('startDate')),
                end_date=_date(period.get('endDate')), payload=payload, evidence=history['evidence'],
                release_ids=history['release_ids'], content_sha256=content_hash))
    return result


def build_index(engine) -> dict:
    with engine.begin() as connection:
        releases = connection.execute(select(Release.ocid, Release.payload).order_by(Release.ocid)).all()
        groups = {}
        for ocid, payload in releases:
            groups.setdefault(ocid, []).append(payload)
        ids, count = [], 0
        for group in groups.values():
            for document in documents(group):
                ids.append(document['id'])
                count += 1
                connection.execute(insert(D).values(**document).on_conflict_do_update(index_elements=['id'],
                    set_={key: value for key, value in document.items() if key != 'id'}))
        connection.execute(delete(D).where(D.id.not_in(ids)))
    return {'processes': len(groups), 'document_versions': count}


def conditions(*, as_of=None, buyer=None, supplier=None, category=None, currency=None,
               min_value=None, max_value=None, published_from=None, published_to=None,
               end_from=None, end_to=None, start_from=None, start_to=None, kind=None):
    filters = [D.valid_to.is_(None)]
    if as_of:
        cutoff = timestamp(as_of)
        filters = [D.valid_from <= cutoff, or_(D.valid_to.is_(None), D.valid_to > cutoff)]
    if (min_value is not None or max_value is not None) and not currency:
        raise ValueError('Monetary filters require an explicit currency')
    if currency and not re.fullmatch('[A-Z]{3}', currency):
        raise ValueError('Currency must be three uppercase letters')
    if min_value is not None and max_value is not None and min_value > max_value:
        raise ValueError('Minimum value exceeds maximum value')
    for value, column in ((buyer, D.buyer_name), (category, func.array_to_string(D.categories, ' ')),
                          (supplier, func.array_to_string(D.supplier_names, ' '))):
        if value:
            escaped = value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            filters.append(column.ilike('%' + escaped + '%', escape='\\'))
    if currency:
        filters.append(D.currency == currency)
    if kind:
        if kind not in ('contract', 'award', 'tender'):
            raise ValueError('Unknown value kind')
        filters.append(D.kind == kind)
    for value, comparison in ((min_value, D.amount.__ge__), (max_value, D.amount.__le__)):
        if value is not None:
            filters.append(comparison(value))
    for lower, upper, column in ((published_from, published_to, D.valid_from), (end_from, end_to, D.end_date),
                                  (start_from, start_to, D.start_date)):
        if lower and upper and timestamp(lower) > timestamp(upper):
            raise ValueError('Date range is reversed')
        if lower:
            filters.append(column >= timestamp(lower))
        if upper:
            filters.append(column <= timestamp(upper))
    return filters


def search(engine, query='', *, limit=20, offset=0, **filters):
    if not 1 <= limit <= 100 or not 0 <= offset <= 10000 or len(query) > 1000:
        raise ValueError('Search limits exceeded')
    where = conditions(**filters)
    rank = func.ts_rank_cd(D.search_vector, func.websearch_to_tsquery('english', query)) if query.strip() else None
    if rank is not None:
        where.append(D.search_vector.op('@@')(func.websearch_to_tsquery('english', query)))
    statement = select(D.__table__).where(*where)
    if rank is not None:
        statement = statement.order_by(rank.desc())
    statement = statement.order_by(D.valid_from.desc(), D.id).limit(limit).offset(offset)
    with engine.connect() as connection:
        total = connection.scalar(select(func.count()).select_from(D).where(*where))
        rows = connection.execute(statement).mappings().all()
    return {'total': total, 'limit': limit, 'offset': offset,
            'results': [{k: v for k, v in row.items() if k != 'search_vector'} for row in rows],
            'coverage': 'Collected publications only; end dates do not imply future tenders.'}
