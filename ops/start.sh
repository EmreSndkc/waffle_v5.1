#!/bin/sh
# Web sunucusunu başlatır (Docker imajının komutu; hem Compose hem Render kullanır).
set -e
python manage.py migrate --noinput
# Canlı demo: veritabanı boşsa ya da ilk sürümün örnek verisi duruyorsa yükler, yoksa dokunmaz
if [ -n "$DEMO_PASSWORD" ]; then
  python manage.py seed_demo --if-empty --students 500
fi
exec gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-3}" --access-logfile -
