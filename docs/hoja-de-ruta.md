# Hoja de ruta

Generada a partir de `docs/cahier-des-charges.md` (secciones 5, 8 y 11). Cada tarea cabe en una conversación, incluye datos + lógica + tests + interfaz de una misma funcionalidad, y se marca `[x]` en el mismo commit que la termina. Los códigos CA y R remiten a los criterios de aceptación y reglas del cahier.

## Fase 0 — Base

- [x] 0.1 Crear el proyecto Django con las cuatro apps vacías (`administradoras`, `condominios`, `cobranza`, `comunicacion`) y pytest-django, reemplazando el `app/` provisional.
  Criterio: `python manage.py check` sin errores, un test que pide la página de inicio responde 200, `bash scripts/verificar.sh` pasa.
- [x] 0.2 PostgreSQL con Docker Compose para desarrollo, configuración leída de `.env`, y servicio PostgreSQL en la CI.
  Criterio: `python manage.py migrate` funciona contra PostgreSQL en local y en la CI; `.env.example` documenta las variables.
- [x] 0.3 Modelos Administradora y Usuario (rol Directora o Personal), con el filtro que limita cada usuario a los datos de su administradora.
  Criterio: un test con dos administradoras comprueba que un usuario de A no obtiene datos de B (base de CA23, R21).
  Nota: el Usuario es un modelo de usuario propio (`AUTH_USER_MODEL`), creado antes de la primera migración de usuarios, porque cambiarlo después con datos cargados es muy costoso. El rol debe poder ampliarse para que más adelante existan cuentas de condómino ligadas a una unidad (3.2), y para añadir un login con Google u otro método sin contraseña sin rehacer el modelo.
- [x] 0.4 Inicio de sesión del personal y panel de administración protegido.
  Criterio: sin sesión, cualquier página del panel redirige al login; con sesión, se ve el nombre de la administradora.

## Fase 1 — MVP

- [x] 1.1 Modelos Condominio, Unidad (identificador de texto y código de enlace aleatorio), Condómino y CuotaUnidad con historial, más opciones de pago y regla de moratorio por condominio (H5).
  Criterio: una cuota nueva no cambia la cuota guardada para fechas anteriores (base de CA18); el código de enlace se puede regenerar.
- [x] 1.2 Pantallas para dar de alta, editar y dar de baja condominios, unidades, condóminos y cuotas (H5).
  Criterio: CA25; un condominio dado de baja deja de aparecer en las listas activas (parte de CA26).
- [x] 1.3 Cuotas extraordinarias por condominio: alta, modo `sumada_al_mensual` o `recibo_separado`, parcialidades (R11, R12).
  Criterio: se puede crear y desactivar una cuota extraordinaria en cualquier condominio; la parcialidad actual se muestra como "n/m".
- [x] 1.4 Subir comprobante por el enlace directo de la unidad (H1, entrada A).
  Criterio: CA1, CA2, CA4, CA5; solo JPG, PNG, HEIC y PDF (R19); la página no muestra nombres ni montos (R18).
- [x] 1.5 Página general para elegir condominio y departamento y subir el comprobante (H1, entrada B).
  Criterio: CA3; mismo comportamiento que 1.4 tras elegir la unidad. La lista solo ofrece condominios activos (`Condominio.objects.activos()`) y unidades activas (resto de CA26).
- [x] 1.6 Detección de comprobantes duplicados por huella del archivo.
  Criterio: CA11.
- [x] 1.7 Cola de validación con formulario prellenado que solo muestra las opciones activas del condominio; rechazo con motivo (H2).
  Criterio: CA5 (el comprobante aparece), CA6, CA9, CA10. La cola no muestra comprobantes de condominios dados de baja (resto de CA26).
  Nota: los archivos de los comprobantes no se publican por URL (decisión de 1.4); la cola debe mostrarlos con una vista protegida que use `para_usuario`.
  Nota: la cola debe mostrar el aviso de duplicado (R22, desde 1.6) con enlace a los comprobantes anteriores del mismo archivo (`comprobante.duplicados()`), incluido su estado y el motivo si fue rechazado.
