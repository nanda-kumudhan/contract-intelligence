"""Explicitly synthetic examples; these do not measure real-company accuracy."""
from unittest import TestCase, skipUnless
from contract_intelligence.matching import match_pair, company_number, resolve_suppliers
from .postgres_case import PostgreSQLCase, DATABASE_TESTS


def party(name='Example Systems Ltd', number=None, post='AB1 2CD'):
    result = {'name': name, 'address': {'postalCode': post}}
    if number:
        result['identifier'] = {'scheme': 'GB-COH', 'id': number}
    return result


class MatchingTests(TestCase):
    def test_exact_identifiers_preserve_unverified_status(self):
        result = match_pair(party(number='12345'), party('Different alias', '00012345'))
        self.assertEqual(result['decision'], 'match')
        self.assertFalse(result['evidence']['externally_verified'])

    def test_conflicting_identifiers_abstain_despite_same_name(self):
        self.assertEqual(match_pair(party(number='1'), party(number='2'))['decision'], 'abstain')

    def test_name_and_postcode_only_candidate(self):
        self.assertEqual(match_pair(party(), party('EXAMPLE SYSTEMS LIMITED'))['decision'], 'candidate')
        self.assertEqual(match_pair(party(), party(post='XY1 2ZZ'))['decision'], 'abstain')

    def test_fuzzy_with_postcode_is_reviewable_not_merge(self):
        result = match_pair(party('Example Technology Services Ltd'), party('Example Technology Service Ltd'))
        self.assertEqual(result['method'], 'fuzzy_name_and_postcode')
        self.assertEqual(result['decision'], 'candidate')

    def test_missing_or_ambiguous_identifiers(self):
        self.assertEqual(match_pair({}, {})['decision'], 'abstain')
        ambiguous = party(number='1')
        ambiguous['additionalIdentifiers'] = [{'scheme': 'GB-COH', 'id': '2'}]
        self.assertIsNone(company_number(ambiguous))
        self.assertIsNone(company_number({'identifier': {'scheme': 'GB-FTS', 'id': '1234'}}))

    def test_subsidiaries_are_not_merged_by_similar_names(self):
        self.assertEqual(match_pair(party('Example Group Ltd', '1'), party('Example Subsidiary Ltd', '2'))['decision'], 'abstain')


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1')
class MatchingDatabaseTests(PostgreSQLCase):
    def test_associations_preserve_sources_and_are_repeatable(self):
        from sqlalchemy import insert, select, func
        from contract_intelligence.models import Process, Release, Party, SupplierEntity, SupplierAlias
        from datetime import datetime, timezone
        with self.engine.begin() as c:
            c.execute(insert(Process).values(ocid='synthetic'))
            pk = c.scalar(insert(Release).values(ocid='synthetic', release_id='1', published_at=datetime.now(timezone.utc),
                tags=['award'], payload={}, payload_sha256='a'*64).returning(Release.id))
            for name, number, local_id in [('Example Ltd', '1', 'p1'), ('EXAMPLE LIMITED', '1', 'p2'), ('Unknown', None, 'p3')]:
                c.execute(insert(Party).values(release_pk=pk, local_id=local_id, name=name, roles=['supplier'],
                    payload=party(name, number), reference_only=False))
        first = resolve_suppliers(self.engine)
        self.assertEqual(first['abstained'], 1)
        self.assertEqual(first, resolve_suppliers(self.engine))
        with self.engine.connect() as c:
            self.assertEqual(c.scalar(select(func.count()).select_from(SupplierEntity)), 1)
            self.assertEqual(c.scalar(select(func.count()).select_from(SupplierAlias)), 3)
            self.assertEqual(c.scalar(select(func.count()).select_from(Party)), 3)


class CompaniesHouseTests(TestCase):
    def test_missing_credentials_do_not_request(self):
        from contract_intelligence.companies_house import CompaniesHouseClient
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as directory, patch.dict('os.environ', {}, clear=True):
            client = CompaniesHouseClient(cache=directory)
            with patch.object(client.opener, 'open') as request, self.assertRaises(ValueError):
                client.profile('00000001')
            request.assert_not_called()

    def test_profile_identity_cache_and_hash(self):
        from contract_intelligence.companies_house import CompaniesHouseClient
        from tempfile import TemporaryDirectory
        from unittest.mock import patch, MagicMock
        import hashlib
        raw = b'{"company_number":"00000001","company_name":"Synthetic Ltd"}'
        response = MagicMock()
        response.__enter__.return_value.read.return_value = raw
        with TemporaryDirectory() as directory:
            client = CompaniesHouseClient(key='synthetic', cache=directory)
            with patch.object(client.opener, 'open', return_value=response) as request:
                first = client.profile('00000001')
                self.assertEqual(first['sha256'], hashlib.sha256(raw).hexdigest())
                self.assertEqual(first, client.profile('00000001'))
                self.assertEqual(request.call_count, 1)
