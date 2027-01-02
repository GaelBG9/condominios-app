# Piloto local (tarea 1.15)

Pasos para cargar los datos reales en la base **local** y probar un ciclo completo con 1 o 2 condominios. Los datos reales solo viven en tu base local y en `recibos-dufore/`: nunca se copian al repositorio, a los tests ni a las fixtures.

Antes de empezar, en cada terminal: activar el `.venv` y `docker compose up -d`.

## 1. Administradora y usuario

1. Si aún no existen, crear en `/admin/` la Administradora y un usuario del personal ligado a ella.
2. En `/admin/` → Administradora: subir el logo (en **PNG**: el logo actual es TIFF, hay que convertirlo antes), la firma y el nombre y puesto de quien firma.

## 2. Importar el Excel

1. Revisar primero sin guardar nada:
   `python manage.py importar_excel recibos-dufore/<archivo>.xlsm --administradora "<nombre>" --simular`
2. Leer el informe: filas omitidas, unidades sin cuota deducible, unidades con varios nombres o varios montos. Apuntarlas para revisarlas en el panel.
3. Confirmar el folio inicial (pregunta 9 del cahier: 14726) y lanzar la importación de verdad (el mismo comando sin `--simular`).

## 3. Corregir en el panel (`/panel/condominios/`)

Apunta cada cambio en un archivo dentro de `recibos-dufore/` (no se sube al repo): la base local no pasa a producción y habrá que rehacerlos allí (tarea 2.14).

1. Renombrar cada condominio con el nombre de la tabla 7.3 del cahier (por ejemplo "Chartres, Edificio K1" → "Chartres K1") y revisar su domicilio, que es el que sale en el recibo.
2. Revisar las unidades que señaló el informe de la importación.
3. Cargar el teléfono de WhatsApp de los condóminos de los condominios del piloto. **Para la primera prueba, usar tu propio teléfono** en una unidad, para que el primer mensaje te llegue a ti.

## 4. Recargos (tabla 7.3)

1. Ver los cambios sin guardar:
   `python manage.py configurar_opciones_pago --administradora "<nombre>" --simular`
2. Si el informe dice "No encontrado", renombrar ese condominio en el panel (paso 3.1) y repetir.
3. Aplicar: el mismo comando sin `--simular`. Puede lanzarse otra vez: si todo está bien dirá "Condominios actualizados: 0".

## 5. Cuotas extraordinarias (R12)

Darlas de alta en la ficha de cada condominio, con el monto, el número de parcialidades, el modo (sumada al mantenimiento o en recibo separado) y el mes de la primera parcialidad, de modo que diciembre de 2026 caiga en la parcialidad que dice el cahier:

- Montpellier J1 y J2: $300 sumados al mensual, y $3,100 en recibo separado, parcialidad 2/5.
- Chartres K1 y K2: $2,000 en recibo separado, parcialidad 4/6.
- Tecamachalco 109: recibo separado, parcialidad 1/3 (falta el monto: pedirlo al cliente).

## 6. Ciclo completo

Con `python manage.py runserver`:

1. Desde el celular (misma red) o el navegador, abrir el enlace directo de la unidad de prueba y subir un comprobante (una imagen cualquiera, no un comprobante real de otra persona).
2. En `/panel/comprobantes/`, abrir el comprobante, revisar que el formulario solo muestra los recargos y las cuotas extraordinarias de ese condominio y validarlo.
3. Abrir el PDF del recibo: folio 14726 (o el confirmado), total en letra, logo y firma; compararlo con un recibo actual.
4. Presionar «Enviar por WhatsApp» y comprobar que el mensaje llega a tu teléfono con los dos enlaces y que ambos abren.
5. Repetir con un pago tardío en Tecamachalco 109 o Montpellier J1 (recargo del 10 % o 20 %, eligiendo «Tarde en el mes» en «¿Cuándo pagó?») y con una cuota extraordinaria en recibo separado.

Cuando todo funcione, la tarea 1.15 queda hecha: marcarla en `docs/hoja-de-ruta.md`.