- [x] 1.8 Cálculo de montos en la validación: mantenimiento, cuota extraordinaria, casilla "pago tardío" con moratorio editable, total (H2).
  Criterio: CA7, CA8; el moratorio se calcula solo sobre el mantenimiento (R13).
  Nota: desde 1.7 el formulario de validación (`ValidarComprobanteForm`) se muestra prellenado pero no se envía: el botón "Validar" está desactivado. Se activa cuando validar ya pueda guardar los montos, consumir el folio y generar el recibo (1.8 a 1.11), para que nunca haya comprobantes validados sin recibo.
- [x] 1.9 Contador de folios por administradora, seguro ante validaciones simultáneas (R1–R3).
  Criterio: CA12, CA13, CA24.
- [x] 1.10 Total en letra con el formato "<MONTO> PESOS <centavos>/100 M.N." (R7).
  Criterio: CA14, CA15.
- [x] 1.11 Generar el recibo en PDF idéntico al actual al validar, con datos del condómino copiados al emitir; un recibo separado por cuota extraordinaria en ese modo (H3).
  Criterio: CA16, CA17, CA18.
  Nota: desde 1.9 el folio se toma con `app.cobranza.folios.reservar_folio(administradora)`, que exige estar dentro de `transaction.atomic()`. Reservar el folio, crear el recibo y marcar el comprobante como validado deben ir en esa misma transacción, para que un fallo no deje folios perdidos ni recibos sin folio.
- [x] 1.12 Enlace privado y difícil de adivinar para descargar el PDF de un recibo (R20).
  Criterio: CA21.
  Nota: desde 1.11 el PDF se guarda en `Recibo.pdf` (en `MEDIA_ROOT`, con nombre aleatorio) y el personal lo abre por `/panel/comprobantes/recibos/<id>/pdf/`, que exige sesión. El enlace del condómino necesita su propio código secreto en el recibo, no el id ni el nombre del archivo.
- [x] 1.13 Botón "Enviar por WhatsApp" que abre el chat del condómino con el mensaje escrito (enlace al PDF y enlace de subida) y marca el recibo como enviado (H4).
  Criterio: CA19, CA20, CA22.
  Nota: desde 1.11 `Recibo.estado_envio` existe y empieza en "pendiente"; faltan la fecha y el usuario del envío (CA22).
  Nota: desde 1.12 el enlace al PDF es `request.build_absolute_uri(recibo.ruta_descarga())`, y la ficha del comprobante ya lo muestra para copiarlo.
- [x] 1.14 Importación inicial: comando que carga condominios, unidades, condóminos y cuotas desde el Excel actual, y fija el folio inicial (R2).
  Criterio: probado con un Excel de prueba con datos inventados (nunca con el real en los tests); el folio inicial queda en 14726 salvo confirmación distinta (pregunta 9 del cahier).
- [x] 1.14b Diseño gráfico del panel y de las páginas públicas: colores, tipografía, logo de la administradora y una hoja de estilos común (hoy los estilos públicos están dentro de `base_publico.html`). Prioridad al celular en las páginas públicas (público mayor) y a la rapidez en la cola de validación. El recibo PDF queda fuera: debe ser idéntico al actual (R8). Usar CSS propio o una librería ligera se decide en la tarea (una librería es una dependencia nueva: preguntar antes).
  Criterio: todas las pantallas usan la hoja de estilos común; las páginas públicas se leen y se usan bien en un celular de 360 px de ancho; los tests siguen pasando.
