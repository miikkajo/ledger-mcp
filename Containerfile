FROM docker.io/library/python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8080

WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock* README.md ./
COPY src ./src
RUN if [ -f uv.lock ]; then uv sync --frozen --no-dev --no-editable; else uv sync --no-dev --no-editable; fi \
    && chgrp -R 0 /app && chmod -R g=u /app

USER 1001
EXPOSE 8080
ENV PYTHONPATH=/app/src
CMD ["/app/.venv/bin/python", "-m", "ledger_mcp.server"]
