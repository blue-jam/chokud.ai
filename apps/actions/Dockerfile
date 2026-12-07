FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
RUN python -m pip install --no-cache-dir uv==0.13.7
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend ./backend
COPY data ./data
ENV PATH="/app/.venv/bin:$PATH"
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
