#!/bin/sh
# Run once per cloud release, separately from Gunicorn startup. Never seed on restart.
set -eu
python manage.py check --deploy --fail-level WARNING
python manage.py migrate --noinput
python manage.py migrate --check
