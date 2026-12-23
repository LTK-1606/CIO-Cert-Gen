FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY fonts ./fonts
COPY main.py .

# One process so the in-memory template/config/folder caches and locks are shared;
# threads handle concurrent requests. Cloud Run sets $PORT.
CMD exec gunicorn --bind :$PORT --workers 1 --threads 16 --timeout 300 main:app
