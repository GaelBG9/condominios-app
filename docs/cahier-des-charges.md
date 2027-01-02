# Cahier des charges — Gestión de comprobantes y recibos de condominios

Versión 0.3 — 1 de enero de 2027 (respuestas de la clienta y propuesta de producción aprobada)
Autor: Gaël Boënnec
Cliente: empresa administradora de condominios (Du Foré)

Convención de este documento:
- **Decidido**: lo confirmó el cliente o el autor.
- **Propuesta**: sugerencia técnica aún no confirmada; su decisión está en la sección 12.

---

## 1. Contexto

La empresa administra 13 condominios en la Ciudad de México, con unos 420 recibos de pago al mes.

Proceso actual:
1. El condómino paga (transferencia, depósito o tarjeta en banco) y manda la foto del comprobante por WhatsApp a la línea de la administración.
2. La administradora captura cada pago a mano en un Excel (`Base de Datos Recibos Edificios VARIOS 2024.xlsm`): fecha, folio, condómino, departamento, domicilio, montos, mes y total en letra.
3. Un documento de Word con *combinación de correspondencia* (Word rellena una plantilla con cada fila del Excel) genera todos los recibos.
4. La administradora descarga y envía cada recibo por WhatsApp, uno por uno.

Problemas observados en el Excel de diciembre de 2026:
- Envío manual de ~420 recibos al mes (estimado: 14 a 20 horas de trabajo mensual).
- Folios duplicados (14652 usado dos veces; rango 14416–14424 repetido) y un folio faltante (14330).
- 74 filas ocultas de meses anteriores que se vuelven a generar (por eso salen ~491 recibos en lugar de ~420).
- Total en letra escrito a mano, con errores (ejemplo: $4,754 escrito como "CUATRO MIL SETECIENTOS PESOS").
- Identificadores de departamento heterogéneos (`101`, `001`, `PHC`, `Oficina C`, `Depto 401`).
- No hay registro estructurado de qué meses cubre cada pago ni de quién no ha pagado.

## 2. Objetivo

Una aplicación web en la que:
- el condómino sube su comprobante sin crear cuenta;
- la administración lo valida, indicando excepciones (pago tardío, cuota extraordinaria);
- el sistema genera el recibo con folio correcto y total en letra automático, idéntico al recibo actual;
- el recibo se envía por WhatsApp desde la línea de la empresa;
- la administración ve qué departamentos no han pagado el mes.

Resultado esperado: cero captura en Excel, cero envíos uno por uno, cero folios duplicados.

## 3. Alcance

### Incluido
- Base preparada para varias empresas administradoras (*multi-tenant*: un mismo sistema atiende a varias empresas y cada una ve solo sus datos). Al inicio habrá una sola. Cada administradora tiene su propio dominio para las páginas públicas (R23). **Decidido** (tarea 1B.10). Si llega otra administradora, el plan es instalarle su propia aplicación aparte. **Decidido** por el autor (2 de enero de 2027).
- Configuración de condominios, unidades, condóminos, cuotas y recargos por condominio.
- Alta de condominios nuevos y baja de condominios que dejan la administración.
- Subida de comprobantes por el condómino (enlace directo o selección manual).
- Cola de validación para el personal de la administración.
- Generación del recibo en PDF, idéntico al actual.
- Envío del recibo por WhatsApp.
- Lista de unidades que no han pagado el mes.
- Importación inicial de los datos del Excel actual.

### Excluido (en esta versión)
- Cuentas de condómino, saldos, adeudos acumulados y estados de cuenta.
- Seguimiento de pagos parciales como saldo pendiente (un pago parcial solo genera el recibo de lo pagado).
- Pagos en línea dentro de la app (tarjeta, SPEI, OXXO).
- Facturación electrónica (CFDI). **Decidido: no se necesita.**
- Códigos QR impresos. **Decidido: no es parte de la idea inicial.**
- Conciliación automática con el estado de cuenta bancario.
- App móvil nativa (será una página web usable desde el celular).

## 4. Usuarios y roles

| Rol | Quién | Qué puede hacer |
|---|---|---|
| Condómino | Persona que paga (normalmente el propietario) | Subir comprobante. Sin cuenta. No ve datos de nadie. |
| Directora | Directora de la empresa administradora | Decide quién del personal tiene acceso (alta y baja de usuarios). Además todo lo del rol Personal. |
| Personal de administración | Empleados autorizados por la directora | Validar o rechazar comprobantes, emitir, corregir y reenviar recibos, consultar la lista de no pagados, gestionar condominios, unidades, condóminos y cuotas. |
| Soporte técnico | Gaël | Mantenimiento técnico. Acceso a los datos solo cuando el soporte lo requiera. |

