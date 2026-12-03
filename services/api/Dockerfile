FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

RUN groupadd --system cg && useradd --system --gid cg --create-home cg

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock* README* ./
COPY containerguard ./containerguard
COPY alembic.ini ./
COPY alembic ./alembic

RUN uv sync --frozen --no-dev || uv sync --no-dev

USER cg

EXPOSE 8000

CMD ["uv", "run", "--no-dev", "uvicorn", "containerguard.main:app", "--host", "0.0.0.0", "--port", "8000"]