- [x] 1.15 Configuración de los 13 condominios (tabla 7.3) y piloto local con 1 o 2 condominios.
  Nota: hacer el piloto después de la fase 1B: el cliente verá la app en el piloto.
  Nota: desde 1.14 la importación (`python manage.py importar_excel … --simular` para revisar primero) crea los condominios con el texto de la columna DOMICILIO como nombre y domicilio (por ejemplo "Chartres, Edificio K1", "GABRIEL MANCERA 332"): ajustar nombres y domicilios en el panel. Los condóminos quedan sin teléfono (el Excel no tiene): cargarlos antes del piloto. Revisar las unidades que el informe señala (sin cuota deducible, varios nombres o varios montos). Las opciones de pago, el moratorio y las cuotas extraordinarias (R12) no se importan: se configuran aquí.
  Nota: desde 1.11 el logo, la firma y el nombre de quien firma se suben en `/admin/` (Administradora). Hay que cargarlos antes del piloto (el logo actual es TIFF: convertirlo a PNG) y decidir si la directora los cambia desde el panel.
  Nota: el comando `python manage.py configurar_opciones_pago --administradora <nombre>` (con `--simular` para revisar primero) aplica la tabla 7.3. Los pasos del piloto están en `docs/piloto.md`. El autor hizo el piloto en local (confirmado el 1 de enero de 2027). Queda pendiente pedir al cliente el monto de la cuota extraordinaria de Tecamachalco 109.
  Criterio: las opciones de pago de cada condominio coinciden con la tabla 7.3; un ciclo completo comprobante → recibo → WhatsApp funciona en el piloto.

## Fase 1B — Correcciones tras la primera revisión (antes del piloto 1.15)

Revisión del autor del 16 de diciembre de 2026. Una tarea por conversación, cada una con sus tests y su PR. Donde cambia una regla de negocio, la tarea actualiza el cahier en el mismo commit.

- [x] 1B.1 Página pública de subida: quitar el campo de teléfono y añadir "¿Qué mes estás pagando?" (mes actual elegido por defecto). La validación viene prellenada con ese mes y el personal puede corregirlo.
  Criterio: las dos entradas (enlace directo y página general) piden el mes y ya no piden teléfono; el formulario de validación propone el mes elegido; la página sigue sin mostrar nombres ni montos (R18). Actualizar H1 en el cahier y decidir qué pasa con los teléfonos ya guardados en comprobantes (y con la idea de la tarea 2.13 de ofrecerlos).
- [x] 1B.2 Rediseño de la base del panel (los colores se conservan): cabecera más alta; usuario y "cerrar sesión" en un menú discreto; botones de verdad en lugar de enlaces de texto ("volver", "ver dados de baja" como pestaña o filtro); en las tablas se abre una fila pulsando la fila entera, no un enlace en una fecha o un número; espacios y márgenes consistentes (hoy la primera letra de algunos formularios queda cortada); mejor uso del ancho de pantalla; opciones de pago del condominio como etiquetas en lugar de una lista "sí / no"; "departamento" pasa a decirse "unidad" en todo el panel.
  Criterio: ninguna acción del panel es un enlace de texto suelto; todas las pantallas siguen la misma rejilla de espacios; probado en pantalla de escritorio y de 360 px; los tests siguen pasando.
- [x] 1B.3 Inicio del panel con contenido: comprobantes pendientes, recibos emitidos en el mes, condominios activos y accesos directos a las acciones frecuentes.
  Criterio: al entrar, el personal ve cuántos comprobantes esperan validación y llega a la cola en un clic.
- [x] 1B.4 Cola de validación pensada para ~500 comprobantes al mes: columnas en el orden condominio, unidad, condómino (nombre bien visible: la administradora se guía por las personas que conoce), mes pagado, estado y fecha de recepción; indicador de color por estado (amarillo pendiente, verde validado, rojo rechazado, siempre acompañado del texto); un color por condominio; filtros por condominio, estado y mes; paginación.
  Criterio: con 500 comprobantes de prueba la cola carga rápido y los filtros se combinan; el estado se entiende sin distinguir colores. El nombre del condómino aparece también en la ficha de la unidad y en la lista de unidades del condominio (solo en el panel: las páginas públicas siguen sin nombres, R18).
- [x] 1B.5 Detalle del comprobante: la imagen o el PDF se ven en la misma página, sin botón "abrir comprobante", junto al formulario de validación, con el nombre del condómino a la vista.
  Criterio: JPG, PNG y PDF se ven directamente. Las fotos HEIC (iPhone) no las muestra Chrome: convertirlas requiere una dependencia nueva (preguntar antes).
