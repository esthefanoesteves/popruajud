FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Modelos do reconhecimento facial e arquivos estáticos entram na imagem: no evento não há internet (RNF-04).
RUN python scripts/baixar_modelos.py \
    && DJANGO_DEBUG=1 python manage.py collectstatic --noinput \
    && useradd --create-home popruajud \
    && mkdir -p /copias && chown popruajud /copias

USER popruajud

EXPOSE 8000

# Produção: Gunicorn. No desenvolvimento, o docker-compose.yml troca por runserver.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 60"]
