# Decisiones

Registro de las decisiones técnicas importantes. Una entrada por decisión, la más reciente al final.

## 2026-12-13 — Stack: Django + PostgreSQL con Docker Compose

**Decisión**: Python 3.12 con Django y PostgreSQL, desplegado con Docker Compose en un VPS. Monolito modular con cuatro apps de Django: `administradoras`, `condominios`, `cobranza`, `comunicacion`. Tests con pytest y estilo con ruff.

**Alternativas**: Next.js + Vercel + Supabase; FastAPI.

**Por qué**: Django trae un panel de administración y un sistema de usuarios listos, Python ya es conocido, y generar PDFs y reservar folios sin duplicados es sencillo en un servidor normal. La producción cuesta ~5–10 USD/mes contra ~45 USD/mes con Vercel + Supabase (el plan gratuito de Vercel no permite uso comercial y Supabase gratuito se pausa y no tiene respaldos). Detalle en la sección 10 del cahier des charges.

## 2026-12-13 — Los datos reales del cliente quedan fuera del repositorio

**Decisión**: la carpeta `recibos-dufore/` (Excel y Word reales) está en `.gitignore`, igual que cualquier `.xlsm` o `.docm`. Los tests usan solo datos inventados.

**Alternativas**: mover la carpeta fuera del proyecto.

**Por qué**: el repositorio en GitHub es público y esos archivos contienen nombres, departamentos y montos de personas reales. Tenerlos a mano en local sirve de referencia para reproducir el recibo y la importación.

## 2026-12-14 — En desarrollo, solo PostgreSQL corre en Docker

**Decisión**: `docker-compose.yml` levanta únicamente PostgreSQL 17. Django corre en la PC con el entorno virtual (`runserver`, pytest). La CI usa un servicio PostgreSQL de la misma versión. Ya no se usa SQLite.

**Alternativas**: meter también Django en un contenedor; seguir con SQLite en desarrollo y tests.

**Por qué**: con Django fuera de Docker, el editor, `runserver` y los tests funcionan igual que antes y los errores son más fáciles de leer. Usar PostgreSQL en todas partes evita sorpresas: la numeración de folios sin duplicados (R3) depende del bloqueo de filas de PostgreSQL, que SQLite no tiene. El contenedor de Django llegará con el paso a producción (tarea 2.5).

## 2026-12-14 — Configuración con django-environ

**Decisión**: la configuración se lee de variables de entorno con `django-environ`, que en local las carga desde `.env`. La base de datos se describe con una sola variable `DATABASE_URL`. `DJANGO_SECRET_KEY` y `DATABASE_URL` son obligatorias, y `DJANGO_DEBUG` está desactivado por defecto.

**Alternativas**: `python-dotenv` con `os.environ`; valores por defecto para todo.

**Por qué**: `django-environ` convierte los valores a su tipo (booleanos, listas, la URL de base de datos) sin código propio. Hacer obligatorias la clave y la base de datos impide que producción arranque por error con valores de desarrollo.
