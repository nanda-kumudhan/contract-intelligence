FROM docker.io/library/node@sha256:8e12e31d005d7c14673383bdc64449a483168ec397230792c493fce5c28013e8 AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run lint && npm run build

FROM docker.io/library/python@sha256:3c5426211a36454d7a58b31e306cfefaac2c63b016e9f1a067b652ec602a4d15
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH HF_HOME=/app/.cache/huggingface
WORKDIR /app
RUN python -m venv /opt/venv
COPY requirements-app.txt requirements-semantic.txt ./
RUN pip install --no-cache-dir --only-binary=:all: -r requirements-app.txt -r requirements-semantic.txt
COPY contract_intelligence/ contract_intelligence/
COPY migrations/ migrations/
COPY evaluation/ evaluation/
COPY sql/ sql/
COPY alembic.ini pyproject.toml ./
COPY --from=frontend /build/frontend/dist/ frontend/dist/
RUN mkdir -p data .cache/huggingface
EXPOSE 8000
CMD ["sh", "-c", "python -m alembic upgrade head && exec uvicorn contract_intelligence.server:app --host 0.0.0.0 --port 8000"]
