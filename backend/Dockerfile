# Build from the repository's main folder: docker build -f backend/Dockerfile --target local .
FROM python:3.13-slim AS build
RUN pip install --no-cache-dir uv==0.11.*
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY soil_model/pyproject.toml soil_model/
COPY training/pyproject.toml training/
COPY backend/pyproject.toml backend/
RUN uv sync --frozen --no-dev --package kshetra-backend --no-install-workspace
COPY soil_model soil_model
COPY backend backend
RUN uv sync --frozen --no-dev --package kshetra-backend --no-editable

FROM python:3.13-slim AS app
RUN useradd --uid 10001 --no-create-home app
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY backend/alembic.ini backend/
COPY backend/migrations backend/migrations
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1

# For Docker Compose on a laptop: one image for the API, the worker and the database changes.
FROM app AS local
COPY models models
RUN mkdir /data && chown app /data
USER app

# Everything below is for AWS Lambda.
FROM app AS online
# Certificates of public authorities and of Amazon's databases, in one file.
ADD https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem /tmp/rds.pem
RUN cat /etc/ssl/certs/ca-certificates.crt /tmp/rds.pem > /etc/ssl/kshetra-ca.pem \
  && chmod 644 /etc/ssl/kshetra-ca.pem && rm /tmp/rds.pem
ENV DATABASE_SSL_ROOT_CERT=/etc/ssl/kshetra-ca.pem

FROM online AS api
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.9.1 /lambda-adapter /opt/extensions/lambda-adapter
ENV AWS_LWA_PORT=8000 AWS_LWA_READINESS_CHECK_PATH=/health
USER app
CMD ["uvicorn", "kshetra.api.main:app", "--host", "127.0.0.1", "--port", "8000", "--no-access-log"]

FROM online AS worker
RUN python -m venv /runtime && /runtime/bin/pip install --no-cache-dir awslambdaric==4.2.3 \
  && cp -r /runtime/lib/python3.13/site-packages/. .venv/lib/python3.13/site-packages/ \
  && rm -r /runtime
COPY models models
USER app
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["kshetra.worker.main.handle"]
