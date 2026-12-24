# Built from the top folder: docker build -f services/gateway/Dockerfile .
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY services/gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/gateway/app.py services/gateway/
USER 10001:10001
CMD ["sh", "-c", "exec uvicorn services.gateway.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
