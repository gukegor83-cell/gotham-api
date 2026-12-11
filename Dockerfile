FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY gotham ./gotham
RUN useradd --system --no-create-home gotham
USER gotham
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "gotham.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
