"""Deterministic vector tests use labelled synthetic vectors, not model-quality claims."""
from unittest import TestCase, skipUnless
from contract_intelligence.retrieval import reciprocal_rank_fusion, embed_documents, retrieve
from .postgres_case import DATABASE_TESTS, PostgreSQLCase
from .test_search import seed_search


class SyntheticEncoder:
    def encode(self, texts):
        return [[1.0] + [0.0] * 383 for _ in texts]


class FusionTests(TestCase):
    def test_shared_documents_promoted_and_ties_stable(self):
        self.assertEqual(reciprocal_rank_fusion([['a', 'b'], ['b', 'c']]), ['b', 'a', 'c'])
        self.assertEqual(reciprocal_rank_fusion([['a', 'a'], []]), ['a'])


@skipUnless(DATABASE_TESTS, 'Set CI_RUN_DB_TESTS=1')
class VectorTests(PostgreSQLCase):
    def setUp(self):
        super().setUp()
        seed_search(self)

    def test_pgvector_repeat_embedding_and_history_filters(self):
        encoder = SyntheticEncoder()
        self.assertEqual(embed_documents(self.engine, embedder=encoder)['embedded'], 4)
        self.assertEqual(embed_documents(self.engine, embedder=encoder)['embedded'], 0)
        result = retrieve(self.engine, 'hosting', mode='hybrid', embedder=encoder)
        self.assertEqual(result['total'], 2)
        historic = retrieve(self.engine, 'hosting', mode='semantic', embedder=encoder, as_of='2026-01-15T00:00:00Z')
        self.assertEqual(len(historic['results']), 2)
        self.assertTrue(all(str(r['valid_from']).startswith('2026-01') for r in historic['results']))

    def test_stale_embeddings_not_retrieved(self):
        from sqlalchemy import update
        from contract_intelligence.models import SearchDocument
        encoder = SyntheticEncoder()
        embed_documents(self.engine, embedder=encoder)
        with self.engine.begin() as c:
            c.execute(update(SearchDocument).values(content_sha256='b'*64))
        self.assertEqual(retrieve(self.engine, 'hosting', mode='semantic', embedder=encoder)['total'], 0)
        self.assertEqual(embed_documents(self.engine, embedder=encoder)['embedded'], 4)
