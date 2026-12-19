FROM ghcr.io/astral-sh/uv:0.13.6 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /srv/kite
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev && useradd --create-home --uid 10001 kite && mkdir /data && chown kite:kite /data
COPY app ./app
ENV KITE_DATABASE_URL=sqlite:////data/kite.db KITE_REGIONAL_SOURCES=true PATH="/srv/kite/.venv/bin:$PATH"
USER kite
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