**Decidido**: todo el personal de la empresa puede tener acceso de administración, a criterio de la directora.
**Decidido**: cada usuario pertenece a una empresa administradora y solo ve los datos de esa empresa.
**Decidido** (respuesta de la clienta, diciembre de 2026): en la operación diaria no hay acciones reservadas a la directora; el personal tiene los mismos permisos (cambiar cuotas, dar de baja un condominio). La gestión de accesos (H9) sigue siendo de la directora.

## 5. Funcionalidades

### MVP

**H1 — Subir comprobante**
Como condómino, quiero subir la foto o PDF de mi comprobante desde el celular, sin crear cuenta, para que la administración registre mi pago.
- Entrada A (**decidido**): enlace directo propio de mi departamento, que ya identifica condominio y unidad. Se manda la primera vez por WhatsApp y se repite en cada mensaje de recibo.
- Entrada B (**decidido**): página general del sitio, donde elijo mi condominio y mi departamento de una lista. Solo aparecen los condominios de la administradora del dominio del sitio (R23); un condominio de otra administradora no se puede abrir desde ese dominio. **Decidido** (tarea 1B.10).
- El enlace directo (entrada A) funciona en cualquier dominio del sistema y muestra el logo de la administradora de su unidad.
- En las dos entradas solo se pide el archivo y "¿Qué mes estás pagando?", con el mes en curso elegido por defecto (lista de 6 meses antes a 2 meses después). **No se pide teléfono**: el recibo se envía al teléfono que registró la administración (R17). **Decidido** (tarea 1B.1).

**H2 — Validar un comprobante**
Como personal de administración, quiero ver cada comprobante pendiente junto a un formulario prellenado (condómino, cuota de la unidad, mes que indicó el condómino) para validarlo o rechazarlo en pocos segundos.
- El mes propuesto es el que eligió quien subió el comprobante; el personal puede corregirlo. Los comprobantes subidos antes de esa pregunta proponen el mes de la fecha de subida.
- El formulario valida un solo mes (R24) y solo muestra los recargos y las cuotas extraordinarias activos en ese condominio (sección 7.3).
- Pregunta "¿Cuándo pagó?": "a tiempo" (elegido al inicio), "tarde en el mes" o "a partir del mes siguiente". Solo ofrece los recargos activos del condominio (R25); si hay uno solo, la opción dice simplemente "tarde"; propone su monto y el personal puede corregirlo (0 = no cobrarlo). Si el condominio no tiene recargos, no aparece. (Tarea 2.3.)
- Un comprobante puede generar varios recibos (por ejemplo, mantenimiento + cuota extraordinaria en recibo separado).

**H3 — Generar el recibo**
Como personal de administración, quiero que al validar se genere el recibo en PDF con el folio siguiente y el total en letra correcto, idéntico al recibo actual, para no capturar nada a mano.

**H4 — Enviar el recibo por WhatsApp (por botón)**
Como personal de administración, quiero un botón "Enviar por WhatsApp" que abra el chat del condómino con el mensaje ya escrito (enlace al PDF y enlace de subida), para enviar cada recibo con dos clics en lugar de descargarlo y adjuntarlo.
- **Decidido**: en el MVP, la persona de administración decide y presiona "enviar". El envío automático por la API de WhatsApp se evaluará después (H10).
- **Decidido**: sin la API, la app no puede saber si se presionó "enviar" dentro de WhatsApp. "Enviado" significa que se abrió el chat con el mensaje escrito. El teléfono es el del condómino registrado en la unidad al emitir el recibo, leído al momento de enviar (un número corregido se usa en los reenvíos). Sin teléfono registrado, el botón queda desactivado.

**H5 — Configurar condominios**
Como personal de administración, quiero dar de alta un condominio con sus unidades, condóminos, cuotas y opciones de pago, y dar de baja uno que deja la empresa, para mantener el sistema al día sin ayuda técnica.

### Etapas siguientes
- **H6 — Lista de no pagados** (**decidido** que se quiere): como personal de administración, quiero ver por condominio qué unidades no tienen el mes actual cubierto, para dar seguimiento.
- **H7 — Corregir un recibo**: como personal de administración, quiero corregir un recibo emitido conservando su folio, para arreglar errores sin romper la numeración. **Decidido** (2 de enero de 2027, tarea 2.8):
  - Se corrigen el nombre del condómino, el mes, la nota, los montos y la parcialidad, con un motivo obligatorio que solo ve el personal. El folio, la fecha de emisión, el condominio, el domicilio y la unidad no cambian.
  - Pueden corregir la directora y el personal. El panel muestra cada versión anterior con su PDF, quién la corrigió, cuándo y por qué.
  - El enlace del condómino sigue siendo el mismo y abre el recibo corregido; las versiones anteriores solo se ven en el panel. El PDF corregido no lleva ninguna marca especial (R8).
  - El recibo vuelve a "pendiente" de envío, y el mensaje de WhatsApp dice que sustituye al anterior.
  - En el Excel (H8), el recibo corregido sale una sola vez, en su fecha de emisión original.
  - Cambiar un recibo de unidad o anularlo queda fuera: tarea 2.12.
