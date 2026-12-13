#!/usr/bin/env bash
# Runs the same checks as the CI. Stops at the first failure.
set -e

echo "== ruff check =="
ruff check .

echo "== ruff format --check =="
ruff format --check .

echo "== pytest =="
pytest
