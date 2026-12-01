"""Conservative, inspectable matching; scores are similarities, not probabilities."""

import re
import unicodedata
from rapidfuzz.fuzz import ratio


def company_number(party: dict) -> str | None:
    values = [party.get('identifier')] + (party.get('additionalIdentifiers') or [])
    numbers = set()
    for item in values:
        if not isinstance(item, dict) or item.get('scheme') != 'GB-COH':
            continue
        number = str(item.get('id', '')).strip().upper()
        if number.isdigit() and len(number) <= 8:
            number = number.zfill(8)
        if re.fullmatch(r'(?:[0-9]{8}|[A-Z]{2}[0-9]{6})', number):
            numbers.add(number)
    return next(iter(numbers)) if len(numbers) == 1 else None


def normalise_name(name: str) -> str:
    words = re.findall(r'[a-z0-9]+', unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower())
    if words and words[-1] == 'limited':
        words[-1] = 'ltd'
    return ' '.join(words)


def postcode(party: dict) -> str:
    address = party.get('address') or {}
    return re.sub(r'\s+', '', str(address.get('postalCode') or '')).upper()


def match_pair(left: dict, right: dict) -> dict:
    a, b = company_number(left), company_number(right)
    names = normalise_name(left.get('name') or ''), normalise_name(right.get('name') or '')
    same_postcode = bool(postcode(left) and len(postcode(left)) >= 5 and postcode(left) == postcode(right))
    score = ratio(*names) if all(names) else 0
    evidence = {'left_company_number': a, 'right_company_number': b,
                'normalised_names': list(names), 'same_postcode': same_postcode,
                'name_similarity': score, 'externally_verified': False}
    decision, method, reason = 'abstain', 'insufficient_evidence', 'Names alone do not establish legal identity.'
    if a and b:
        if a == b:
            decision, method, reason = 'match', 'exact_source_company_number', 'Same source-declared GB-COH identifier; not externally verified.'
        else:
            method, reason = 'conflicting_identifiers', 'Different company numbers override name similarity.'
    elif any(names) and all(names) and same_postcode:
        # One known and one missing number can be a candidate, never an automatic legal verification.
        if names[0] == names[1]:
            decision, method, reason = 'candidate', 'normalised_name_and_postcode', 'Review corroborated name and postcode.'
        elif score >= 94:
            decision, method, reason = 'candidate', 'fuzzy_name_and_postcode', 'Review similar names at the same postcode.'
    return {'decision': decision, 'method': method, 'reason': reason, 'evidence': evidence}


def resolve_suppliers(engine) -> dict:
    from sqlalchemy import select
    from sqlalchemy.dialects.postgresql import insert
    from .models import Party, AwardSupplier, SupplierEntity, SupplierAlias
    inserted = abstained = 0
    # Derived aliases can be rebuilt; immutable source observations are never changed.
    with engine.begin() as connection:
        rows = connection.execute(select(Party).where(
            Party.roles.contains(['supplier']) | select(AwardSupplier.party_id).where(
                AwardSupplier.release_pk == Party.release_pk, AwardSupplier.party_id == Party.local_id).exists()
        )).mappings().all()
        for party in rows:
            number = company_number(party['payload'])
            entity_id = None
            if number:
                connection.execute(insert(SupplierEntity).values(company_number=number, verified=False)
                    .on_conflict_do_nothing(index_elements=['company_number']))
                entity_id = connection.scalar(select(SupplierEntity.id).where(SupplierEntity.company_number == number))
                inserted += 1
            else:
                abstained += 1
            connection.execute(insert(SupplierAlias).values(release_pk=party['release_pk'], party_id=party['local_id'],
                entity_id=entity_id, original_name=party['name'], method='exact_source_company_number' if number else 'abstain',
                evidence={'company_number': number, 'externally_verified': False,
                          'reason': 'Source GB-COH identity' if number else 'No unambiguous GB-COH number; retained separately.'})
                .on_conflict_do_update(index_elements=['release_pk', 'party_id'], set_={
                    'entity_id': entity_id, 'method': 'exact_source_company_number' if number else 'abstain',
                    'evidence': {'company_number': number, 'externally_verified': False,
                                 'reason': 'Source GB-COH identity' if number else 'No unambiguous GB-COH number; retained separately.'}}))
    return {'supplier_observations': len(rows), 'source_identifier_associations': inserted, 'abstained': abstained,
            'external_verification': 'not performed; Companies House credentials are optional'}
