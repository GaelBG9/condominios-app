#!/usr/bin/env bash
# Runs the same checks as the CI. Stops at the first failure.
set -e

echo "== ruff check =="
ruff check .

echo "== ruff format --check =="
ruff format --check .

echo "== django check =="
python manage.py check

echo "== missing migrations =="
python manage.py makemigrations --check --dry-run

echo "== pytest =="
pytest