- **H8 — Exportar a Excel**: como personal de administración, quiero exportar los recibos de un mes, para seguir usando mis reportes. **Adelantada** a la fase 1B (tarea 1B.12, pedido del autor del 18 de diciembre de 2026): el panel descarga un `.xlsx` con los recibos de un mes o de un rango de fechas de emisión, de un condominio o de todos, con las columnas y el orden del Excel actual (hoja "Base de Datos"). Es una copia legible para la contabilidad; no sustituye los respaldos.
- **H9 — Gestionar usuarios**: como directora, quiero dar acceso a un empleado o quitárselo. **Decidido** (2 de enero de 2027, tarea 2.6):
  - Dar acceso: la directora escribe el nombre, el usuario y una contraseña inicial, y se los pasa al empleado; la aplicación no envía correos. La cuenta creada es siempre de rol Personal y de su propia administradora.
  - Quitar acceso desactiva la cuenta, con efecto inmediato aunque tenga la sesión abierta. Nunca se borra, porque los recibos guardan quién los emitió, y se puede reactivar.
  - La directora no puede quitarse el acceso a sí misma. Ve las cuentas de otras directoras, pero esas cuentas y las de soporte técnico solo las cambia el soporte técnico.
  - El rol Personal no entra a esta pantalla.
- **H10 — Envío automático**: como personal de administración, quiero que al validar el recibo se envíe solo desde la línea de la empresa, con el PDF adjunto, y ver si se entregó. **Aprobado** por la clienta (diciembre de 2026); depende de que la empresa tenga o cree una cuenta de Meta Business verificada (lo está revisando). **Se deja para el final**: la aplicación arranca en producción con el botón (H4).

## 6. Modelo de datos

Un *modelo de datos* describe qué información guarda el sistema y cómo se relaciona. Cada bloque es una tabla de la base de datos.

**Administradora** (la empresa cliente; al inicio solo Du Foré)
- nombre, logo, firma, nombre y puesto de quien firma: lo que aparece en el recibo además del pago. El logo y la firma son imágenes del cliente: se guardan en el servidor, nunca en el repositorio.
- dominio de sus páginas públicas (ej. `pagos.ejemplo.mx`), único entre administradoras; puede quedar vacío (R23).
- todo lo demás (condominios, usuarios, folios) pertenece a una Administradora

**Condominio** (pertenece a una Administradora)
- nombre (ej. "Montpellier J1"), domicilio que aparece en el recibo
- estado: activo / dado de baja (con fecha)
- dos recargos por pago tardío (R25), cada uno con valor (vacío = desactivado) y tipo: pesos (predeterminado) o porcentaje del mantenimiento

**Unidad** (pertenece a un Condominio)
- identificador como texto ("101", "001", "PHC", "Oficina C")
- código de enlace directo (aleatorio, regenerable)
- activa sí/no

**CuotaUnidad** (pertenece a una Unidad)
- monto de mantenimiento, vigente desde (fecha). Guarda el historial: una cuota nueva no cambia los recibos anteriores.

**Condómino** (ligado a una Unidad, con fechas de inicio y fin)
- nombre como aparece en el recibo, teléfono WhatsApp

**CuotaExtraordinaria** (pertenece a un Condominio; cualquier condominio puede tener una)
- descripción (ej. "Impermeabilización 2027"), monto común por parcialidad, número total de parcialidades
- modo: `sumada_al_mensual` (va en el mismo recibo) o `recibo_separado` (folio propio, "n/m")
- mes de la primera parcialidad: la parcialidad avanza una por mes a partir de ahí (R11)
- activa sí/no, fecha de creación (para recordar la forma de pago de cada unidad, tarea 1B.8)
- unidades a las que se aplica, cada una con su monto por parcialidad (**CuotaExtraordinariaUnidad**: cuota, unidad, monto). Sin ninguna fila, la cuota se aplica a todas las unidades con el monto común (R11).

**Comprobante**
- archivo (foto o PDF), unidad, mes que dice pagar (vacío en los subidos antes de la tarea 1B.1), forma de entrada (enlace directo / selección manual), fecha de subida
- estado: pendiente / validado / rechazado (+ motivo)
- huella del archivo (*hash*: identificador calculado a partir del contenido) para detectar duplicados