- [x] 1B.6 Misma cuota para varias unidades: en la ficha del condominio, un formulario con monto, fecha de vigencia y la lista de unidades activas, todas marcadas; se desmarcan las excepciones. Crea una CuotaUnidad por unidad marcada, todo en una transacción. R14 no cambia: la cuota sigue siendo por unidad.
  Criterio: crea una cuota en cada unidad marcada y ninguna en las desmarcadas; una unidad que ya tiene cuota en esa fecha aparece desmarcada con un aviso y no se toca; no funciona con condominios de otra administradora ni dados de baja.
- [x] 1B.7 Cuota extraordinaria con monto propio por unidad (por ejemplo, una unidad que debe dinero paga otra cantidad): al crearla se elige a qué unidades se aplica y el monto de cada una (prellenado con el monto común). Cambia R11 y el modelo de CuotaExtraordinaria: actualizar el cahier.
  Criterio: la validación propone el monto de la unidad del comprobante; una unidad sin la cuota no ve esa opción; parcialidades y modos (sumada o en recibo separado) siguen funcionando como en 1.3.
- [x] 1B.8 Recordar la forma de pago de cada unidad: al validar, el formulario viene prellenado con las opciones que el personal usó en el último recibo de esa unidad (varios meses, anual, parcial, complemento, cuota extraordinaria incluida). No se le pregunta nada al condómino.
  Criterio: tras validar un pago anual de una unidad, el siguiente comprobante de esa unidad propone "anual"; una unidad sin recibos usa lo de hoy (mensual); solo se proponen opciones activas en el condominio (R10).

- [x] 1B.10 Una administradora por dominio. Las páginas públicas muestran solo el logo de la administradora, centrado en la barra superior, sin el texto "Comprobantes de pago" (sin logo, la barra queda vacía). La administradora se deduce del dominio de la dirección (campo nuevo `dominio` en Administradora); si hay una sola administradora, se usa esa aunque no tenga dominio. La página general (entrada B) lista solo los condominios de esa administradora. Cambia la entrada B del cahier: actualizarlo.
  Criterio: con dos administradoras de prueba en dominios distintos, cada dominio muestra su logo y solo sus condominios; un enlace directo de una unidad sigue funcionando y muestra el logo de su administradora.
- [x] 1B.11 Historial de pagos en la ficha de la unidad: los meses pagados (de los recibos emitidos), cada uno con su recibo (folio, fecha, monto) y un enlace para abrir el PDF; también los comprobantes pendientes o rechazados de la unidad. Pedido del autor el 18 de diciembre de 2026.
  Criterio: en la ficha de una unidad se ve qué meses están pagados y con qué recibo, y se abre cada recibo en un clic; una unidad sin recibos lo dice; solo se ven unidades de la propia administradora.
- [x] 1B.12 Exportar a Excel desde el panel: un botón descarga los recibos de un mes (o de un rango de fechas) de uno o todos los condominios, con las columnas y el orden de los Excel que usa hoy la administradora (ver la estructura en `recibos-dufore/`, solo los nombres de columnas; los tests usan datos inventados). Sirve como copia legible y para la contabilidad; no sustituye los respaldos diarios de la base y los archivos (2.5). Sin dependencia nueva: `openpyxl` ya se usa en la importación (1.14). Pedido del autor el 18 de diciembre de 2026.
  Criterio: el archivo se abre en Excel con las mismas columnas que los del cliente y una fila por recibo; los montos son números (no texto) y los folios coinciden con los PDF; solo exporta datos de la propia administradora; un mes sin recibos da un archivo con encabezados y sin filas.

## Fase 2 — v2 (se detallará al terminar el MVP)

Orden propuesto el 1 de enero de 2027, para tener todo listo cuando la clienta contrate el servidor: 2.15 (recargos), 2.16 (meses atrasados), 2.7 (protección contra abusos) y 2.5 (producción). Se arranca con el botón de WhatsApp actual; 2.4 (envío automático) queda para el final, cuando la clienta confirme su cuenta de Meta Business.

