#!/usr/bin/env bash
set -Eeuo pipefail

python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check --only-binary :all: -r requirements.txt

npm ci --ignore-scripts --no-audit --no-fund --silent
npm run css --silent
rm -rf node_modules

DJANGO_SECRET_KEY=build-only .venv/bin/python manage.py collectstatic --noinput --verbosity 0
.venv/bin/python -m compileall -q -x '/\.venv/' .
