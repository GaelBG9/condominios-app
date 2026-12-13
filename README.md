# condominios-app

Web application for a condominium management company. Residents upload their payment proofs without an account; staff validate them, the system generates the payment receipt as a PDF (sequential receipt number, amount in words) and sends it by WhatsApp. Staff can also see which units have not paid for the month.

The full specification (in Spanish) is in `docs/cahier-des-charges.md`, and the roadmap in `docs/hoja-de-ruta.md`.

Status: project setup. The application itself is not built yet.

## Stack

- Python 3.12, Django, PostgreSQL, Docker Compose
- pytest for tests, ruff for linting and formatting

## Install

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash; use .venv\Scripts\activate in PowerShell
pip install -r requirements.txt
```

## Run

Not available yet: the Django project is created in roadmap task 0.1.

## Test

```bash
bash scripts/verificar.sh
```

This runs the same checks as the CI: `ruff check`, `ruff format --check` and `pytest`.

## Data

Only test data is used in this repository. Real customer data must never be committed.