**Recibo** (generado a partir de un Comprobante)
- folio, fecha, unidad, administradora (copiada, para que la base de datos impida un folio repetido en la misma empresa)
- datos del condómino y del condominio **copiados al emitir** (el recibo no cambia si después cambia el dueño)
- montos: mantenimiento, cuota extraordinaria, moratorio, total
- periodo cubierto como lista de meses (dato estructurado), del que se genera el texto "MES" del recibo
- texto libre opcional (para "COMPLEMENTO", "CUOTAS ATRASADAS", etc.)
- PDF, versión, estado de envío (pendiente / enviado / entregado / fallido)

**VersionRecibo** (pertenece a un Recibo; una por corrección)
- número de versión y copia de lo que decía el recibo antes de corregirlo (nombre, montos, total, meses, parcialidad, nota), con su PDF
- motivo, usuario y fecha de la corrección

**Envío** (pertenece a un Recibo)
- fecha, usuario y teléfono de cada vez que se presiona "Enviar por WhatsApp", reenvíos incluidos

**Folio** — un contador por Administradora.

**Usuario** — personal de administración, pertenece a una Administradora, con rol Directora o Personal.

**Bitácora** — quién hizo qué y cuándo (validar, rechazar, corregir, reenviar, dar de baja).

Fuente única de verdad: la cuota vigente vive solo en CuotaUnidad; las opciones de pago, solo en Condominio; el folio, solo en el contador.

## 7. Reglas de negocio

### 7.1 Folios (decidido)
- R1. Un único contador para todos los condominios de una misma administradora; nunca se reinicia y continúa de un mes al siguiente. Cada administradora tiene su propio contador.
- R2. El primer folio del sistema es el último folio válido del Excel + 1 (14726, tras limpiar los duplicados).
- R3. Cada recibo emitido consume un folio. Dos validaciones simultáneas nunca reciben el mismo folio.
- R4. Un recibo corregido conserva su folio; se guarda como nueva versión y la versión anterior queda archivada con su PDF, el motivo, quién corrigió y cuándo (H7). Corregir no consume ningún folio.
- R5. Un recibo nunca se borra, salvo al eliminar por completo un condominio que dejó la empresa (R16).

### 7.2 Montos y recibo
- R6. El total es la suma de mantenimiento + cuota extraordinaria (si va sumada) + moratorio.
- R7. El total en letra lo genera el sistema con el formato "<MONTO EN LETRA> PESOS <centavos>/100 M.N.", en mayúsculas y con acentos (VEINTIDÓS, MILLÓN). Se usan las formas cortas delante del sustantivo: "UN PESO", "VEINTIÚN PESOS", "CIENTO UN MIL", y "UN MILLÓN DE PESOS" en millones exactos.
- R8. El recibo reproduce el formato actual: logo, fecha, folio, importe, condómino, condominio, depto., mantenimiento, mes, cuota extraordinaria, penalidad moratoria, total en letra, firma y marca "PAGADO". **Decidido.**
- R9. Las cuotas las cambia el personal de administración cuando lo decide la asamblea del condominio. **Decidido.**
- R24. **Solo pagos mensuales**: ningún condominio acepta pagos adelantados de varios meses, bimestrales ni anuales. **Decidido** (autor, tras la junta con la clienta, diciembre de 2026). Cada recibo lleva **un solo mes**. Si alguien debe varios meses y los paga juntos, se hace un solo recibo: el personal escribe el monto total, el recibo lleva el mes en que se pagó y, si hace falta, la nota explica qué meses incluye. **Decidido** por el autor (2 de enero de 2027; sustituye la idea de un recibo que enumera los meses atrasados). La tarea 2.4 quitó las opciones "varios meses", "anual", "parcial" y "complemento o cuotas atrasadas". Los recibos ya emitidos no cambian.
- R25. **Dos recargos por pago tardío**, que se activan o desactivan por separado en cada condominio: (A) pago tarde dentro del mismo mes; (B) pago a partir del mes siguiente. Cada uno se configura como **un monto fijo en pesos** (predeterminado, preferencia de la clienta) o como un porcentaje del mantenimiento, se suma al mantenimiento, y el B reemplaza al A (no se acumulan). El personal puede corregir el monto al validar. **Decidido** (1 de enero de 2027; ese mismo día el autor decidió conservar el porcentaje como alternativa). Desarrollado en la tarea 2.3. El moratorio único que tenía cada condominio pasó a los dos recargos con el mismo valor. La clienta debe enviar qué condominios cobran cada recargo, el monto y desde qué día.

