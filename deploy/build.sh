#!/usr/bin/env bash
set -Eeuo pipefail

python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check --only-binary :all: -r backend/requirements/base.txt

npm --prefix frontend ci --ignore-scripts --no-audit --no-fund --silent
npm --prefix frontend run css --silent
rm -rf frontend/node_modules

DJANGO_SECRET_KEY=build-only .venv/bin/python manage.py collectstatic --noinput --verbosity 0
.venv/bin/python -m compileall -q -x '/\.venv/' .
