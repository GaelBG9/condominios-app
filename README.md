# condominios-app

Web application for a condominium management company. Residents upload their payment proofs without an account; staff validate them, the system generates the payment receipt as a PDF (sequential receipt number, amount in words) and sends it by WhatsApp. A list of the units that have not paid the month is planned for v2.

The full specification (in Spanish) is in `docs/cahier-des-charges.md`, and the roadmap in `docs/hoja-de-ruta.md`.

Status: MVP built (phases 0, 1 and 1B of the roadmap); next step is the pilot (task 1.15). Not in production yet.

What works today:

- **Public pages** (no account): a resident uploads a proof from the direct link of their unit or by choosing their condominio and unit, and says which month they pay. Each administradora has its own domain and logo. No names or amounts are shown.
- **Staff panel** (`/panel/`): home with counters and pending proofs; validation queue with filters (condominio, state, month), colors and pages; proof shown next to the validation form, pre-filled with the unit's last payment pattern; receipt PDF with sequential folio and amount in words; sending by WhatsApp with a button.
- **Condominios**: units and owners, maintenance fees (also the same fee for several units at once), special fees with their own amount per unit, payment history of each unit.
- **Excel export** (`/panel/exportar/`): the receipts of a month or a date range, with the columns of the client's Excel. It is a readable copy, not a backup.
- **Import** of the client's Excel: `python manage.py importar_excel` (see `docs/piloto.md`).

To try it locally, create a staff user with `python manage.py createsuperuser` and link it to an administradora in `/admin/`.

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
python manage.py createcachetable   # table that counts upload attempts by IP
python manage.py runserver
```

`createcachetable` is needed once per database, in development and in production (running it again does nothing). Without that table uploads still work, but the limit by IP is not applied and each upload logs an error.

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

## Upload limits

The public upload pages accept at most 10 saved uploads per hour for each unit and 30 attempts per hour for each IP address; above that they answer 429 with a "try later" page. The values are `DJANGO_LIMITE_SUBIDAS_POR_UNIDAD` and `DJANGO_LIMITE_SUBIDAS_POR_IP`.

In production, behind Traefik, set `DJANGO_PROXIES_DE_CONFIANZA=1`, so that the visitor's address is read from `X-Forwarded-For`. With the default (0) every visitor would appear to have the proxy's address and share a single limit. Django must only be reachable through the proxy.

## Data

Only test data is used in this repository. Real customer data must never be committed.
