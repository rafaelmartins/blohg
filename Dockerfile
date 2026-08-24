# syntax=docker/dockerfile:1

FROM python:3.13-slim AS builder

WORKDIR /src

RUN python -m venv /venv
ENV PATH="/venv/bin:$PATH"

COPY pyproject.toml README.rst MANIFEST.in AUTHORS.rst LICENSE ./
COPY blohg ./blohg
COPY share ./share

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir . gunicorn


FROM python:3.13-slim AS runtime

RUN groupadd --system blohg && useradd --system --gid blohg --create-home blohg

COPY --from=builder /venv /venv
ENV PATH="/venv/bin:$PATH" \
    REPO_PATH=/repo \
    PORT=8000

COPY docker/wsgi.py /app/wsgi.py
WORKDIR /app

VOLUME ["/repo"]
EXPOSE 8000

USER blohg

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'])" || exit 1

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT} --worker-class gthread --workers 2 --threads 4 wsgi:application"]
