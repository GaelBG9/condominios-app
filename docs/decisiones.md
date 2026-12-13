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
