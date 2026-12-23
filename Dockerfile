FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Anahtar yalnızca bu komut için; imajda saklanmaz
RUN DJANGO_SECRET_KEY=build DJANGO_DEBUG=false python manage.py collectstatic --noinput \
    && useradd --no-create-home waffle

USER waffle
EXPOSE 8000
CMD ["ops/start.sh"]
