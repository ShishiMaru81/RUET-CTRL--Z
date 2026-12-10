FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NIGHTWATCH_DB_PATH=/data/nightwatch.db
WORKDIR /srv/nightwatch

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 nightwatch \
    && useradd --uid 10001 --gid nightwatch --no-create-home --shell /usr/sbin/nologin nightwatch \
    && install -d -o nightwatch -g nightwatch -m 0750 /data
COPY app ./app

USER nightwatch:nightwatch
EXPOSE 8080

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