- [ ] 2.1 H6 — Lista de unidades que no han pagado el mes.
  Nota: desde 2.16 un pago de varios meses atrasados genera un recibo con un solo mes, así que los otros meses saldrían como no pagados aunque ya se cobraron. Decidir aquí cómo marcarlos.
- [ ] 2.2 H7 — Corregir un recibo conservando su folio, con versiones.
- [ ] 2.3 H9 — La directora da y quita acceso al personal.
- [ ] 2.4 H10 — Envío automático por la API de WhatsApp. **Aprobado por la clienta**; falta que confirme su cuenta de Meta Business verificada. Se puede desarrollar antes con pruebas simuladas.
- [ ] 2.5 Paso a producción: servidor DigitalOcean con Dokploy, dominio, HTTPS, respaldos diarios en Backblaze B2 con prueba de restauración, aviso de privacidad. **Aprobado por la clienta** (diciembre de 2026). Se puede preparar antes de tener la tarjeta: imagen de producción, configuración segura, script de respaldo y restauración, guía de despliegue y borrador del aviso de privacidad.
  Nota: desde 1.14b las páginas cargan `/static/css/sitio.css` y la fuente de los títulos. En producción `DEBUG` está apagado y Django ya no sirve esos archivos: lanzar `python manage.py collectstatic` en cada despliegue (los reúne en `STATIC_ROOT`) y hacer que el servidor web sirva `/static/` desde esa carpeta (con Dokploy el proxy es Traefik, que no sirve archivos: decidir cómo).
  Nota: desde 1.15 el piloto se hace en la base local, que no pasa a producción: la base de producción empieza vacía. Antes de arrancar: preguntar a la administradora su último folio y usar el siguiente (el 14726 del cahier puede haber avanzado); importar el Excel actualizado (`importar_excel`, primero con `--simular`) y lanzar `configurar_opciones_pago`; rehacer a mano lo que en el piloto se corrigió en el panel (nombres y domicilios de condominios, teléfonos, cuotas extraordinarias), apuntado durante el piloto en un archivo fuera del repo.
- [ ] 2.6 Corregir una cuota capturada por error. Desde 1.2 las cuotas solo se agregan; si una tiene un monto o una fecha equivocados, la única salida es agregar otra más reciente. Decidir si se permite borrar una cuota que aún no se usó en ningún recibo. Lo mismo vale para las cuotas extraordinarias desde 1.3: no se editan, se desactivan y se crea otra. Desde 1B.7 una cuota extraordinaria puede aplicarse solo a algunas unidades con montos propios: tampoco se pueden cambiar sus unidades ni sus montos después de crearla (por ejemplo, para añadir una unidad dada de alta más tarde).
- [ ] 2.7 Proteger las páginas públicas de subida contra abusos: límite de intentos por IP y por unidad, y límite de tamaño de la petición también en el servidor web (Caddy). Desde 1.4 cualquiera con un enlace válido puede subir archivos sin límite de cantidad.
- [ ] 2.8 Ordenar los departamentos de forma natural (101, 102, …, 1001) en las listas. Desde 1.5 se ordenan como texto, así que "1001" aparece antes que "101" en el desplegable de la página general.
- [ ] 2.9 Página general con varias administradoras. Desde 1.5, `/subir/` lista los condominios activos de todas las administradoras. Basta mientras haya una sola empresa; si llega otra, separar la página por administradora (por ejemplo, una dirección propia para cada una).
- [ ] 2.10 Responder la pregunta abierta 7 del cahier (pedir un dato extra en la página general para reducir errores al elegir el departamento) y aplicarla si se decide que sí.
- [x] 2.11 Regla de "varios meses" y "anual". **Cerrada** (1 de enero de 2027): solo hay pagos mensuales (R24), las dos opciones quedan desactivadas en los 13 condominios. Texto original: decidir si el sistema calcula el mantenimiento como cuota × número de meses (y el moratorio sobre ese total) y cómo se escribe el periodo en el recibo. Desde 1.8 el campo "número de meses" solo se muestra; el personal escribe a mano el mantenimiento total. Es una regla de negocio nueva: añadirla al cahier al decidirla. Desde 1.11 el recibo guarda los meses como lista (N meses seguidos desde el mes elegido; "anual" = 12 meses) y los escribe "Octubre a Diciembre de 2026": confirmar ese texto con el cliente.
  Avance (revisión de la fase 1B, 18 de diciembre de 2026): **el mantenimiento ya está decidido** (R24): se propone cuota vigente × número de meses (12 en "anual"), editable; sigue la regla al cambiar los meses sin pisar un monto escrito a mano. Quedan abiertos: el moratorio de un pago de varios meses (hoy, el porcentaje se aplica al mantenimiento escrito, o sea al total de los meses) y el texto del periodo en el recibo.

