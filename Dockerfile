FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements-deploy.txt .
RUN pip install --no-cache-dir -r requirements-deploy.txt

COPY swatah ./swatah
RUN useradd -m app && mkdir -p /app/data && chown -R app /app
USER app

# Render provides $PORT. One worker + threads keeps SQLite writes simple and avoids seeding races.
CMD gunicorn --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 8 --timeout 60 "swatah.cloud:create_app()"
