FROM node:20-slim AS css

WORKDIR /build
COPY frontend/package.json frontend/package-lock.json frontend/
RUN npm --prefix frontend ci --ignore-scripts --no-audit --no-fund

COPY . .
RUN npm --prefix frontend run css


FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GUNICORN_BIND=0.0.0.0:8085 \
    GUNICORN_ACCESS_LOG=-

WORKDIR /app
RUN useradd --system --no-create-home meiasrun

COPY backend/requirements backend/requirements
RUN pip install --only-binary :all: -r backend/requirements/base.txt

COPY . .
COPY --from=css /build/frontend/static/css/app.css frontend/static/css/app.css
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput --verbosity 0 \
    && install -d -o meiasrun -g meiasrun media

USER meiasrun
EXPOSE 8085
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8085/saude/', timeout=4)"]
CMD ["gunicorn", "--config", "deploy/gunicorn.conf.py", "config.wsgi:application"]