### 7.3 Recargos por condominio (decidido para la versión 1)
Todos los condominios pagan solo mensualidades (R24): lo único que cambia de uno a otro son los recargos y las cuotas extraordinarias (R11, R12). Los recargos se configuran por condominio y no están fijos en el código. Configuración inicial, obtenida del Excel y validada por el autor:

| Condominio | Recargos (R25) |
|---|---|
| Amsterdam 316 | Ninguno |
| Francisco Covarrubias 100 | Ninguno |
| Rosedal 7 | Ninguno |
| Torreón 5 | Ninguno |
| Iztaccihuatl 12 | Ninguno |
| Gabriel Mancera 332 | Ninguno |
| Diagonal San Antonio 914 | Ninguno ($400 observado, por confirmar) |
| Obrero Mundial 530 | Ninguno |
| Tecamachalco 109 | 10 % del mantenimiento en los dos recargos, hasta tener los montos en pesos (R25) |
| Montpellier J1 | 20 % del mantenimiento en los dos recargos, hasta tener los montos en pesos (R25) |
| Montpellier J2 | 20 % del mantenimiento en los dos recargos, hasta tener los montos en pesos (R25) |
| Chartres K1 | Ninguno |
| Chartres K2 | Ninguno |

- Recargos: donde la regla no se conoce, los dos quedan desactivados y la validación no ofrece ninguno. Cuando la clienta confirme un monto, se escribe en el panel del condominio. El comando de abajo solo rellena los recargos de un condominio que no tiene ninguno: nunca pisa los escritos en el panel.
- Esta tabla la aplica el comando `python manage.py configurar_opciones_pago --administradora <nombre>` (tarea 1.15).
- R10. El formulario de validación solo muestra los recargos y las cuotas extraordinarias activos del condominio.
- R11. Cualquier condominio puede tener una o varias cuotas extraordinarias activas (por ejemplo, para un proyecto mayor). **Decidido.** Cuando hay una activa, su opción aparece en la validación. Las parcialidades siguen el calendario: la parcialidad 1 corresponde al mes de la primera parcialidad, la 2 al mes siguiente, y así hasta la última; después la cuota queda terminada. Un pago atrasado usa la parcialidad del mes pagado. **Decidido.**
  Una cuota extraordinaria puede aplicarse solo a algunas unidades y cada unidad puede tener su propio monto por parcialidad (por ejemplo, una unidad que debe dinero paga otra cantidad). Al crearla, el personal elige las unidades activas a las que se aplica (todas marcadas al inicio) y el monto de cada una, prellenado con el monto común. La validación propone el monto de la unidad del comprobante, y una unidad a la que no se aplica no ve esa opción. Si se marcan todas las unidades activas con el monto común, la cuota se aplica a todas las unidades, también a las que se den de alta después; si no, solo a las elegidas. Las cuotas creadas antes de esta regla se aplican a todas las unidades con su monto. **Decidido** (tarea 1B.7).
- R12. Cuotas extraordinarias vigentes al iniciar: Montpellier J1/J2 ($300 sumados al mensual + 3,100 en recibo separado, parcialidad 2/5), Chartres K1/K2 (2,000 en recibo separado, parcialidad 4/6), Tecamachalco 109 (recibo separado, parcialidad 1/3).
- R13. Un recargo en porcentaje se calcula sobre el mantenimiento únicamente, nunca sobre la cuota extraordinaria (observado en Montpellier: 20 % de 2,200 = 440).
- R14. La cuota de mantenimiento es por unidad, no por condominio.

### 7.4 Condominios
- R15. Se puede dar de alta un condominio nuevo en cualquier momento. **Decidido.**
- R16. Cuando un condominio deja la empresa, primero se da de baja (reversible, conserva los datos) y después se puede **eliminar por completo**: unidades, personas, cuotas, comprobantes y recibos, con sus archivos, sin guardar nada. Es irreversible. Sus folios no se reutilizan. **Decidido** (2 de enero de 2027). Hasta que se desarrolle la tarea 2.11, solo existe la baja.

