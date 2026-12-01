"""Local research API. Routes delegate to shared history, search and evidence code."""

from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
import os

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from pydantic import BaseModel, Field, AwareDatetime, ConfigDict
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError
from .database import make_engine
from .history import process_history
from .models import SearchDocument as D, SupplierEntity, SupplierAlias, Release, Party
from .retrieval import retrieve
from .search import conditions
from .answers import answer_question, configured_provider, evidence_for


class SearchParams(BaseModel):
    model_config = ConfigDict(extra='forbid')
    q: str = Field(default='', max_length=1000)
    mode: Literal['keyword', 'semantic', 'hybrid'] = 'keyword'
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=10000)
    as_of: AwareDatetime | None = None
    buyer: str | None = Field(default=None, max_length=200)
    supplier: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=200)
    currency: str | None = Field(default=None, pattern='^[A-Z]{3}$')
    min_value: Decimal | None = Field(default=None, allow_inf_nan=False)
    max_value: Decimal | None = Field(default=None, allow_inf_nan=False)
    kind: Literal['contract', 'award', 'tender'] | None = None
    published_from: AwareDatetime | None = None
    published_to: AwareDatetime | None = None
    start_from: AwareDatetime | None = None
    start_to: AwareDatetime | None = None
    end_from: AwareDatetime | None = None
    end_to: AwareDatetime | None = None

    def filters(self):
        values = self.model_dump(exclude={'q', 'mode', 'limit', 'offset'}, exclude_none=True)
        return {key: value.isoformat() if isinstance(value, datetime) else value for key, value in values.items()}


class Document(BaseModel):
    id: str
    ocid: str
    local_id: str
    kind: Literal['contract', 'award', 'tender']
    title: str
    body: str
    buyer_name: str | None
    supplier_names: list[str]
    categories: list[str]
    amount: Decimal | None
    currency: str | None
    start_date: datetime | None
    end_date: datetime | None
    valid_from: datetime
    valid_to: datetime | None
    payload: dict[str, Any]
    evidence: dict[str, Any]
    release_ids: list[str]
    content_sha256: str


class SearchResponse(BaseModel):
    mode: str
    total: int
    total_is_bounded: bool = False
    limit: int
    offset: int
    results: list[Document]
    coverage: str


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=1000)
    search: SearchParams = Field(default_factory=SearchParams)


class HealthResponse(BaseModel):
    status: Literal['ok']
    generation_configured: bool


class DocumentResponse(Document):
    sources: list[dict[str, Any]]


class HistoryResponse(BaseModel):
    ocid: str
    state: dict[str, Any]
    evidence: dict[str, str]
    changes: list[dict[str, Any]]
    release_ids: list[str]
    sources: list[dict[str, Any]]
    warnings: list[str]
    as_of: str | None
    coverage_complete: Literal[False]


class SupplierListResponse(BaseModel):
    results: list[dict[str, Any]]
    note: str


class SupplierResponse(BaseModel):
    id: int
    company_number: str
    verified: bool
    aliases: list[dict[str, Any]]
    note: str


class AggregateGroup(BaseModel):
    kind: Literal['contract', 'award', 'tender']
    currency: str | None
    documents: int
    with_net_amount: int
    net_amount_total: Decimal | None


class AggregateResponse(BaseModel):
    groups: list[AggregateGroup]
    basis: str


class AnswerResponse(BaseModel):
    mode: Literal['retrieval_only', 'generated', 'abstained']
    question: str
    claims: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    uncertainty: str
    citation_validation: Literal['not_applicable', 'references_exist']
    entailment_verified: Literal[False]
    reason: str


def public(value, status=200):
    # Decimal amounts remain exact decimal strings, including inside source payloads.
    return JSONResponse(jsonable_encoder(value, custom_encoder={Decimal: str}), status_code=status)


