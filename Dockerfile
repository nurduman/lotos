FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY frontend/ ./frontend/
ENV PYTHONUNBUFFERED=1 STATIC_DIR=/srv/frontend PORT=8000
WORKDIR /srv/backend
CMD ["sh","-c","python bootstrap.py; alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --limit-concurrency 100 --timeout-keep-alive 5"]