### 7.5 Comprobantes y envío
- R17. El recibo se envía a la persona que paga (normalmente el propietario). **Decidido.** Se envía a un solo número por unidad, el del dueño, que registra la administración. **Decidido** (1 de enero de 2027).
- R18. La página pública nunca muestra nombres, montos ni adeudos; como mucho "Condominio – Depto". Tampoco el nombre de la administradora: su barra superior solo lleva el logo de la administradora, centrado, y queda vacía si no hay logo (tarea 1B.10).
- R19. Solo se aceptan imágenes (JPG, PNG, HEIC) y PDF, de hasta 10 MB por archivo. **Decidido** (límite de tamaño: 14 de diciembre de 2026).
- R20. El PDF del recibo se comparte por un enlace privado difícil de adivinar (el envío por botón no permite adjuntar archivos).
- R22. Un comprobante duplicado (mismo archivo, misma huella) se acepta como pendiente y se señala al personal, con los comprobantes anteriores de ese archivo en cualquier unidad de la misma administradora; el sistema no lo rechaza solo. A quien lo sube solo se le avisa si su propia unidad ya había enviado ese archivo y no fue rechazado (R18). **Decidido** (14 de diciembre de 2026). Solo se detecta el mismo archivo: otra foto del mismo comprobante no se reconoce como duplicado.
- R26. Límite de subidas en las páginas públicas, contra abusos: como máximo 10 comprobantes guardados por hora para una misma unidad y 30 intentos por hora desde una misma dirección IP (más alto, porque varios vecinos pueden compartir red), sumando las dos entradas. Al superarlo no se guarda nada y se muestra un aviso para intentarlo más tarde; ver las páginas nunca se bloquea. Los dos valores son configurables. **Decidido** (2 de enero de 2027, tarea 2.7).

### 7.6 Empresas administradoras
- R21. Ningún usuario puede ver ni modificar datos de otra administradora.
- R23. Una administradora por dominio: las páginas públicas que no dependen de una unidad (inicio y entrada B) toman la administradora del dominio de la dirección. Si ningún dominio coincide y solo existe una administradora, se usa esa aunque no tenga dominio; si hay varias, esas páginas no muestran logo ni condominios. **Decidido** (tarea 1B.10).

## 8. Criterios de aceptación

**H1 — Subir comprobante**
- CA1. Al abrir el enlace directo de Montpellier J1-404, la página muestra "Montpellier J1 – Depto 404" sin pedir elegir nada.
- CA2. Un enlace con un código inexistente o regenerado muestra un mensaje de error y no permite subir nada.
- CA3. En la página general, la lista de condominios no incluye ningún condominio dado de baja.
- CA27. Con dos administradoras en dominios distintos, cada dominio muestra su logo y solo sus condominios; un enlace directo de una unidad sigue funcionando en cualquier dominio y muestra el logo de su administradora (R23).
- CA4. Un archivo de tipo no permitido (por ejemplo .docx) es rechazado con un mensaje claro.
- CA5. Tras subir, el comprobante aparece como "pendiente" en la cola de validación.

**H2 — Validar**
- CA6. Al validar un comprobante de Rosedal 7, el formulario no muestra ningún recargo ni cuota extraordinaria (mientras no haya uno activo). Ningún condominio muestra las opciones "varios meses", "anual" ni "parcial" (R24).
- CA7. Al validar Tecamachalco 109 con cuota 4,754, un recargo del 10 % y "tarde en el mes" elegido, el recargo propuesto es 475.40 y el total es 5,229.40.
- CA8. Al validar Montpellier J1 con mantenimiento 2,200 + extraordinaria sumada 300, un recargo del 20 % y "tarde en el mes" elegido, el recargo es 440 y el total 2,940.
- CA28. En un condominio con recargo A de 440 y B de 600, un mantenimiento de 2,200 da 2,640 si se paga tarde en el mes y 2,800 si se paga a partir del mes siguiente; con los dos desactivados, el formulario no ofrece ningún recargo (R25, tarea 2.3; montos de ejemplo).
- CA9. Si se activa una cuota extraordinaria en Amsterdam 316, su opción aparece en la siguiente validación de ese condominio.
- CA10. Un comprobante rechazado guarda el motivo y no consume folio.
- CA11. Si se sube dos veces el mismo archivo, el sistema avisa del duplicado: el personal ve los comprobantes anteriores de ese archivo, y quien lo sube de nuevo para la misma unidad ve que ya se había recibido (R22).

**H3 — Generar recibo**
- CA12. Si el último folio emitido es 14725, el siguiente recibo lleva el folio 14726.
- CA13. Al validar a la vez desde dos sesiones, los dos recibos tienen folios distintos y consecutivos.
- CA14. Un total de 4,754.00 se escribe "CUATRO MIL SETECIENTOS CINCUENTA Y CUATRO PESOS 00/100 M.N.".
- CA15. Un total de 5,229.40 se escribe "CINCO MIL DOSCIENTOS VEINTINUEVE PESOS 40/100 M.N.".
- CA16. Mantenimiento + extraordinaria en recibo separado producen dos recibos con dos folios.
- CA17. El PDF, comparado con el recibo actual del mismo pago, contiene los mismos campos en la misma posición.
- CA18. Cambiar la cuota de una unidad no modifica ningún recibo emitido antes.

