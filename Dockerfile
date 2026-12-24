FROM python:3.12-slim
WORKDIR /srv/tomato
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DB_PATH=/data/tomato.db
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && python -c "import sqlite3; sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE probe USING rtree(id,x,y)')" \
    && groupadd --gid 10001 tomato && useradd --no-create-home --uid 10001 --gid tomato tomato \
    && mkdir -p /data && chown tomato:tomato /data
COPY app/ app/
COPY scripts/ scripts/
EXPOSE 8000
CMD ["python", "-m", "scripts.container"]