- [x] 2.13 (texto aprobado por la clienta, diciembre de 2026) Confirmar con el cliente el texto del mensaje de WhatsApp (desde 1.13 lo escribe `app/comunicacion/whatsapp.py`: saludo con el nombre, condominio, depto., folio, mes, total, enlace al PDF, enlace de subida y nombre de la administradora). Desde 1B.1 la página de subida ya no pide teléfono: sin teléfono registrado, el botón sigue desactivado.

- [ ] 2.14 Color de acento propio de cada administradora (marca blanca). Desde 1.14b el logo ya es un dato de cada administradora y los colores son variables CSS en `app/static/css/sitio.css`; el naranja de la acción principal (`--color-accion`) podría venir de un campo de la Administradora. Comprobar el contraste (WCAG AA) del color elegido con el texto blanco.

- [ ] 2.12 Regenerar el código del enlace privado de un recibo si se filtra. Desde 1.12 el enlace `/recibo/<código>/` no caduca nunca (decisión de 1.12); si un condómino lo comparte por error, hoy no hay forma de invalidarlo. Al regenerarlo habría que reenviar el recibo.

- [x] 2.15 Dos recargos por pago tardío y por condominio (R25): A dentro del mes, B a partir del mes siguiente; cada uno se activa por separado, con un monto fijo en pesos (predeterminado) o un porcentaje del mantenimiento. Al validar se elige "a tiempo", "tarde en el mes" o "mes siguiente".
  Criterio: CA28; un condominio sin recargos no muestra la opción; con A y B activos se cobra solo el que corresponde; los recibos emitidos no cambian.
  Nota: los montos se capturan en el panel cuando la clienta los mande (pregunta 3 del cahier); hasta entonces siguen los porcentajes de la tabla 7.3. Montpellier puede pasar de 20 % a $440 (todas las cuotas son de $2,200); en Tecamachalco cada departamento paga distinto, y el 10 % ya lo resuelve. Queda por actualizar el manual y la guía rápida, que no están en el repo.
- [x] 2.16 Quitar de cada condominio las opciones "varios meses", "anual", "parcial" y "complemento o cuotas atrasadas" (R24). Alcance reducido por el autor el 2 de enero de 2027: ya no se añade "meses atrasados"; si alguien paga varios meses juntos, el personal escribe el total y el recibo lleva el mes en que se pagó.
  Criterio: ni la ficha del condominio ni la validación muestran esas opciones; cada recibo nuevo cubre un solo mes; los recibos ya emitidos se ven igual.
- [ ] 2.17 Eliminar todos los datos de un condominio que se va (R16). No empezar sin la confirmación escrita de la clienta: es irreversible y cambia R5 y CA26.
- [ ] 2.18 Columna "caja chica" en la exportación a Excel (H12). Falta que la clienta explique qué contiene.
- [ ] 2.19 Envío automático del estado de cuenta por correo (H11). Falta definir contenido, destinatarios y frecuencia; hoy el correo de los condóminos no se guarda.
- [ ] 2.20 Poner el nombre de la aplicación ("Mis Recibos", provisional) cuando se confirme.

## Fase 3 — v3 (se detallará más adelante)

- [ ] 3.1 H8 — Exportar los recibos de un mes a Excel.
- [ ] 3.2 Cuentas de condómino y saldos.
- [ ] 3.3 Pagos parciales con seguimiento de saldo pendiente.
- [ ] 3.4 Pagos en línea.
