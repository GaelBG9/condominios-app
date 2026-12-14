# condominios-app

Aplicación web para que los condóminos suban sus comprobantes de pago y la administración los valide, genere los recibos en PDF y los envíe por WhatsApp.
Especificación: `docs/cahier-des-charges.md`. Léela antes de cualquier tarea.
Hoja de ruta: `docs/hoja-de-ruta.md`. Al terminar una tarea, márcala como hecha `[x]` en el mismo commit.
Decisiones: `docs/decisiones.md`.

## Stack
- Python 3.12, Django, PostgreSQL, Docker Compose
- Tests: pytest · Estilo y errores: ruff

## Comandos
- Crear el entorno virtual: `python -m venv .venv` y activarlo con `.venv\Scripts\activate` (PowerShell) o `source .venv/Scripts/activate` (Git Bash)
- Instalar: `pip install -r requirements.txt`
- Verificar todo (igual que la CI): `bash scripts/verificar.sh`
- En PowerShell, `bash` abre WSL (Ubuntu), no Git Bash, y el script falla. Con el `.venv` activado, usar: `& "C:\Program Files\Git\bin\bash.exe" scripts/verificar.sh`
- Antes de trabajar, en cada terminal nueva: activar el `.venv` y levantar la base con `docker compose up -d`

## Estructura
- `app/`: código · `tests/`: tests · `docs/`: especificación, hoja de ruta y decisiones
- `recibos-dufore/`: Excel y Word reales del cliente. Está en `.gitignore`: nunca se sube, nunca se copia a tests ni a fixtures.

## Cómo trabajamos
- Soy principiante: explícame brevemente cada decisión técnica y cada concepto nuevo.
- Para tareas que tocan varios archivos, propón un plan antes de codificar.
- Una tarea = una rama. Nunca trabajes directamente en `main`.
- Antes de decir que algo está terminado: lanza `bash scripts/verificar.sh` y dime cómo probarlo a mano, incluidos los casos límite.
- Cada funcionalidad nueva viene con sus tests.
- Si cambia una regla de negocio, actualiza `docs/cahier-des-charges.md` en el mismo commit.
- Si durante una tarea aparece trabajo nuevo, añádelo a `docs/hoja-de-ruta.md` en lugar de hacerlo sin avisar.
- Commits pequeños, mensajes claros en inglés.

## Prohibido
- `git pull` que no sea `--ff-only`, o cualquier comando que reescriba el historial (`reset --hard`, `push --force`, `rebase` sobre `main`) sin preguntarme.
- Añadir una dependencia sin preguntarme y explicar por qué.
- Modificar el cahier des charges sin avisarme.
- Secretos en el código: van en `.env`, que está en `.gitignore`.
- Probar con datos reales de personas: solo datos de prueba. El repo es público.