def create_app(engine=None):
    owned = engine is None
    engine = engine or make_engine()

    @asynccontextmanager
    async def lifespan(app):
        yield
        if owned:
            engine.dispose()

    app = FastAPI(title='Contract Intelligence', version='0.2.0', lifespan=lifespan,
                  description='Research collected UK procurement publications. Coverage is incomplete; end dates do not predict tenders.')
    app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
                       allow_methods=['GET', 'POST'], allow_headers=['Content-Type'])

    @app.exception_handler(ValueError)
    async def invalid_input(request: Request, error: ValueError):
        return public({'detail': str(error)}, 422)

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request: Request, error: SQLAlchemyError):
        return public({'detail': 'Database unavailable or query failed. Check the local service and migrations.'}, 503)

    @app.get('/api/health', response_model=HealthResponse)
    def health():
        with engine.connect() as connection:
            connection.exec_driver_sql('SELECT 1')
        return {'status': 'ok', 'generation_configured': bool(os.getenv('CI_LLM_URL') and os.getenv('CI_LLM_MODEL'))}

    @app.get('/api/search', response_model=SearchResponse)
    def procurement_search(params: Annotated[SearchParams, Query()]):
        try:
            return retrieve(engine, params.q, mode=params.mode, limit=params.limit,
                            offset=params.offset, **params.filters())
        except (OSError, ImportError):
            raise HTTPException(503, 'Semantic model unavailable. Run the embedding command or use keyword search.') from None

    @app.get('/api/documents/{document_id}', response_model=DocumentResponse)
    def document(document_id: str):
        with engine.connect() as c:
            row = c.execute(select(D.__table__).where(D.id == document_id)).mappings().first()
        if row is None:
            raise HTTPException(404, 'Document not found')
        data = {k: v for k, v in row.items() if k != 'search_vector'}
        data['sources'] = evidence_for(engine, [data])[0]['sources']
        return data

    @app.get('/api/processes/{ocid}/history', response_model=HistoryResponse)
    def historical_releases(ocid: str, as_of: AwareDatetime | None = None):
        if len(ocid) > 200:
            raise HTTPException(422, 'OCID too long')
        result = process_history(engine, ocid, as_of.isoformat() if as_of else None)
        if not result['release_ids']:
            raise HTTPException(404, 'No collected releases at this publication cutoff')
        return result

    @app.get('/api/suppliers', response_model=SupplierListResponse)
    def suppliers(q: str = Query(default='', max_length=200), limit: int = Query(default=20, ge=1, le=100),
                  offset: int = Query(default=0, ge=0, le=10000)):
        query = select(SupplierEntity.id, SupplierEntity.company_number, SupplierEntity.verified,
            func.array_agg(func.distinct(SupplierAlias.original_name)).label('names'))\
            .join(SupplierAlias, SupplierAlias.entity_id == SupplierEntity.id)
        if q:
            query = query.where(SupplierAlias.original_name.ilike('%' + q.replace('%', '\\%').replace('_', '\\_') + '%') |
                                SupplierEntity.company_number.contains(q, autoescape=True))
        query = query.group_by(SupplierEntity.id).order_by(SupplierEntity.company_number).limit(limit).offset(offset)
        with engine.connect() as c:
            return {'results': [dict(row) for row in c.execute(query).mappings()],
                           'note': 'Source-number associations; unverified identities remain labelled.'}

    @app.get('/api/suppliers/{entity_id}', response_model=SupplierResponse)
    def supplier_profile(entity_id: int):
        with engine.connect() as c:
            entity = c.execute(select(SupplierEntity.__table__).where(SupplierEntity.id == entity_id)).mappings().first()
            if not entity:
                raise HTTPException(404, 'Supplier entity not found')
            aliases = c.execute(select(SupplierAlias.__table__, Release.ocid, Release.release_id)
                .join(Release, Release.id == SupplierAlias.release_pk)
                .where(SupplierAlias.entity_id == entity_id).order_by(Release.published_at, SupplierAlias.party_id)).mappings().all()
        return {**dict(entity), 'aliases': [dict(row) for row in aliases],
                       'note': 'Source-declared identity is not independently verified.'}

    @app.get('/api/expiry', response_model=SearchResponse)
    def expiry(params: Annotated[SearchParams, Query()]):
        filters = params.filters()
        if not params.end_from or not params.end_to:
            raise HTTPException(422, 'Specify an explicit end_from and end_to window')
        filters['kind'] = 'contract'
        return retrieve(engine, params.q, mode='keyword', limit=params.limit, offset=params.offset, **filters)

    @app.get('/api/aggregate', response_model=AggregateResponse)
    def aggregate(params: Annotated[SearchParams, Query()]):
        where = conditions(**params.filters())
        if params.q:
            where.append(D.search_vector.op('@@')(func.websearch_to_tsquery('english', params.q)))
        with engine.connect() as c:
            rows = c.execute(select(D.kind, D.currency, func.count().label('documents'),
                func.count(D.amount).label('with_net_amount'), func.sum(D.amount).label('net_amount_total'))
                .where(*where).group_by(D.kind, D.currency).order_by(D.kind, D.currency)).mappings().all()
        return {'groups': [dict(row) for row in rows],
            'basis': 'One selected document version per identity, grouped by value kind and currency; net published amounts only. No cross-currency total or inference of missing values.'}

    @app.post('/api/ask', response_model=AnswerResponse)
    def ask(question: Question):
        try:
            provider = configured_provider()
            return answer_question(engine, question.question, mode=question.search.mode,
                filters=question.search.filters(), provider=provider)
        except (OSError, ImportError):
            raise HTTPException(503, 'Semantic model unavailable; use keyword retrieval.') from None

    frontend = Path(__file__).resolve().parent.parent / 'frontend' / 'dist'
    if frontend.is_dir():
        app.mount('/', StaticFiles(directory=frontend, html=True), name='frontend')
    return app
