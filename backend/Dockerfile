# Backend image: API, email worker, migrations, and maintenance share one image.
# Build from this directory:  docker build -t portal-backend:0.1.0 .

FROM python:3.14-slim AS build
# git is needed to fetch the Hike revision pinned in pyproject.toml / uv.lock.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.13.10
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin portal
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001
EXPOSE 8000
# The reverse proxy in front of this container supplies HTTPS; see k8s/ and docs/OPERATIONS.md.
CMD ["uvicorn", "portal.main:app", "--host", "0.0.0.0", "--port", "8000"]
