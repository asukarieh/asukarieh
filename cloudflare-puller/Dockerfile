FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    POETRY_VIRTUALENVS_CREATE=false

RUN adduser --disabled-password --gecos "" appuser
WORKDIR /opt/cloudflare-puller

COPY requirements.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY app.py ./
COPY config.example.yaml ./
COPY tests ./tests

USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --retries=5 CMD python - <<'PY'
import urllib.request
import sys
try:
    with urllib.request.urlopen('http://localhost:8080/health', timeout=2) as resp:
        sys.exit(0 if resp.status == 200 else 1)
except Exception:
    sys.exit(1)
PY

ENTRYPOINT ["python", "app.py"]