**H4 — Enviar por WhatsApp (por botón)**
- CA19. Al presionar "Enviar por WhatsApp", se abre WhatsApp (app o WhatsApp Web) en el chat del teléfono registrado del condómino, con el mensaje escrito.
- CA20. El mensaje incluye el enlace al PDF del recibo y el enlace directo de subida de esa unidad.
- CA21. El enlace al PDF abre el recibo correcto; cambiar un carácter del enlace no da acceso a ningún otro recibo.
- CA22. El recibo queda marcado como "enviado" con fecha y usuario, y el botón sigue disponible para reenviarlo.
- CA29. Un recibo corregido conserva su folio, su fecha y su enlace; el contador de folios no avanza; la versión anterior se abre en el panel igual que era, con el motivo de la corrección; y el recibo vuelve a quedar pendiente de envío (R4, tarea 2.8).

**Separación entre administradoras**
- CA23. Un usuario de la administradora A no ve en ninguna pantalla condominios, recibos ni comprobantes de la administradora B.
- CA24. El primer recibo de una administradora nueva no consume folios de otra.

**H5 — Configurar condominios**
- CA25. Se puede crear un condominio con sus unidades sin intervención técnica.
- CA26. Un condominio dado de baja deja de aparecer en la página pública y en la cola, y sus recibos emitidos siguen consultables mientras no se elimine por completo (R16).

## 9. Restricciones técnicas

