# Production image of the backend (how to run it: docs/DEPLOY.md).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .
RUN useradd --uid 10001 --no-create-home sauda && mkdir -p /app/media && chown sauda /app/media
USER sauda
EXPOSE 8010
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8010/api/v1/health/ready')"
# Migrations first, then the server. Rate limits and call signals live in process memory: one worker
# per container until Redis is added (docs/DEPLOY.md).
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8010 --workers ${WORKERS:-1} --proxy-headers --forwarded-allow-ips=*"]
