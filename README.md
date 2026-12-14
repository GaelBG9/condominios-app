# condominios-app

Web application for a condominium management company. Residents upload their payment proofs without an account; staff validate them, the system generates the payment receipt as a PDF (sequential receipt number, amount in words) and sends it by WhatsApp. Staff can also see which units have not paid for the month.

The full specification (in Spanish) is in `docs/cahier-des-charges.md`, and the roadmap in `docs/hoja-de-ruta.md`.

Status: Django project with PostgreSQL (roadmap tasks 0.1 and 0.2). Features are not built yet.

## Stack

- Python 3.12, Django, PostgreSQL, Docker Compose
- pytest for tests, ruff for linting and formatting

## Install

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash; use .venv\Scripts\activate in PowerShell
pip install -r requirements.txt
cp .env.example .env            # then adjust the values if needed
```

You also need [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) for the PostgreSQL database.

## Run

```bash
docker compose up -d            # start PostgreSQL in the background
python manage.py migrate
python manage.py runserver
```

Then open http://127.0.0.1:8000/. In every new terminal, activate the virtual environment first; if `docker` is not found right after installing Docker Desktop, open a new terminal. Only PostgreSQL runs in Docker; Django runs from the virtual environment. Stop the database with `docker compose down` (data is kept). The database must be running for the tests too.

## Test

```bash
bash scripts/verificar.sh
```

In PowerShell on Windows, `bash` may start WSL (Linux) instead of Git Bash, which has neither the virtual environment nor ruff. Activate the virtual environment, then call Git Bash by its path:

```powershell
.venv\Scripts\Activate.ps1
& "C:\Program Files\Git\bin\bash.exe" scripts/verificar.sh
```

This runs the same checks as the CI: `ruff check`, `ruff format --check`, `python manage.py check`, a check for missing migrations and `pytest`.

## Data

Only test data is used in this repository. Real customer data must never be committed.