- **Volumen**: 13 condominios, ~420 recibos al mes, menos de 500 mensajes de WhatsApp al mes. Pocos usuarios internos.
- **Usuarios**: muchos condóminos son adultos mayores, sin cuenta de Google en todos los casos. Sin login para ellos; interfaz simple, pensada para el celular.
- **WhatsApp**: la empresa tiene la app WhatsApp Business en una línea separada de la personal. Acepta pagar un costo pequeño por mensaje. MVP: envío por botón (enlace `wa.me`), sin API. Para el envío automático (H10), propuesta: conectar esa línea a la API de WhatsApp en modo *coexistence* (la línea sigue funcionando en el teléfono y la app envía mensajes automáticos desde ella).
- **Presupuesto**: la primera versión debe poder desarrollarse y probarse sin pagar hosting. La producción la paga la empresa administradora. **Decidido.**
- **Datos personales**: nombres, teléfonos y comprobantes bancarios. Acceso restringido, archivos privados, respaldos y aviso de privacidad.
- **Desarrollo**: con datos de prueba; los datos reales no se suben a un repositorio público.
- **Plataforma (decidido)**: Python con Django + PostgreSQL, desplegado con Docker Compose.
  - Desarrollo: en la PC del autor; demos mediante un túnel (Cloudflare Tunnel o ngrok).
  - Piloto: en la base local del autor (tarea 1.15).
  - Producción (**aprobada por la clienta**, diciembre de 2026): servidor DigitalOcean de 2 GB de RAM y 50 GB de disco en EE. UU. (≈ 12 USD/mes), administrado con Dokploy (HTTPS automático con Let's Encrypt), con copia diaria y cifrada de la base de datos y los comprobantes en Backblaze B2, otra empresa, y una prueba de restauración antes de arrancar. Las cuentas y el dominio van a nombre de la empresa, que paga con su tarjeta. Dominio propuesto: `dufore.com.mx`, con la aplicación en `pagos.dufore.com.mx` (por confirmar).
- **Arquitectura (decidido)**: *monolito modular*, un solo proyecto Django desplegado como una sola aplicación, dividido en módulos (*apps* de Django) con fronteras claras:
  - `administradoras`: empresas, usuarios, roles
  - `condominios`: condominios, unidades, condóminos, cuotas, recargos
  - `cobranza`: comprobantes, recibos, folios, PDF
  - `comunicacion`: WhatsApp (botón en el MVP, API después)
  - Módulos futuros posibles: reservas, mantenimiento, asambleas, contabilidad, portal del condómino.
- **Librerías previstas**: fpdf2 para el PDF del recibo (decidido en la tarea 1.11 en lugar de WeasyPrint, que en Windows necesita instalar GTK/Pango aparte), con la fuente libre D-DIN Condensed, parecida a la DIN Condensed del recibo actual; una cola de tareas ligera (Django-Q2 o Huey) cuando llegue el envío automático.

## 10. Decisiones y su porqué

| Decisión | Por qué |
|---|---|
| Sin cuentas para condóminos | Público mayor; el login sería una barrera. La validación humana compensa el riesgo. |
| Dos entradas: enlace directo + selección manual | El enlace evita errores de selección; la página general cubre a quien solo busca el sitio. |
| Sin QR | No se planea material impreso. |
| Folio global continuo | Es como funciona hoy. |
| Corrección con el mismo folio | Es como funciona hoy; no rompe la numeración. |
| Recibo idéntico al actual | Continuidad para los condóminos. |
| Sin CFDI | No se necesita. |
| Recargos configurables por condominio | Las asambleas pueden cambiar las reglas. Todos los condominios pagan solo mensualidades (R24). |
| Cuotas extraordinarias posibles en cualquier condominio | Pueden aparecer con cualquier proyecto mayor. |
| Meses cubiertos guardados como datos, no como texto | Permite la lista de no pagados. |
| Solo recibos, sin saldos, en esta versión | Los saldos requieren cuentas; se dejan para una fase posterior. |
| Django + PostgreSQL en VPS (en lugar de Next.js + Vercel + Supabase) | Panel de administración incluido; Python ya conocido; PDF y transacciones de folio sencillos en un servidor normal; producción ~12 USD/mes contra ~45 USD/mes, porque el plan gratuito de Vercel no permite uso comercial y Supabase gratuito se pausa sin actividad y no tiene respaldos. |
| Monolito modular, sin Kubernetes ni microservicios | Una sola persona desarrolla y mantiene; un solo despliegue es mucho más simple. Los módulos con fronteras claras permiten crecer hacia una app completa de gestión de condominios y, si algún día hace falta, extraer una parte. |
| Entidad Administradora desde el inicio (multi-tenant) | Existe la posibilidad de vender el sistema a otras administradoras. Agregarla ahora cuesta poco; agregarla después, con datos reales cargados, sería una migración costosa. |
| Envío por botón en el MVP | No depende de los trámites de Meta (verificación, plantillas, coexistence), es gratis y funciona desde el primer día. La persona de administración decide cada envío. |

## 11. Etapas

**MVP** — H1, H2, H3, H4 (envío por botón) y H5; H8 (exportación a Excel), adelantada en la fase 1B.
- Importación del Excel, configuración de los 13 condominios, PDF idéntico, contador de folios.
- Corre en local; piloto con 1 o 2 condominios.

**v2** — H6 lista de no pagados, H7 corrección con versión, H9 gestión de usuarios; al final, H10 envío automático, cuando los trámites de Meta estén listos.
- Paso a producción: hosting pagado por la empresa, dominio, respaldos, aviso de privacidad.

**v3** — cuentas de condómino y saldos; pagos parciales con seguimiento; pagos en línea.

## 12. Preguntas abiertas

**Producto**
1. **Respondida**: la aplicación se llama "Mis Recibos" (2 de enero de 2027).
2. Envío automático (H10): **aprobado, pero se deja para el final**; falta la cuenta de Meta Business (pregunta 11).

**Reglas de negocio**
3. Recargos (R25): ¿qué condominios cobran el recargo A, el B o ambos, de cuántos pesos y desde qué día del mes? ¿Diagonal San Antonio cobra $400? En Tecamachalco la cuota cambia según el departamento: ¿un mismo monto para todos o uno por departamento? La clienta quedó en mandar el detalle. Mientras no se confirme, siguen los porcentajes de la tabla 7.3 y el personal puede corregir el monto al validar.
   Si alguien paga varios meses atrasados juntos (R24), ¿el recargo se cobra una vez o por cada mes atrasado? Mientras tanto, el personal escribe el monto.
4. Chartres: cuando alguien paga dos parcialidades juntas (por ejemplo 4,000), ¿es un recibo "4/6 y 5/6" o dos recibos?
5. **Respondida**: al irse un condominio se elimina todo, también los recibos (R16).
6. **Respondida**: el personal tiene los mismos permisos que la directora (sección 4).
7. **Respondida en parte**: en la selección manual (entrada B) sí se pedirá un dato extra para reducir errores (2 de enero de 2027, tarea 2.17). Falta elegir cuál (por ejemplo, el teléfono registrado).
8. **Respondida**: a un solo número, el del dueño (R17).
9. Confirmar el folio inicial (14726) una vez limpiados los duplicados.

**WhatsApp y cuentas externas**
10. **Respondida**: sí usan WhatsApp Web o de escritorio. Avisarles antes de H10: al conectar la API se desvinculan los dispositivos secundarios.
11. ¿La empresa ya tiene una cuenta de Meta Business verificada? La clienta lo está revisando.

**Comerciales**
12. Contrato: el precio es el de la cotización del 19 de diciembre de 2026, **acordado**. Faltan el mantenimiento mensual (en blanco en la cotización), la propiedad del código y el alcance del soporte.
13. Texto del aviso de privacidad y responsable de los datos.
