"""Bounded CPU embeddings, pgvector cosine search and reciprocal rank fusion."""
from functools import lru_cache
import os
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from .models import SearchDocument as D, DocumentEmbedding as E
from .search import search, conditions

MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
REVISION = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'


class Embedder:
    def __init__(self, *, local_only=True):
        import torch
        from sentence_transformers import SentenceTransformer
        torch.set_num_threads(4)
        self.model = SentenceTransformer(MODEL, revision=REVISION, device='cpu',
            trust_remote_code=False, local_files_only=local_only,
            cache_folder=str(Path(os.getenv('HF_HOME', '.cache/huggingface')) / 'hub'), model_kwargs={'use_safetensors': True})
        if self.model.get_embedding_dimension() != 384:
            raise ValueError('Unexpected model embedding dimensions')

    def encode(self, texts):
        return self.model.encode(texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False).tolist()


@lru_cache(maxsize=1)
def local_embedder():
    return Embedder(local_only=True)


def embedding_text(document):
    prefix = '\n'.join([document['title'], document['buyer_name'] or '',
                        ' '.join(document['supplier_names']), ' '.join(document['categories'])])
    return prefix + '\n' + document['body'][:3000]


def embed_documents(engine, *, max_documents=1000, batch_size=16, embedder=None):
    if not 1 <= max_documents <= 10000 or not 1 <= batch_size <= 64:
        raise ValueError('Embedding bounds exceeded')
    with engine.connect() as c:
        candidates = c.execute(select(D.__table__).outerjoin(E, E.document_id == D.id).where(
            (E.document_id.is_(None)) | (E.content_sha256 != D.content_sha256) |
            (E.model_revision != REVISION) | (E.model_name != MODEL)).order_by(D.id).limit(max_documents)).mappings().all()
    if not candidates:
        return {'embedded': 0, 'model': MODEL, 'revision': REVISION, 'dimensions': 384}
    encoder = embedder or Embedder(local_only=False)
    count = 0
    for offset in range(0, len(candidates), batch_size):
        batch = candidates[offset:offset + batch_size]
        vectors = encoder.encode([embedding_text(d) for d in batch])
        if len(vectors) != len(batch):
            raise ValueError('Embedding batch size mismatch')
        with engine.begin() as c:
            for document, vector in zip(batch, vectors, strict=True):
                if len(vector) != 384:
                    raise ValueError('Invalid embedding dimensions')
                values = dict(document_id=document['id'], model_name=MODEL, model_revision=REVISION,
                              content_sha256=document['content_sha256'], embedding=vector)
                c.execute(insert(E).values(**values).on_conflict_do_update(index_elements=['document_id'], set_=values))
                count += 1
    return {'embedded': count, 'model': MODEL, 'revision': REVISION, 'dimensions': 384}


def vector_search(engine, query, *, limit=100, embedder=None, **filters):
    vector = (embedder or local_embedder()).encode([query])[0]
    with engine.connect() as c:
        rows = c.execute(select(D.__table__).join(E, E.document_id == D.id).where(
            *conditions(**filters), E.model_name == MODEL, E.model_revision == REVISION,
            E.content_sha256 == D.content_sha256).order_by(E.embedding.cosine_distance(vector), D.id)
            .limit(limit)).mappings().all()
    return [{k: v for k, v in r.items() if k != 'search_vector'} for r in rows]


def reciprocal_rank_fusion(rankings, k=60):
    scores = {}
    for ranking in rankings:
        seen = set()
        for rank, identity in enumerate(ranking, 1):
            if identity not in seen:
                scores[identity] = scores.get(identity, 0) + 1 / (k + rank)
                seen.add(identity)
    return sorted(scores, key=lambda identity: (-scores[identity], identity))


def retrieve(engine, query='', *, mode='keyword', limit=20, offset=0, embedder=None, **filters):
    if mode == 'keyword' or not query.strip():
        return {**search(engine, query, limit=limit, offset=offset, **filters), 'mode': 'keyword'}
    if mode not in ('semantic', 'hybrid') or len(query) > 1000 or not 1 <= limit <= 100 or not 0 <= offset <= 900:
        raise ValueError('Invalid retrieval mode or bounds (semantic pagination ends at 1,000 candidates)')
    semantic = vector_search(engine, query, limit=1000, embedder=embedder, **filters)
    keyword = search(engine, query, limit=100, **filters)['results'] if mode == 'hybrid' else []
    rows = {r['id']: r for r in keyword + semantic}
    ranked = reciprocal_rank_fusion([[r['id'] for r in group] for group in [keyword, semantic]]) if mode == 'hybrid' else [r['id'] for r in semantic]
    return {'mode': mode, 'total': len(ranked), 'total_is_bounded': True, 'limit': limit, 'offset': offset,
            'results': [rows[identity] for identity in ranked[offset:offset + limit]],
            'coverage': 'Collected evidence only; semantic candidates capped at 1,000; keyword fusion candidates capped at 100.'}
