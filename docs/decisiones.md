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

**Por qué**: con Django fuera de Docker, el editor, `runserver` y los tests funcionan igual que antes y los errores son más fáciles de leer. Usar PostgreSQL en todas partes evita sorpresas: la numeración de folios sin duplicados (R3) depende del bloqueo de filas de PostgreSQL, que SQLite no tiene. El contenedor de Django llegará con el paso a producción (tarea 2.14).

## 2026-12-14 — Configuración con django-environ

**Decisión**: la configuración se lee de variables de entorno con `django-environ`, que en local las carga desde `.env`. La base de datos se describe con una sola variable `DATABASE_URL`. `DJANGO_SECRET_KEY` y `DATABASE_URL` son obligatorias, y `DJANGO_DEBUG` está desactivado por defecto.

**Alternativas**: `python-dotenv` con `os.environ`; valores por defecto para todo.

**Por qué**: `django-environ` convierte los valores a su tipo (booleanos, listas, la URL de base de datos) sin código propio. Hacer obligatorias la clave y la base de datos impide que producción arranque por error con valores de desarrollo.

## 2026-12-14 — Modelo de usuario propio y filtro por administradora que falla cerrado

**Decisión**: `AUTH_USER_MODEL = "administradoras.Usuario"`, un modelo propio que hereda de `AbstractUser` y añade `administradora` y `rol` (Directora o Personal). Cada modelo de negocio hereda del modelo abstracto `PerteneceAAdministradora`, que añade el campo `administradora` y el método `para_usuario(usuario)`. Ese método devuelve solo las filas de la administradora del usuario, y nada si el usuario no tiene administradora o no ha iniciado sesión. Los usuarios sin administradora son solo cuentas de soporte técnico (superusuario).

**Alternativas**: el `User` de Django con un perfil aparte; filtrar a mano en cada vista; un esquema de PostgreSQL por administradora.

**Por qué**: cambiar el modelo de usuario con datos cargados es muy costoso, así que se define desde la primera migración, con un rol ampliable para futuras cuentas de condómino (3.2). Un único filtro reutilizable evita olvidar el `filter` en alguna vista (R21, CA23). Fallar cerrado hace que un error de configuración oculte datos en lugar de mostrar los de otra empresa. Un esquema por administradora es más complejo y no se justifica con una sola empresa al inicio.

## 2026-12-14 — Panel propio protegido por LoginRequiredMiddleware

**Decisión**: el personal trabaja en `/panel/`, con pantallas propias, y entra por `/login/` con las vistas de login y logout de Django. El `/admin/` de Django queda solo para soporte técnico. `LoginRequiredMiddleware` (Django 5.1+) exige sesión en todas las páginas; las públicas se marcan con `login_not_required`, y un test comprueba que la lista de páginas públicas es exactamente la esperada. El logout se hace solo por POST.

**Alternativas**: `LoginRequiredMixin` o `@login_required` en cada vista del panel; usar el `/admin/` de Django como panel del personal.

**Por qué**: con el middleware, olvidar proteger una pantalla nueva no la deja abierta (falla cerrado); el error contrario solo pide un login de más y lo detecta el test de páginas públicas. El `/admin/` no aplica el filtro por administradora (R21) y no está pensado para usuarios no técnicos. Las próximas páginas públicas (subida de comprobantes, 1.4 y 1.5, y enlace al PDF, 1.12) deberán marcarse con `login_not_required` y añadirse a ese test.

## 2026-12-14 — Modelos de condominios: la administradora se alcanza por relación

**Decisión**: solo `Condominio` guarda `administradora`. `Unidad`, `CuotaUnidad` y `Condomino` la alcanzan por sus relaciones, y su filtro `para_usuario` sigue esa ruta (`ruta_administradora`, por ejemplo `"condominio__administradora"`). Un condominio se da de baja con `fecha_baja` (vacía = activo), no con un campo sí/no aparte. La cuota nunca se edita: cada cambio es una fila nueva de `CuotaUnidad` con su `vigente_desde`, y `unidad.cuota_vigente(fecha)` dice cuál aplicaba. El código de enlace de la unidad se genera con `secrets.token_urlsafe(16)` y es único. Las relaciones usan `PROTECT` (nada se borra en cascada) y las reglas de datos (montos positivos, moratorio coherente, fechas, teléfono solo con dígitos) son restricciones de la base de datos.

**Alternativas**: copiar `administradora` en cada modelo; un campo `activo` más una fecha de baja; editar la cuota y guardar el historial aparte; restricciones solo en formularios.

**Por qué**: una sola fuente de verdad evita que una unidad quede ligada a una administradora distinta de la de su condominio. Un solo campo de baja no puede contradecirse. El historial de cuotas en filas es la base de CA18. `secrets` es el generador de Python pensado para secretos, sin dependencias nuevas. Con `PROTECT` y las restricciones en la base, los datos inválidos se rechazan aunque vengan de un script o de la importación (1.14), y no se pierden recibos por borrar un condominio (qué hacer con los datos de una baja sigue abierto, pregunta 5 del cahier).

## 2026-12-14 — Pantallas de condominios: vistas genéricas que solo ven los datos de la administradora

**Decisión**: las pantallas de H5 viven en `/panel/condominios/` y usan las vistas genéricas de Django (`ListView`, `CreateView`, `UpdateView`, `DetailView`). Un mixin común (`DatosDelUsuarioMixin`) obtiene siempre los datos con `para_usuario`, así que un objeto de otra administradora responde 404. El objeto padre (la administradora del condominio, el condominio de la unidad, la unidad del condómino o de la cuota) lo pone la vista a partir del usuario o de la URL, nunca del formulario. Dar de baja un condominio, reactivarlo y regenerar el código de enlace solo funcionan por POST. Una unidad se da de baja desmarcando "activa" y un condómino poniendo su fecha de fin. Las cuotas solo se agregan, nunca se editan. Solo se agregan unidades a condominios activos. Por ahora la Directora y el Personal pueden hacer todo (pregunta 6 del cahier sin responder).

**Alternativas**: el `/admin/` de Django; vistas escritas a mano; responder 403 en lugar de 404; borrar en lugar de dar de baja.

**Por qué**: las vistas genéricas resuelven el ciclo formulario → validar → guardar → redirigir sin repetir código. Responder 404 no revela que el objeto existe en otra empresa (R21). Tomar el padre del formulario permitiría crear datos en otra administradora con solo cambiar un número. Un enlace (GET) puede dispararse por accidente (precarga del navegador, clic de un robot), un POST no. Los formularios repiten las restricciones de la base de datos para mostrar mensajes claros, y comprueban a mano la unicidad del nombre y del identificador (sin distinguir mayúsculas), porque Django no la revisa cuando un campo de la regla (la administradora o el condominio) no está en el formulario.

## 2026-12-14 — Cuotas extraordinarias: la parcialidad sigue el calendario

**Decisión**: `CuotaExtraordinaria` vive en la app `condominios` y pertenece a un Condominio; un condominio puede tener varias activas a la vez (R11). Guarda `primer_mes` (el día 1 del mes de la parcialidad 1) y la parcialidad de cualquier fecha se calcula: la *n* es el número de meses desde `primer_mes` más uno, entre 1 y el total de parcialidades. Antes de `primer_mes` todavía no empieza; después de la última está terminada. Un pago atrasado usa la parcialidad del mes pagado. En el panel se crea desde la ficha del condominio (solo si está activo), se desactiva y se reactiva por POST, y no se edita: un error se corrige desactivando y creando otra (tarea quitada después).

**Alternativas**: un contador "parcialidad actual" que el personal avanza a mano; una cuenta por unidad según sus recibos.

**Por qué**: con el calendario, la parcialidad de un mes no depende de que alguien recuerde avanzar un contador, y es la misma para todas las unidades, como en los recibos actuales (R12: Montpellier 2/5, Chartres 4/6). La cuenta por unidad dependería de los recibos (1.11) y de la pregunta abierta 4 (pagar dos parcialidades juntas); se puede añadir más adelante si hace falta.

## 2026-12-14 — Subida de comprobantes: archivos privados y tipo comprobado por contenido

**Decisión**: el modelo `Comprobante` vive en la app `cobranza`, pertenece a una `Unidad` y alcanza su administradora por ella (`unidad__condominio__administradora`). La página pública `/subir/<código>/` (entrada A) muestra solo "Condominio – Depto" (R18) y acepta un archivo y un teléfono opcional. Un código inexistente o regenerado, una unidad inactiva o un condominio dado de baja responden 404 con un mensaje y sin formulario. Tras subir, la página redirige a una confirmación. El tipo se comprueba por la extensión y por los primeros bytes del contenido (JPG, PNG, HEIC, PDF), con un máximo de 10 MB (R19). El archivo se guarda en `MEDIA_ROOT` con un nombre aleatorio y no se publica por ninguna URL. Ya se guarda su huella SHA-256 para la detección de duplicados (1.6), pero no se rechaza nada por duplicado todavía.

**Alternativas**: comprobar solo la extensión o el tipo que declara el navegador; `ImageField` con Pillow; servir los archivos con `MEDIA_URL`; conservar el nombre original del archivo.

**Por qué**: la extensión y el tipo declarado los decide quien sube el archivo, los primeros bytes no se falsifican por accidente. Pillow no lee HEIC sin un complemento extra y no sirve para PDF. Los comprobantes contienen datos bancarios: publicarlos en una carpeta abierta permitiría verlos a quien adivine o reciba la dirección, así que el personal los verá con una vista protegida (1.7). El nombre original puede contener el nombre de la persona, y uno aleatorio no se puede adivinar. Redirigir tras el envío evita que recargar la página suba el archivo otra vez.


## 2026-12-14 — Página general de subida: dos pasos y sin revelar el enlace directo

**Decisión**: la entrada B vive en `/subir/` (lista de condominios) y `/subir/condominio/<id>/` (desplegable de departamentos más el mismo formulario de la entrada A). La página de inicio enlaza a `/subir/`. Solo se listan condominios activos con al menos una unidad activa (CA3, CA26), y el desplegable solo ofrece las unidades activas de ese condominio: el formulario rechaza cualquier otro valor, aunque se manipule la petición. Las dos entradas guardan el comprobante con la misma función; la B lo marca como `seleccion_manual`. La confirmación de la entrada B tiene su propia dirección y toma la unidad de la sesión, en lugar de redirigir a la confirmación de la entrada A. Un condominio inexistente, dado de baja o sin unidades activas responde 404 con un mensaje y un enlace a la lista.

**Alternativas**: una sola página con dos desplegables encadenados por JavaScript; redirigir a la confirmación de la entrada A; poner el número de la unidad en la dirección de la confirmación.

**Por qué**: dos pantallas sin JavaScript funcionan en cualquier celular y con conexiones lentas. La confirmación de la entrada A lleva en la dirección el código de enlace de la unidad: reutilizarla permitiría obtener el enlace directo de cualquier departamento con solo elegirlo. La sesión recuerda la unidad sin ponerla en la dirección; si falta (otra pestaña u otro celular), la confirmación muestra solo el condominio. No se pide ningún dato extra para reducir errores mientras la pregunta 7 del cahier siga abierta (tarea 2.17).

## 2026-12-14 — Comprobantes duplicados: se aceptan y se señalan

**Decisión**: un comprobante cuyo archivo tiene la misma huella SHA-256 que otro se guarda igual, como pendiente (R22). `comprobante.duplicados()` devuelve los otros comprobantes con esa huella en cualquier unidad y estado, solo dentro de la misma administradora. El personal los verá en la cola de validación (1.7); mientras tanto, el `/admin/` de soporte marca los duplicados y enlaza a las copias. En la página pública, la confirmación avisa una sola vez (mensaje de Django) que el archivo ya se había recibido, solo si la misma unidad lo había enviado antes y no fue rechazado.

**Alternativas**: rechazar el duplicado en la página pública; buscar duplicados solo en la misma unidad; avisar al condómino de cualquier coincidencia; comparar imágenes parecidas.

**Por qué**: rechazar solo podría perder un pago legítimo (por ejemplo, un comprobante rechazado por error que se vuelve a enviar); la persona de administración decide y, si lo rechaza, no consume folio (CA10). Buscar en todas las unidades detecta el caso más sospechoso, un mismo comprobante usado para dos departamentos. Avisar al condómino de otra unidad revelaría información de otros (R18). Comparar imágenes parecidas necesita librerías y da falsos positivos; la huella exacta basta para el error más común, enviar dos veces el mismo archivo.

## 2026-12-14 — Cola de validación: archivo protegido, formulario prellenado y rechazo condicional

**Decisión**: la cola vive en `/panel/comprobantes/` y lista los comprobantes pendientes de la administradora, el más antiguo primero, sin los de condominios dados de baja (`Comprobante.objects.en_cola()`, CA26). Cada uno marca si es duplicado (R22). La ficha `/panel/comprobantes/<id>/` funciona en cualquier estado, para que los enlaces a los duplicados lleven a los anteriores con su estado y su motivo. El archivo se entrega solo por `/panel/comprobantes/<id>/archivo/`, que lo busca con `para_usuario` (404 si es de otra administradora), con un nombre neutro y sin caché compartida. JPG y PNG se muestran dentro de la página; PDF y HEIC se abren con un enlace. El formulario se prellena con el condómino, la cuota y el mes de la **fecha de subida**, y solo tiene las opciones activas del condominio y las cuotas extraordinarias activas con parcialidad en ese mes (R10, CA6, CA9). En 1.7 no se envía: el botón "Validar" llega con los montos, el folio y el recibo (1.8 a 1.11). El rechazo exige motivo, solo por POST, y guarda quién y cuándo (`revisado_por`, `fecha_revision`). Es un único `UPDATE` condicionado a que siga pendiente, y la base de datos rechaza un rechazo sin motivo.

**Alternativas**: publicar los archivos con `MEDIA_URL`; prellenar con el mes de hoy; un botón "Validar" que solo cambie el estado; leer el estado y luego guardar (`save()`).

**Por qué**: los comprobantes tienen datos bancarios, así que pasan por la misma comprobación de usuario que el resto del panel (decisión de 1.4). El mes de subida es el que normalmente se paga y no cambia si la cola se atiende días después. Validar sin recibo crearía datos a medias. Con un `UPDATE` condicional, si dos personas actúan a la vez sobre el mismo comprobante, solo una gana y la otra ve un aviso; leer y luego guardar dejaría que la segunda pisara a la primera.

## 2026-12-15 — Montos de la validación: cálculo en el servidor y vista previa en JavaScript

**Decisión**: el cálculo vive en `app/cobranza/montos.py`, en funciones puras con `Decimal` y redondeo a centavos "mitad hacia arriba". El moratorio se calcula solo sobre el mantenimiento (R13): porcentaje del mantenimiento o monto fijo, según el condominio. El total del recibo es mantenimiento + extraordinarias sumadas al mensual + moratorio (R6); las extraordinarias en `recibo_separado` se muestran aparte, cada una con su monto (serán otro recibo, CA16). La casilla "Pago tardío" y el campo "Moratorio" solo aparecen si el condominio tiene regla de moratorio. El moratorio es editable: vacío usa el propuesto, 0 lo perdona, y escribir un moratorio sin marcar "Pago tardío" es un error, no se descarta en silencio. El botón "Calcular" (POST, no guarda nada) recalcula en el servidor; un script pequeño (`cobranza/montos.js`) muestra lo mismo al instante mientras se escribe, contando en centavos enteros. "Varios meses" no multiplica la cuota: el personal escribe el mantenimiento total (tarea 2.2). El botón "Validar" sigue desactivado hasta 1.11.

**Alternativas**: solo el botón "Calcular", sin JavaScript; solo JavaScript; calcular con `float`; prellenar el moratorio en el campo.

**Por qué**: el servidor es la única fuente de verdad y se prueba con tests sencillos (CA7, CA8); el script solo ahorra un clic en cada comprobante, y si falla la página sigue funcionando con el botón. `float` no guarda 0.10 exacto y los centavos se desviarían. Un moratorio prellenado quedaría desfasado si el personal cambia el mantenimiento; con el campo vacío, el propuesto siempre sigue al mantenimiento escrito.

## 2026-12-15 — Folios: un contador por administradora con bloqueo de fila

**Decisión**: `ContadorFolios` (app `cobranza`) tiene una fila por administradora (`OneToOneField`) con el **último** folio emitido, `ultimo_folio` (0 = ninguno; nunca negativo). El único modo de tomar un folio es `reservar_folio(administradora)` en `app/cobranza/folios.py`: lee el contador con `select_for_update()` (`SELECT … FOR UPDATE` de PostgreSQL), le suma uno y lo guarda. Exige estar dentro de `transaction.atomic()` y da un error claro si no. Si la administradora aún no tiene contador, se crea al pedir el primer folio, empezando en 1 (CA24). El folio inicial de Dufore (14725 → 14726, R2) lo fijará la importación (1.14); mientras tanto, soporte puede ajustarlo en `/admin/`. Los tests de concurrencia usan hilos con su propia conexión contra PostgreSQL y comprueban que la segunda sesión espera a la primera (CA13).

**Alternativas**: calcular el siguiente folio como el máximo de los recibos + 1; una secuencia de PostgreSQL por administradora; un `UPDATE … SET ultimo_folio = ultimo_folio + 1` sin bloqueo explícito; guardar el *siguiente* folio en lugar del último.

**Por qué**: el máximo + 1 da el mismo número a dos validaciones simultáneas, que es justo el error de hoy (folios duplicados). Una secuencia de PostgreSQL no se deshace con la transacción: un recibo que falla dejaría un hueco, como el 14330 que falta en el Excel, y habría que crear una por administradora. Con el bloqueo de fila, si el recibo falla, la transacción se deshace y el folio vuelve al contador. `select_for_update` deja la regla escrita en Python y se prueba igual que el resto. Guardar el último folio coincide con CA12 y con lo que trae el Excel.

## 2026-12-16 — Total en letra: función propia, con acentos

**Decisión**: el total en letra (R7) lo escribe `total_en_letra(monto)` en `app/cobranza/letra.py`, una función pura escrita para el proyecto, sin librería. Redondea a centavos "mitad hacia arriba", como `montos.py`, y acepta de 0 a 999,999,999.99 (los campos del formulario no pasan de 99,999,999.99). Usa mayúsculas con acentos y las formas cortas delante del sustantivo ("UN PESO", "VEINTIÚN PESOS", "CIENTO UN MIL", "MIL" y no "UN MIL", "UN MILLÓN DE PESOS"). `Montos.total_en_letra` la expone a la página y al recibo (1.11). En la ficha del comprobante se muestra bajo el total; si el script de vista previa cambia el total, oculta el texto y pide pulsar «Calcular», porque el texto solo lo escribe el servidor.

**Alternativas**: la librería num2words, prevista en el cahier; escribir el total en letra también en JavaScript; mayúsculas sin acentos.

**Por qué**: num2words escribe "VEINTIUNO" y "UNO" donde un recibo dice "VEINTIÚN PESOS" y "UN PESO", así que habría que corregir sus resultados y además sería una dependencia nueva; la regla completa cabe en unas 60 líneas probadas caso por caso. Repetirla en JavaScript daría dos versiones que mantener al día. Los acentos son la ortografía correcta y se eligieron así.

## 2026-12-16 — Recibo en PDF: fpdf2, posiciones medidas y emisión en una transacción

**Decisión**: el recibo (`Recibo`, app `cobranza`) copia al emitirse todo lo que imprime (condómino, domicilio, depto., montos, total en letra, meses) y guarda su PDF, generado una sola vez (CA18). Guarda su propia `administradora`, aunque la unidad lleve a ella, para que una restricción única (administradora, folio) impida un folio repetido; la base también exige que el total sea la suma de sus partes (R6). El PDF lo dibuja fpdf2 en A5 horizontal con la fuente libre D-DIN Condensed (`app/cobranza/fuentes/`, licencia SIL OFL). `recibo_pdf.disposicion()` es una función pura que dice qué texto va en qué posición, medida en la plantilla Word actual; los tests comprueban esas posiciones (CA17) sin leer PDFs. El logo, la firma y el firmante son datos de la Administradora, subidos en `/admin/` y guardados en `MEDIA_ROOT`; si faltan, el PDF sale sin ellos. `emision.emitir_recibos()` bloquea el comprobante (`select_for_update`), emite el recibo de mantenimiento si su total es mayor que 0 y uno por cada extraordinaria en `recibo_separado` (CA16), con folios consecutivos, y marca el comprobante como validado, todo en un `transaction.atomic()`; si algo falla, borra los PDF ya escritos. Un recibo separado imprime "CUOTA EXTRAORDINARIA n/m" en MES, como los actuales, y un monto en cero se imprime "$ -".

**Alternativas**: WeasyPrint (HTML → PDF), previsto en el cahier; ReportLab; generar el PDF cada vez que se pide; alcanzar la administradora solo por la unidad; DIN Condensed o Helvetica.

**Por qué**: WeasyPrint necesita en Windows las librerías GTK/Pango instaladas aparte, y en la CI paquetes del sistema; fpdf2 se instala con pip en todas partes y coloca cada texto en coordenadas exactas, que es lo que pide "idéntico al actual". Guardar el PDF evita que un logo o una firma nuevos cambien recibos ya emitidos. Separar las posiciones del dibujo permite probar CA17 con asserts simples. DIN Condensed es comercial y el repo es público; D-DIN Condensed es libre y casi igual, y Helvetica es más ancha. El logo y la firma (de una persona real) no pueden ir en un repo público. Con el bloqueo del comprobante, dos validaciones simultáneas no emiten dos juegos de recibos; con la transacción, un fallo no deja folios perdidos (nota de 1.9).

## 2026-12-16 — Enlace privado del recibo: código secreto propio y sin caducidad

**Decisión**: cada `Recibo` tiene un `codigo_descarga` único de 43 caracteres, hecho con `secrets.token_urlsafe(32)` (256 bits de azar). El condómino abre su PDF en `/recibo/<código>/`, página pública (`login_not_required`) que busca el recibo solo por el código exacto. Responde el PDF para verlo en el navegador (`inline`) con `Cache-Control: private, no-store`, `X-Robots-Tag: noindex` y `Referrer-Policy: no-referrer`. Un código inexistente o un PDF que falta dan la misma página 404, sin ningún dato. El enlace no caduca y sigue funcionando aunque el condominio o la unidad se den de baja. La ficha del comprobante muestra el enlace completo de cada recibo para copiarlo; 1.13 lo usará en el mensaje de WhatsApp. La migración añade la columna vacía, da a cada recibo existente su propio código y después la hace obligatoria y única.

**Alternativas**: usar el id o el folio en la dirección; usar el nombre aleatorio del archivo; un enlace firmado con fecha de caducidad (`django.core.signing`); un UUID.

**Por qué**: el id y el folio son correlativos y se adivinan cambiando un número (CA21). El nombre del archivo es un detalle de almacenamiento: separar el secreto permite regenerarlo sin mover el archivo (tarea 2.15). Un enlace que caduca dejaría al condómino sin su comprobante de pago meses después, que es justo cuando lo necesita. Un UUID4 tiene menos azar (122 bits) y es más largo de escribir; `secrets` ya es lo que usa el código de enlace de la unidad. Añadir la columna con un valor por defecto en un solo paso daría el mismo código a todos los recibos ya emitidos, porque Django lo calcula una sola vez.

## 2026-12-16 — Envío por WhatsApp: enlace wa.me por POST y un registro por envío

**Decisión**: cada recibo de la ficha del comprobante tiene un botón «Enviar por WhatsApp». Es un formulario POST a `/panel/comprobantes/recibos/<id>/whatsapp/` que se abre en otra pestaña: la vista busca el recibo con `para_usuario` (404 si es de otra administradora), guarda un `Envio` (app `comunicacion`: recibo, usuario, fecha, teléfono), pone el recibo en `estado_envio = "enviado"` y redirige a `https://wa.me/<teléfono>?text=<mensaje>`. El mensaje lo escribe `whatsapp.mensaje()`, una función pura, con el enlace privado del PDF (1.12) y el enlace directo de subida de la unidad; este último se omite si la unidad o el condominio están dados de baja, porque ya no funcionaría. El teléfono es el del condómino vigente en la fecha de emisión, leído al enviar. Sin teléfono, el botón aparece desactivado con un enlace a la ficha del condómino, y la vista no guarda nada. El botón sigue disponible para reenviar y la ficha muestra el último envío (CA22). El texto del mensaje queda por confirmar con el cliente (tarea 2.1).

**Alternativas**: un enlace `<a href="https://wa.me/…">` normal; guardar solo la fecha y el usuario del último envío en el Recibo; copiar el teléfono en el recibo al emitirlo; la API de WhatsApp.

**Por qué**: un enlace normal no puede guardar el envío de forma segura (un GET no debe cambiar datos, y una vista previa o una precarga del navegador lo marcaría como enviado). Una fila por envío conserva los reenvíos para la bitácora y servirá para los estados "entregado" y "fallido" de la API (H10). Copiar el teléfono dejaría un número mal escrito para siempre en el recibo; el condómino de la fecha de emisión, y no el de hoy, es quien pagó (R17). La API necesita los trámites de Meta y queda para la H10. Sin la API, "enviado" solo significa que se abrió el chat con el mensaje: la app no sabe si se presionó "enviar" en WhatsApp.


## 2026-12-16 — Importación inicial: un comando que deduce los datos del registro de recibos

**Decisión**: `python manage.py importar_excel <archivo> --administradora <nombre>` lee la primera hoja del Excel actual con **openpyxl** (dependencia nueva). Ese Excel es un registro de recibos (una fila por recibo), no una lista de condominios, así que el comando deduce los datos: un condominio por DOMICILIO (nombre y domicilio del recibo iguales, con los espacios sobrantes quitados), una unidad por DOMICILIO + DEPTO. (los departamentos guardados como número pierden el ".0"; "001" se conserva), y para cada unidad el nombre del condómino y la cuota de su recibo más reciente (folio más alto) que tenga mantenimiento y no sea un recibo de cuota extraordinaria (MES "CUOTA EXTRAORDINARIA …", que a veces lleva el monto en la columna MANTENIMIENTO). Se leen también las filas ocultas. Las columnas se buscan por su encabezado, no por su letra. Cuotas y condóminos empiezan el 1 de diciembre de 2026 (`--vigente-desde` para cambiarlo); los condóminos quedan sin teléfono, porque el Excel no tiene. El contador de folios queda en el folio más alto del Excel (14725, así que el primer recibo será el 14726, R2), o en `--ultimo-folio`; nunca se mueve si la administradora ya emitió recibos (`--sin-folio` para importar sin tocarlo). Todo va en una transacción; `--simular` la deshace al final y solo muestra el informe. Volver a lanzarlo no duplica nada ni pisa lo corregido a mano: lo que ya existe se deja como está. El informe avisa de las filas omitidas (sin departamento), de las unidades sin cuota deducible y de las que tienen varios nombres o varios montos.

**Alternativas**: leer el XML interno del `.xlsx` solo con la biblioteca estándar (`zipfile`); pedir al cliente una plantilla limpia de condominios y unidades; deducir la cuota con el monto más frecuente en lugar del más reciente.

**Por qué**: openpyxl es la librería habitual de Python para Excel, lee `.xlsm`, distingue números de texto y sirve en los tests para fabricar un Excel con datos inventados sin guardar archivos binarios en el repositorio; leer el XML a mano sería más código propio y más frágil. Una plantilla nueva pediría trabajo al cliente y la información ya está en el Excel. El recibo más reciente refleja la cuota vigente cuando la asamblea la cambió (en el Excel real, Tecamachalco cambia entre noviembre y diciembre). Los casos dudosos no se adivinan: se avisan para revisarlos en el panel antes del piloto (1.15).


## 2026-12-16 — Diseño gráfico: CSS propio, paleta 60-30-10 y logo como dato de cada administradora

**Decisión**: una sola hoja de estilos propia, `app/static/css/sitio.css`, que cargan las dos plantillas base (`base_publico.html` y `base_panel.html`); ninguna plantilla lleva `<style>` ni `style="…"` (un test lo comprueba). Los colores son variables CSS y siguen la regla 60-30-10: 60 % fondo gris claro y tarjetas blancas, 30 % azul pizarra (cabecera, títulos, enlaces, botones secundarios) y 10 % naranja solo para la acción principal de cada pantalla (como mucho un botón naranja por pantalla, salvo uno por fila en las listas). Los colores de estado (éxito, aviso, error) van siempre con texto; todos los pares de texto y fondo cumplen el contraste WCAG AA. Toda la web usa Inter (letra libre, licencia SIL OFL, versión 4.1 de github.com/rsms/inter) en un solo archivo variable `app/static/fuentes/InterVariable.woff2`, servido desde nuestro propio servidor; mientras carga se ve la fuente del sistema. El recibo PDF sigue con D-DIN Condensed (R8). Las páginas públicas van primero para el celular: letra de 18 px, campos y botones altos y a todo el ancho. El panel es compacto y el detalle de un comprobante pone la imagen a la izquierda (fija al bajar) y el formulario a la derecha en pantallas anchas. El producto es de marca blanca: ninguna plantilla lleva el nombre ni el logo de un cliente. El logo sale de la Administradora y lo sirve la vista pública `/logo/<id>/` (solo PNG o JPG; la firma sigue privada). El panel lo muestra en la cabecera, o el nombre de la administradora si no hay logo. Las páginas públicas que conocen el condominio muestran el logo con un texto alternativo neutro y, sin logo, el nombre genérico "Comprobantes de pago": el nombre de la administradora no aparece en ellas (R18, como ya comprobaban los tests desde 1.4).

**Alternativas**: una librería ligera como Pico.css; los colores de la marca de la administradora actual; dejar el logo fijo en las plantillas; para la letra, D-DIN Condensed del recibo (la primera versión de esta tarea), la fuente de cada sistema o Inter cargada desde Google Fonts.

**Por qué**: el CSS propio no añade dependencias y deja controlar los tamaños grandes que necesitan los condóminos mayores; una librería habría que adaptarla igual. Unos colores pensados para la función, y no para una marca, sirven a cualquier cliente si la app se revende; las variables CSS dejan cambiar el acento en una línea (y, más adelante, por administradora: tarea quitada después). El logo como dato permite cambiar de cliente sin tocar el código. El logo no es un dato sensible porque ya va impreso en cada recibo. La letra estrecha del recibo se veía apretada en pantalla. Inter está hecha para pantallas, se lee bien en tamaños pequeños y se ve igual en todos los equipos, lo que da una imagen uniforme al revender la app; la fuente del sistema no descarga nada, pero cambia según el equipo. Servirla nosotros evita que Google reciba los datos de cada visitante.


## 2026-12-16 — Opciones de pago de la tabla 7.3: un comando y moratorio "ninguno" donde no se conoce

**Decisión**: `python manage.py configurar_opciones_pago --administradora <nombre>` aplica la tabla 7.3 del cahier a los condominios existentes. La tabla está escrita en el comando, busca cada condominio por su nombre sin importar mayúsculas, solo guarda lo que cambia y avisa de los nombres que no encuentra y de los condominios que no están en la tabla (a esos no los toca). La columna "Varios meses / anual" activa las dos opciones. Va en una transacción; `--simular` la deshace al final. Los moratorios "Por definir", y Diagonal San Antonio 914 mientras no se confirmen los $400 fijos, quedan en "ninguno": el personal escribe el monto a mano al validar. Las cuotas extraordinarias de R12 se dan de alta en el panel, no en el comando.

**Alternativas**: marcar las opciones a mano en el panel, condominio por condominio; una migración de datos; poner $400 fijos en Diagonal San Antonio.

**Por qué**: con un comando, el criterio "coincide con la tabla 7.3" lo comprueba un test y se repite igual en producción (tarea 2.14) sin rellenar 13 formularios. Una migración correría también en las bases de los tests y de otras administradoras, y la tabla es la configuración de un solo cliente. Cobrar un moratorio que no está confirmado sería peor que dejarlo en 0 con el monto editable. Las cuotas extraordinarias necesitan datos que aún faltan (el monto de Tecamachalco) y el panel ya permite darlas de alta.

## 2026-12-16 — Rediseño de la base del panel: rejilla de espacios, filas clicables y "unidad"

**Decisión**: el panel usa una rejilla de espacios (variables `--espacio-1` a `--espacio-6` en `sitio.css`) y todas sus reglas empiezan por `.panel`, así que las páginas públicas no cambian. La cabecera es más alta; el usuario y "Cerrar sesión" van en un menú `<details>` (se abre con teclado y sin JavaScript). En el panel no hay enlaces de texto sueltos: cada enlace es un botón (`boton`), una pestaña (`pestana`, por ejemplo "Activos / Dados de baja"), el enlace de una fila (`enlace-fila`) o la imagen del comprobante; un test lo comprueba en las plantillas. En las tablas, la primera celda lleva un enlace real (teclado, lectores de pantalla, abrir en otra pestaña) y un JavaScript propio pequeño (`app/static/js/panel.js`) hace clicable el resto de la fila. Las opciones de pago del condominio se muestran como etiquetas (solo las aceptadas, más "Mensual", que siempre se acepta). En el panel se dice "unidad"; las páginas públicas, el mensaje de WhatsApp y el PDF siguen diciendo "Depto" (R18 y R8).

**Alternativas**: un enlace que cubre la fila solo con CSS (`::after` en posición absoluta), que no funciona bien en filas de tabla en todos los navegadores; una librería CSS; un menú de usuario hecho con JavaScript.

**Por qué**: sin dependencias nuevas, y todo sigue funcionando sin JavaScript (el enlace de la primera celda). Una sola rejilla evita márgenes distintos en cada pantalla. "Unidad" es la palabra del modelo y del cahier, y abarca oficinas, PH o locales; en las páginas públicas y en el recibo "Depto" es lo que los condóminos conocen.

## 2026-12-16 — Rediseño del panel, segunda vuelta: caché de estilos, condómino al crear la unidad y botones rojos

**Decisión**:
- **Caché**: las plantillas enlazan el CSS y el JS con `{% static_v %}` (`app/administradoras/templatetags/estaticos.py`), que añade `?v=<fecha del archivo>`. Tras la primera vuelta, el navegador del autor seguía usando el `sitio.css` viejo con el HTML nuevo.
- **Unidad nueva**: el formulario pide también el nombre y el WhatsApp del condómino (opcionales). La unidad y su Condómino se guardan juntos, en una transacción, con el condómino vigente desde hoy.
- **Ficha de la unidad**: muestra el condómino actual en una tarjeta con "Editar condómino" y "Cambio de dueño". Los anteriores quedan como historial. Ya no hay un botón "Nuevo condómino".
- **Botones rojos** (dar de baja, desactivar, regenerar, rechazar): todos del mismo tamaño y siempre al final de su línea, a la derecha.
- **Formularios del panel**: las etiquetas van sin ":", y las páginas de alta o edición forman una columna centrada.
- **Páginas públicas**: misma cabecera alta que el panel, el contenido en una tarjeta blanca y un pie de página que dice quién ve el comprobante. El inicio explica los tres pasos.
- **Inicio del panel** (tarea 1B.3, hecha en esta misma rama): contadores, los comprobantes por validar más antiguos con el nombre del condómino, y los condominios con sus pendientes.

**Alternativas**:
- Para la caché: `ManifestStaticFilesStorage`, que exige `collectstatic` incluso en desarrollo.
- Para el condómino: dejar el botón "Nuevo condómino" en la ficha de la unidad.

**Por qué**:
- Con la fecha del archivo en la URL, cada cambio llega al navegador sin pedir Ctrl+F5 y sin un paso más al desarrollar.
- Registrar la unidad y su condómino de una vez es como trabaja la administración. El cambio de dueño se conserva porque la venta de una unidad debe dejar el historial que usan los recibos ya emitidos (CA18).
- Un solo lugar y un solo tamaño para las acciones destructivas evita pulsarlas por error.

## 2026-12-16 — Subida pública: mes que se paga y sin teléfono (tarea 1B.1)

**Decisión**: las dos entradas de subida piden "¿Qué mes estás pagando?" en una lista (`<select>`) de 6 meses antes a 2 meses después del mes en curso, que viene elegido; los meses se escriben "Diciembre de 2026" y la lista se calcula en cada visita. Se guarda en `Comprobante.mes_declarado` como el día 1 del mes (la base de datos lo exige). Los comprobantes ya subidos quedan con el mes vacío (`NULL`): para ellos el formulario de validación propone el mes de la fecha de subida, como antes, y la ficha dice que no lo indicó. El formulario de validación propone el mes declarado; el personal lo corrige y el recibo usa lo que deja el personal, sin tocar lo que dijo el condómino. Las cuotas extraordinarias ofrecidas son las que tienen parcialidad en ese mes propuesto. El condómino y la cuota siguen saliendo de la fecha de subida. El campo de teléfono se quita de la página y la columna `Comprobante.telefono` se borra con su migración, junto con la idea de ofrecer ese número en la tarea 2.1.

**Alternativas**: un campo `type="month"` del navegador; rellenar el mes de los comprobantes antiguos con su mes de subida; conservar la columna de teléfono sin usarla; tomar la cuota y el condómino del mes declarado.

**Por qué**: un `<select>` con los nombres de los meses se usa igual en cualquier celular, mientras que `type="month"` cambia mucho de un navegador a otro (y Firefox y Safari de escritorio lo muestran como texto). Los pagos atrasados son más comunes que los adelantados, de ahí 6 meses atrás y 2 adelante; un mes fuera de la lista lo corrige el personal. Rellenar los antiguos haría pasar una suposición por respuesta del condómino. El recibo siempre se envía al teléfono registrado por la administración (R17) y la app todavía no se usa (el piloto viene después de la fase 1B): guardar una copia de un dato personal sin uso no tiene sentido. Tomar la cuota del mes declarado cambiaría la regla de la tarea 1.7 sin que se haya pedido.

## 2026-12-17 — Una administradora por dominio y solo su logo en las páginas públicas (tarea 1B.10)

**Decisión**: `Administradora` tiene un campo nuevo `dominio` (por ejemplo `pagos.ejemplo.mx`): se guarda en minúsculas y sin punto final, solo acepta un nombre de dominio (sin `https://`, sin puerto, sin ruta) y es único entre administradoras, aunque varias pueden dejarlo vacío (una restricción única con condición `dominio <> ''`). La administradora del sitio la calcula `administradora_del_sitio(request)` (`app/administradoras/sitio.py`): compara el dominio de la dirección (sin puerto, sin importar mayúsculas) con ese campo; si no coincide ninguno y solo existe una administradora, usa esa; si hay varias, no hay administradora del sitio. Un procesador de contexto la pone a disposición de todas las plantillas y solo consulta la base cuando una plantilla la usa (una vez por petición). La barra superior de las páginas públicas solo lleva el logo, centrado y algo más grande en una barra un poco más alta; sin logo queda vacía: desaparece el texto "Comprobantes de pago" y el nombre de la administradora sigue sin aparecer (R18). Las páginas de una unidad o de un condominio muestran el logo de su administradora; las demás (inicio, lista de condominios, páginas de error), el del sitio. La entrada B solo lista los condominios de la administradora del sitio y rechaza con la página "no disponible" (404) un condominio de otra, también al subir y en la confirmación; sin administradora del sitio no lista ninguno. El enlace directo (entrada A) funciona en cualquier dominio. El panel no cambia (logo o nombre de la administradora del usuario). El dominio se configura en `/admin/` (soporte técnico).

**Alternativas**: un modelo aparte con varios dominios por administradora (por ejemplo con y sin `www.`); el framework `django.contrib.sites`; un dominio vacío como `NULL` para permitir la unicidad; en la entrada B sin administradora del sitio, mostrar todos los condominios; exigir que el enlace directo se abra en el dominio de su administradora.

**Por qué**: un campo basta mientras cada cliente tenga una sola dirección, y la redirección de `www.` se hace en Caddy. `django.contrib.sites` pide un `SITE_ID` fijo o una tabla más y no dice a qué administradora pertenece cada sitio. La restricción con condición deja el campo como texto vacío, la convención de Django para textos, sin chocar entre administradoras sin dominio. Mostrar todos los condominios cuando el dominio no se reconoce enseñaría los clientes de una administradora en la dirección de otra: es mejor una lista vacía (se falla cerrado, como en la tarea 0.3). El enlace directo ya identifica la unidad con un código secreto y se manda por WhatsApp: rechazarlo por el dominio solo rompería enlaces ya enviados. Un dominio nuevo debe añadirse también a `DJANGO_ALLOWED_HOSTS` en el `.env` del servidor: Django responde 400 a cualquier dirección que no esté en esa lista, antes de buscar la administradora.

## 2026-12-17 — Detalle del comprobante: el archivo se ve dentro de la página

**Decisión**: la ficha `/panel/comprobantes/<id>/` muestra el archivo junto al formulario, sin botón "Abrir el comprobante" (tarea 1B.5). `comprobante.forma_de_ver()` decide cómo: JPG y PNG en un `<img>` (un clic la abre a tamaño completo en otra pestaña), PDF en un `<object type="application/pdf">` con el visor del navegador, y HEIC con un aviso y un botón "Descargar la foto". Ambos leen el archivo de la vista protegida `validacion:archivo` (404 si es de otra administradora), que ya respondía `Content-Disposition: inline` y ahora lleva `@xframe_options_sameorigin`: `X-Frame-Options: SAMEORIGIN` solo en esa vista, el resto del sitio sigue en `DENY`. Si el navegador no puede mostrar el PDF dentro de la página (algunos celulares), el `<object>` enseña en su lugar un aviso con un botón para verlo en otra pestaña. Bajo el título aparece el condómino: el nombre impreso en el recibo si ya se validó; si no, el condómino de la unidad en la fecha de subida, el mismo que prellena el formulario. Reemplaza "PDF y HEIC se abren con un enlace" de la decisión de 1.7.

**Alternativas**: un `<iframe>`; quitar `X-Frame-Options` de la vista del archivo (`xframe_options_exempt`); convertir HEIC a JPG en el servidor (pillow-heif); el condómino actual de la unidad en lugar del de la fecha de subida.

**Por qué**: el `DENY` por defecto de Django prohíbe incrustar incluso desde el mismo sitio; `SAMEORIGIN` lo permite solo a las páginas de este dominio, así que otro sitio sigue sin poder enmarcar el comprobante (clickjacking), y quitar la cabecera abriría justo eso. `<object>` muestra su contenido de reserva cuando no puede mostrar el PDF, un `<iframe>` no. Convertir HEIC necesita una dependencia nueva (a preguntar antes); solo Safari las muestra. El nombre de la fecha de subida coincide con el del formulario y con el que llevará el recibo.

## 2026-12-17 — Cola de validación con filtros y páginas (tarea 1B.4)

**Decisión**: la cola (`/panel/comprobantes/`) muestra condominio, unidad, condómino, mes pagado, estado y fecha de recepción, 50 por página. Por defecto enseña los pendientes, el más antiguo primero (lo que hay que hacer); con otro estado o "Todos" es historial y va del más reciente al más antiguo. Los filtros (condominio, estado, mes pagado) son un formulario GET (`app/cobranza/cola.py`): funcionan sin JavaScript, la dirección se puede guardar como favorito y los botones de página los conservan (`{% querystring %}` de Django). Un valor de filtro incorrecto (condominio de otra administradora, estado o mes inventado) se ignora en lugar de dar error; una página que no existe muestra la última, y una que no es un número, la primera. Los condominios dados de baja no aparecen en ningún estado (CA26) ni en la lista del filtro.
- **Mes pagado**: un comprobante validado muestra los meses de su recibo (lo que decidió el personal, con su nota, por ejemplo "Noviembre a Diciembre de 2026"); uno pendiente o rechazado, el mes que declaró el condómino, o "No indicado" en los subidos antes de la tarea 1B.1. El filtro de mes sigue la misma regla: un validado entra si alguno de sus recibos cubre ese mes; los demás, por su mes declarado. La lista de meses va de 24 meses atrás a 2 adelante.
- **Condómino**: en un validado, el nombre impreso en el recibo; si no, el condómino de la unidad en la fecha de subida (el mismo que propone el formulario de validación). Se calcula con una subconsulta y los recibos con un `prefetch`: la página hace siempre el mismo número de consultas (un test lo limita a 10 con 500 comprobantes).
- **Estados**: etiqueta con el texto "Pendiente" (amarillo), "Validado" (verde) o "Rechazado" (rojo), con los colores de aviso, éxito y error que ya usa el sitio; el texto siempre está, el color solo ayuda.
- **Un color por condominio**: un cuadrito antes del nombre, de una paleta de 10 colores oscuros (contraste de al menos 4.5 a 1 sobre blanco, ninguno amarillo, verde o rojo para no confundirse con los estados). El color sale del orden de creación del condominio dentro de su administradora (dados de baja incluidos): no cambia nunca, los 10 primeros tienen colores distintos y no hace falta un campo nuevo ni una migración. Desde el undécimo se repiten, por eso el nombre siempre va escrito.
- La lista de unidades de la ficha del condominio muestra también el condómino actual (criterio de la tarea; solo en el panel, R18).

**Alternativas**: el 404 de Django para una página fuera de rango; un campo `color` en Condominio (migración y un dato más que elegir); el color por `pk % 10` (dos condominios seguidos de la misma administradora podían compartir color si otra administradora creó condominios entre ellos); filtrar el mes solo por el mes declarado; `type="month"` para el filtro de mes; paginar con JavaScript.

**Por qué**: tras validar los últimos comprobantes de la última página, volver a ella daría un 404 confuso. El mes del recibo es el dato real de un validado, y el declarado es lo único que hay antes de validar. El orden de creación da colores estables sin tocar el esquema. Un `<select>` de meses se usa igual en cualquier navegador (decisión de 1B.1).

## 2026-12-17 — La validación recuerda la forma de pago de cada unidad (tarea 1B.8)

**Decisión**: al abrir un comprobante, las opciones de pago del formulario empiezan como en la última validación de esa unidad. "Última" = el comprobante del recibo más reciente de la unidad (por fecha de emisión y folio), solo de su administradora; un recibo nunca se cancela (R5), así que todos cuentan. No se guarda nada nuevo: todo se lee de los recibos ya emitidos (`app/cobranza/forma_pago.py`):
- **Varios meses / anual**: el número de meses del recibo de mantenimiento. 12 meses se proponen como "anual" si el condominio lo permite; si no, como 12 meses.
- **Parcial**: la casilla no se guardaba. Se deduce de un recibo de un solo mes cuyo mantenimiento es menor que la cuota que el formulario propuso entonces (la vigente en la fecha de subida de ese comprobante). Con varios meses no se deduce: el personal escribe el total a mano y puede aplicar un descuento.
- **Complemento o cuotas atrasadas**: tampoco se guardaba. Se deduce de la nota del recibo si contiene "COMPLEMENTO" o "ATRASAD" (sin importar mayúsculas). La nota misma no se copia.
- **Cuotas extraordinarias**: se ofrecen como hoy (activas y con parcialidad en el mes propuesto, R11), marcadas, salvo si ya se ofrecían la última vez (tenían parcialidad en el mes pagado entonces) y el personal las dejó fuera. Una en recibo separado se reconoce por su recibo; las sumadas al mensual solo dejan su monto en el recibo de mantenimiento: si ese monto fue 0 (o no hubo recibo de mantenimiento), se consideran dejadas fuera todas.
- Los **montos** no se copian: el mantenimiento sigue saliendo de la cuota vigente, incluso tras un pago parcial. El mes sigue siendo el declarado (1B.1). Solo se tocan los campos que existen, así que una opción que el condominio ya no permite nunca se propone (R10). Sin recibos, el formulario es el de siempre (mensual). Encima del formulario aparece "Prellenado con la forma de pago del último recibo de la unidad (folio, meses)" si el condominio tiene alguna opción o cuota extraordinaria.

**Alternativas**: guardar en el recibo las casillas marcadas (parcial, complemento, anual) o en la unidad una "forma de pago habitual", con una migración; copiar también el monto del pago parcial y la nota.

**Por qué**: deducirlo de los recibos evita un cambio de esquema y funciona con los recibos ya emitidos. El monto de un pago parcial cambia cada vez y se lee del comprobante: proponer el anterior podría colarse sin que nadie lo revise, mientras que la cuota completa salta a la vista. La nota es texto libre de ese recibo. **Límites conocidos**: si varias cuotas sumadas aplicaban a la vez y solo se incluyó una, se proponen todas marcadas; y una cuota extraordinaria creada después de la última validación pero con su primera parcialidad en el mes que se pagó entonces se propone desmarcada (la cuota no guarda su fecha de creación). Guardar las casillas en el recibo lo resolvería si hace falta.

## 2026-12-18 — Cuota extraordinaria con monto propio por unidad (tarea 1B.7)

**Decisión**: una tabla nueva, `CuotaExtraordinariaUnidad` (cuota, unidad, monto, única por cuota y unidad, monto mayor que cero), dice a qué unidades se aplica una cuota extraordinaria y con qué monto. Regla: **sin filas, la cuota se aplica a todas las unidades con el monto común** (`monto_parcialidad`); con filas, solo a las unidades listadas, cada una con su monto. `CuotaExtraordinaria.monto_para(unidad)` devuelve el monto de la unidad o `None` si no se le aplica.
- **Cuotas existentes**: la migración solo crea la tabla. Las cuotas ya creadas no tienen filas, así que siguen aplicándose a todas las unidades con su monto, sin escribir ni un dato: nada que pueda fallar ni que deshacer.
- **Formulario de creación**: debajo de la cuota, una fila por unidad activa con "Se aplica" (marcada) y su monto. Un monto vacío es el monto común; un JavaScript pequeño (`panel.js`) copia el monto común en las filas mientras se escribe, sin tocar un monto escrito a mano. Si el formulario vuelve con un error, los montos vacíos vuelven llenos con el monto común. Un monto inválido de una unidad desmarcada se ignora. Hay que marcar al menos una unidad. Las unidades de otro condominio enviadas a mano no tienen campo y se ignoran.
- **Qué se guarda**: si todas las unidades activas quedan marcadas con el monto común, no se guarda ninguna fila (la cuota es "para todas", también para una unidad dada de alta después, como antes de 1B.7). Si no, una fila por unidad marcada. La cuota y sus filas se guardan en una transacción.
- **Validación y recibo**: el formulario solo ofrece las cuotas que se aplican a la unidad del comprobante, con su monto en la etiqueta y en la vista previa. `calcular_montos` recibe esos montos por cuota (`montos_unidad`) y sigue sin leer la base de datos. El recibo ya guardaba el monto cobrado (`Recibo.extraordinaria`), así que no cambia. Parcialidades y modos siguen igual (1.3).
- La ficha del condominio dice, por cuota, "Todas las unidades." o "Solo en N unidades: 101 ($…), …".

**Alternativas**: una migración que copie una fila por unidad en cada cuota existente (escribe datos y cambia el comportamiento: una unidad nueva ya no tendría la cuota); guardar siempre una fila por unidad marcada (lo mismo para las unidades nuevas); un campo de "unidades excluidas" más un JSON de montos (sin integridad en la base de datos).

**Por qué**: "sin filas = todas" conserva exactamente el comportamiento anterior para las cuotas que ya existen y para el caso más común (toda la torre paga lo mismo), y solo guarda datos cuando hay una excepción real. **Límites conocidos**: una cuota con filas no se aplica a una unidad dada de alta (o reactivada) después, y por ahora no hay pantalla para cambiar las unidades o los montos de una cuota ya creada: se desactiva y se crea otra (tarea quitada después). Desde /admin/ (soporte) sí se pueden editar las filas.

## 2026-12-18 — Historial de pagos en la ficha de la unidad (tarea 1B.11)

**Decisión**: la ficha de la unidad muestra "Meses pagados": una fila por recibo emitido: mes pagado, un botón "Folio N" que abre el PDF en otra pestaña (ruta `validacion:recibo_pdf`), monto total, concepto, fecha de emisión y un botón "Ver" que abre la ficha del comprobante en el panel. El botón del recibo va justo después del mes para que a 360 px se vea sin desplazar la tabla. Debajo, los comprobantes pendientes o rechazados de la unidad (fecha de recepción, mes indicado, estado y motivo del rechazo), cada uno con enlace a su ficha. Todo se lee de lo que ya existe (`app/cobranza/historial.py`), sin cambio de esquema.
- **Meses pagados = recibos emitidos**, nunca los comprobantes: el recibo es lo que decidió el personal y nunca se borra (R5). El texto del mes es el de la cola (`Recibo.meses_texto`, el mismo que usa `Recibo.mes_texto`).
- **Varios meses**: "Octubre a Diciembre de 2026" con una etiqueta "3 meses". **Recibo separado de cuota extraordinaria**: concepto "Cuota extraordinaria 2/5" con la etiqueta "Recibo separado" y la descripción de la cuota. **Cuota sumada al mensual**: "Mantenimiento + cuota extraordinaria $…" (y el moratorio si lo hay). La nota del recibo va debajo del concepto.
- **Orden y páginas**: del más reciente al más antiguo (fecha de emisión, luego folio). Los recibos van de 24 en 24 (dos años de pagos mensuales) y los comprobantes pendientes o rechazados de 20 en 20, con los mismos botones que la cola (« Primera, ‹ Anterior, Siguiente ›, Última »). Cada lista tiene su propio parámetro (`pagina_recibos`, `pagina_comprobantes`) y `{% querystring %}` conserva el de la otra. Una página que no existe muestra la última; una que no es un número, la primera.
- **Consultas**: dos por lista (la página y el total), y la cuota extraordinaria viene con `select_related`. Un test comprueba que con 80 recibos y 31 comprobantes la página hace a lo sumo 2 consultas más que con uno.
- Alcance: la unidad se busca con `para_usuario`, así que la de otra administradora da 404 (R21); los recibos y comprobantes se leen desde esa unidad.

**Alternativas**: una tabla de meses (un mes por fila, repitiendo el recibo de varios meses); un límite fijo de 36 recibos sin páginas (primera versión, descartada por el autor); mostrar todos los recibos.

**Por qué**: una fila por recibo deja claro qué recibo cubre qué meses y que un pago de varios meses es un solo recibo con un solo PDF. Paginar mantiene la página ligera para una unidad con muchos años de historial sin esconder ningún recibo: el autor prefirió poder llegar a todos desde la ficha.

## 2026-12-18 — Exportar los recibos a Excel (tarea 1B.12)

**Decisión**: `/panel/exportar/` es un formulario GET (periodo "Un mes" o "Un rango de fechas", mes, desde, hasta y condominio) que responde con un `.xlsx` en `Content-Disposition: attachment` y `Cache-Control: private, no-store`. Se llega con el botón "Exportar a Excel" del inicio del panel. El archivo lo escribe **openpyxl**, que ya estaba (tarea 1.14): ninguna dependencia nueva. El código vive en `app/cobranza/exportacion.py`.
- **Formato**: una hoja "Base de Datos" con los encabezados del Excel actual, en su orden: FECHA, Nº FOLIO, NOMBRE CONDOMINO, DEPTO., DOMICILIO, MANTENIMIENTO, CUOTAS EXTRAORDINARIAS, INTERESES MORATORIOS, TOTAL, MES, TOTAL EN LETRA. Del Excel del cliente solo se leyeron la primera fila (los nombres) y los formatos de celda; ningún dato suyo está en el código ni en los tests. El Excel del cliente empieza en la columna B (la A no tiene encabezado); el exportado empieza en la A. Una fila por recibo, ordenadas por folio, con los encabezados en negrita y fijos al desplazar.
- **Valores**: todo sale de lo que el recibo copió al emitirse (CA18), así que coincide con el PDF: folio, condómino, depto., domicilio, montos, total en letra y MES (`Recibo.mes_texto`: "Diciembre de 2026", "CUOTA EXTRAORDINARIA 2/5", con la nota si la hay). Los montos son números con el formato contable del Excel del cliente ("$ 1,500.00" y "$ -" para cero); FECHA es una fecha de verdad (día de emisión en hora de México) con formato DD/MM/AAAA.
- **Periodo**: por **fecha de emisión**, como el Excel actual, donde cada fila se captura el día en que llega el pago; no por mes pagado. El mes cubre del día 1 al último día; el rango incluye sus dos extremos. La lista de meses va de 24 meses atrás al mes en curso; para antes se usa el rango.
- **Alcance**: solo los recibos de la propia administradora (`para_usuario`, R21). La lista de condominios solo tiene los suyos, también los dados de baja (marcados "(dado de baja)"), porque sus recibos siguen contando para la contabilidad. Un condominio de otra administradora, un rango invertido o incompleto, una fecha o un mes inválidos devuelven el formulario con su error (400), nunca un archivo. Un usuario sin administradora recibe un archivo sin filas.
- **Nombre del archivo**: `recibos-2026-12.xlsx`, `recibos-2026-12-01-a-2026-12-15.xlsx`, y el nombre del condominio al final si se exporta uno solo (`recibos-2026-12-rosedal.xlsx`).
- **Consultas**: una sola para los recibos (`only()` con los campos copiados, sin leer unidad ni condominio); un test comprueba que con 150 recibos la descarga hace a lo sumo 4 consultas.

**Alternativas**: filtrar por mes pagado (como la cola); ignorar en silencio un condominio ajeno, como los filtros de la cola, o dar 404; exportar a CSV sin librería; una columna CONDOMINIO aparte; el botón en la cola de comprobantes.

**Por qué**: la fecha de emisión es la de la columna FECHA y la que usa la contabilidad del mes; un recibo de varios meses aparecería en varios archivos si se filtrara por mes pagado. En la cola, ignorar un filtro erróneo solo muestra más filas en pantalla; en una exportación entregaría un archivo con datos que no se pidieron, así que es mejor decirlo. Un CSV pierde los formatos y Excel lo abre con los acentos y los montos mal según la configuración regional. Mantener exactamente las columnas del cliente le deja pegar las filas en su Excel o en sus tablas dinámicas sin cambiar nada. La cola es de comprobantes; la exportación es de recibos y de toda la administradora, así que su lugar es el inicio del panel, junto a los indicadores del mes.

## 2026-12-18 — Mantenimiento de varios meses: cuota × meses (revisión de la fase 1B, parte de la tarea 2.2)

**Decisión** (del autor): al prellenar "varios meses" o "anual" con la forma de pago del último recibo (1B.8), el mantenimiento propuesto es la cuota vigente × el número de meses (12 en anual), y sigue siendo editable (R24 del cahier). Antes se proponía el monto de un mes: si nadie lo corregía, salía un recibo de 3 meses por el precio de uno.
- **Al cambiar los meses**: la vista previa (`app/cobranza/static/cobranza/montos.js`) propone cuota × meses en cuanto cambia "Número de meses" o "Pago anual", pero solo si el campo todavía tiene la propuesta anterior (o está vacío): un monto escrito a mano no se toca. Es el mismo patrón que el monto común de 1B.7 en `panel.js`.
- **Sin JavaScript** (botón "Calcular" y "Validar"): el formulario lleva la propuesta en un campo oculto, `mantenimiento_propuesto`. Si el mantenimiento enviado es igual a esa propuesta y los meses ya no corresponden, el formulario vuelve (400) con el monto nuevo y el aviso "Cambiaste el número de meses: …". Nunca se emite en silencio el monto de un mes para varios meses; un monto distinto de la propuesta (escrito a mano) se respeta.
- **Moratorio**: no cambia: se calcula sobre el mantenimiento escrito (R13), o sea sobre el total de los meses. Si eso es lo correcto queda abierto en la tarea 2.2, con el texto del periodo.

**Alternativas**: proponer siempre un mes y dejar que el personal multiplique (el error de la revisión); calcular el mantenimiento en el servidor sin dejarlo editar (quita los descuentos y los casos raros); recalcular siempre al cambiar los meses (pisaría un monto escrito a mano).

**Por qué**: el caso normal (pagar N cuotas completas) sale bien sin escribir nada, y el personal conserva el control del monto. El campo oculto es la forma más sencilla de saber, sin JavaScript, si el monto enviado es la propuesta o algo escrito a mano.

## 2026-12-18 — Correcciones de la revisión de cierre de la fase 1B

**Decisión**: se corrigen los hallazgos de la revisión de la fase 1B (rama `fase-1B-revision`), cada uno con su test.
- **Forma de pago recordada (1B.8)**: `CuotaExtraordinaria` guarda `creada` (fecha y hora de creación). Una cuota solo cuenta como "dejada fuera la última vez" si ya existía al emitirse el último recibo (`creada <= fecha_emision`); si se creó después, se propone marcada. Las cuotas que ya existían reciben la fecha de la migración, así que se proponen marcadas: lo seguro. Con **más de una cuota sumada al mensual**, el recibo solo guarda la suma y no dice cuáles se pagaron: no se prellenan (vienen marcadas) y el aviso pide revisarlas. Sin cambio de esquema para esto.
- **Mes corregido por el personal**: al pulsar "Calcular" o "Validar", el mes enviado (si se puede leer) decide qué cuotas extraordinarias se ofrecen. Una cuota que estaba marcada y ya no tiene parcialidad en el mes nuevo no se deja fuera en silencio: el formulario vuelve con un error. Una cuota que aparece por el mes nuevo llega desmarcada (el formulario enviado no la tenía) y el personal la marca.
- **Inicio del panel**: los comprobantes por validar muestran el condómino de la fecha de subida, como la cola y el formulario, con las mismas consultas que la cola (`cola.con_datos_de_fila`). Una sola función, `cola.nombre_condomino_de`, da ese nombre en la cola, el inicio y la ficha del comprobante.
- **Ficha de la unidad**: un condómino que empieza en una fecha futura (una venta ya firmada) ya no aparece en "Condóminos anteriores" sino en "Próximos condóminos".
- **Excel**: un texto que empieza por `=`, `+`, `-`, `@`, tabulador o retorno se guarda como texto, nunca como fórmula (inyección de fórmulas); se ve igual. El rango de fechas no puede pasar de 366 días.
- **Cabeceras**: el archivo del comprobante va con `Content-Security-Policy: sandbox` (si un archivo escondiera un script, el navegador lo aísla); se comprobó a mano en Chromium que el PDF se sigue viendo dentro del `<object>` y en una pestaña. Todas las páginas de `/panel/` responden `Cache-Control: private, no-store` (middleware `app/config/middleware.py`). El logo público pasa de `public` a `private, max-age=3600`.
- **Logo de cualquier administradora**: `/logo/<pk>/` sigue sirviendo el logo de cualquier pk, sea cual sea el dominio. Limitarlo a la administradora del sitio rompería el enlace directo de una unidad en otro dominio (CA27) y la cabecera del panel. El PDF del recibo no usa esa dirección (lee el archivo).
- **Simplificación sin cambio de aspecto**: una sola plantilla para "Nueva cuota de mantenimiento" (varias unidades) y "Nueva cuota extraordinaria" (`cuota_unidades_form.html`); un mixin para el condominio activo de la dirección; `Unidad.objects.activas()`; `cuotas_vigentes(unidades, fecha)` en una consulta; `texto_a_mes`, `opciones_de_meses` y `fin_de_mes` en `periodo.py`; la etiqueta `{% paginacion %}` para los botones de página; CSS sin reglas repetidas.

**Alternativas**: para las cuotas sumadas, guardar en el recibo qué cuotas incluyó (cambio de esquema, más trabajo para un caso raro); para el logo, filtrar por dominio y servir el logo de la unidad por otra dirección (una URL nueva solo para eso).

**Por qué**: cada corrección quita un caso en que el sistema proponía o hacía algo equivocado sin avisar (montos, cuotas, nombres) o guardaba datos de personas donde no debía (cachés), con el cambio más pequeño posible.


## 2026-12-18 — Velocidad del panel, total en letra al escribir y animaciones (revisión de la fase 1B)

**Decisión**: tras la prueba de la fase 1B, el autor notó que cada cambio de página tardaba y que el total en letra pedía pulsar Enter.
- **Base de datos**: cada página tardaba unos 2 segundos de más. En Windows, `localhost` prueba primero IPv6 (`::1`), donde el PostgreSQL de Docker no escucha (`docker-compose.yml` lo publica solo en `127.0.0.1`): cada conexión esperaba 2 s antes de intentar IPv4. `.env.example` usa ahora `127.0.0.1` (0,01 s por conexión) y `CONN_MAX_AGE = 60` (con `CONN_HEALTH_CHECKS`) reutiliza la conexión entre páginas. El inicio del panel pasó de unos 2 s a unos 0,1 s. En producción la base está en el mismo servidor o en una red privada; `CONN_MAX_AGE` sirve igual.
- **Total en letra**: la vista previa (`montos.js`) pide el texto a `validacion:total_en_letra` (GET, sesión obligatoria, no lee ni guarda nada) cuando el total cambia y se deja de escribir 0,3 s. Así el texto del recibo (R7) solo se escribe en `app/cobranza/letra.py`. Con JavaScript el botón "Calcular" se oculta; sin JavaScript, o si la petición falla, vuelve a aparecer con el aviso de siempre.
- **Inicio del panel**: se quita el botón "Nuevo condominio" (crear un condominio es raro); sigue en la página Condominios y en el inicio vacío.
- **Animaciones**: discretas y solo en CSS (sección 10 de `sitio.css`): fundido de 150 ms entre páginas (`@view-transition`, Chrome, Edge y Safari; los demás cambian de página como antes) con la cabecera quieta, colores que cambian suavemente al pasar el ratón, y el menú de usuario y los mensajes que aparecen con un pequeño deslizamiento. Nada para quien pide menos movimiento en su sistema (`prefers-reduced-motion`).

**Alternativas**: copiar `letra.py` en JavaScript (dos copias del texto legal del recibo); una biblioteca de animaciones o de navegación sin recarga (dependencia nueva para un efecto pequeño).

**Por qué**: la lentitud venía de la configuración local, no del código; corregirla en el ejemplo evita que la sufra cualquiera que instale el proyecto. El fundido entre páginas no necesita JavaScript ni dependencias y se apaga solo donde no se admite.

## 2027-01-01 — Solo pagos mensuales, dos recargos y producción aprobada (respuestas de la clienta)

**Decisión**: tras la junta con la clienta:
- **Solo mensual (R24)**: `configurar_opciones_pago` desactiva "varios meses" y "anual" en los 13 condominios. Si alguien debe varios meses y los paga juntos, se hace un solo recibo: por eso el código de "varios meses" no se borra, sino que la tarea 2.4 lo convierte en "meses atrasados" y quita "anual".
- **Dos recargos (R25)**: uno para quien paga tarde dentro del mes y otro desde el mes siguiente, activables por condominio y en pesos, no en porcentaje: la clienta prefiere escribir la cifra. Solo queda escrita la regla; se desarrolla en la tarea 2.3.
- **Producción**: DigitalOcean con Dokploy y respaldos diarios en Backblaze B2, a nombre de la empresa. Sustituye la idea de Oracle Cloud y Caddy.
- **WhatsApp automático**: aprobado, pero se deja para el final, a la espera de la cuenta de Meta Business. Se arranca con el botón.

**Alternativas**: borrar el código de varios meses; un recibo por cada mes atrasado; un solo moratorio, como hasta ahora.

**Por qué**: el Excel de diciembre de 2026 tiene pagos de varios meses y anuales en tres condominios; el autor los considera excepciones, probablemente atrasos. Desactivar las opciones impide los pagos adelantados sin perder lo que hace falta para los atrasos. Con una cifra, el personal ve exactamente lo que se cobra, a cambio de actualizarla si cambia la cuota.

## 2027-01-01 — Dos recargos por condominio, en pesos o en porcentaje (tarea 2.3)

**Decisión**: `Condominio` guarda dos recargos, `recargo_mes` (tarde en el mes) y `recargo_mes_siguiente`, cada uno con su tipo: pesos (predeterminado) o porcentaje del mantenimiento. Un valor vacío es un recargo desactivado; no hay una casilla aparte que pueda contradecirlo. Al validar, el personal responde "¿Cuándo pagó?" y solo se cobra el recargo elegido. Cambia la decisión anterior de quitar el porcentaje.
- **Migración**: la regla única se copia a los dos recargos, porque antes se cobraba igual sin importar cuánto se atrasara el pago. Así ningún condominio cambia lo que cobra.
- **`configurar_opciones_pago`** solo rellena los recargos de un condominio que no tiene ninguno, para no pisar los montos capturados en el panel.
- **Recibos**: no cambian. El importe cobrado se sigue guardando en `Recibo.moratorio` y el PDF conserva su texto (R8).

**Alternativas**: solo pesos; un solo tipo para los dos recargos; elegir el recargo automáticamente según la fecha.

**Por qué**: el porcentaje sirve donde cada departamento paga distinto (Tecamachalco) y evita dejar condominios sin recargo mientras la clienta manda los montos. La elección automática espera a saber desde qué día un pago es tardío (pregunta 3 del cahier).

## 2027-01-02 — Un recibo, un mes: se quitan las opciones de pago (tarea 2.4)

**Decisión** (del autor): se borran de `Condominio` las casillas "varios meses", "anual", "parcial" y "complemento o cuotas atrasadas", y el formulario de validación cubre siempre un solo mes. Si alguien paga varios meses atrasados juntos, el personal escribe el monto total, el recibo lleva el mes en que se pagó y la nota puede decir qué incluye. Cambia la decisión del 1 de enero de convertir "varios meses" en "meses atrasados", y deja sin efecto la propuesta "cuota × número de meses" (revisión de la fase 1B).
- **Recibos**: `Recibo.meses` sigue siendo una lista, para que los recibos ya emitidos con varios meses se vean igual.
- **Forma de pago recordada (1B.8)**: solo quedan las cuotas extraordinarias incluidas o no.
- **`configurar_opciones_pago`** conserva su nombre, pero solo rellena recargos.
- **Migración**: borra las cuatro columnas; al revertirla vuelven desactivadas.

**Alternativas**: un campo "Meses que paga" al validar, con un recibo que enumere los meses.

**Por qué**: "parcial" y "complemento" no cambiaban ni el monto ni el recibo, y para los atrasos basta el monto escrito a mano. A cambio, el sistema no sabe qué meses atrasados cubrió ese pago: habrá que tenerlo en cuenta en la lista de unidades que no han pagado (tarea 2.10).

## 2027-01-02 — Hoja de ruta revisada: qué se quita y qué va al final

**Decisión** (del autor): se quitan la corrección de cuotas, la página general con varias administradoras, la columna "caja chica" (H12), el estado de cuenta por correo (H11) y el color por administradora. Eliminar por completo un condominio que se va (2.11, R16) queda confirmado, también sus recibos: es la única excepción a R5. El código del enlace de un recibo (2.15) y el envío automático por WhatsApp (2.16) van al final. Si llega otra administradora, tendrá su propia aplicación instalada aparte; lo ya hecho para separar los datos de cada administradora (R21, R23) se queda.

**Alternativas**: permitir borrar una cuota sin usar; una sola aplicación para todas las administradoras.

**Por qué**: una cuota equivocada se corrige agregando otra con fecha posterior, "caja chica" y el estado de cuenta pertenecen a otro proyecto, y un enlace filtrado solo muestra un recibo.

## 2027-01-02 — Orden natural de las unidades en la base de datos (tarea 2.5)

**Decisión**: la columna `Unidad.identificador` usa una regla de orden de PostgreSQL (*collation*) llamada `orden_natural`, creada en la migración `condominios.0007` con la biblioteca ICU y la opción `kn` (comparar los números como números). Todas las listas que ordenan por el identificador quedan bien sin cambiar sus consultas: 9, 101, 101-A, 102, 1001, PH2, PH10.

**Alternativas**: ordenar en Python en cada lista; guardar una segunda columna con el número rellenado de ceros.

**Por qué**: la regla se escribe una sola vez y una lista nueva no puede olvidarla. Solo cambia el orden, no la comparación: "101" y "0101" siguen siendo unidades distintas. Requiere un PostgreSQL con ICU; la imagen oficial `postgres:17`, que usan el desarrollo y la CI, lo incluye: usar la misma en producción.

## 2027-01-02 — Límites de subida contados en PostgreSQL (tarea 2.7)

**Decisión**: los límites de R26 se cuentan en la base de datos. Por unidad se cuentan los comprobantes guardados en la última hora; por IP, los intentos anotados en la caché en base de datos de Django (tabla `cache_limites_subida`, creada con `python manage.py createcachetable`), con una huella en lugar de la IP. Si falta esa tabla, las subidas siguen funcionando sin el límite por IP y se registra un error.

**Alternativas**: contar en la memoria del servidor; añadir Redis o una librería de límites; dejarlo todo en Traefik.

**Por qué**: en producción habrá varios procesos y la memoria de uno no la ven los demás; PostgreSQL ya está ahí, sin dependencias nuevas. Ante un olvido al instalar, es peor perder los comprobantes de todos que quedarse un tiempo sin el límite por IP.

## 2027-01-02 — Corregir un recibo: la fila es la versión vigente (tarea 2.8)

**Decisión**: la fila de `Recibo` contiene siempre la versión vigente. Antes de corregirla, `corregir_recibo` copia lo que decía a una tabla nueva, `VersionRecibo`, con el PDF anterior, el motivo, el usuario y la fecha. Todo va en una transacción con la fila bloqueada; el formulario lleva el número de versión que se estaba viendo, y si otra persona corrigió antes, no se guarda nada. El PDF nuevo usa otro nombre de archivo, así que el anterior nunca se sobrescribe, y se borra si algo falla.

**Alternativas**: guardar cada versión como otra fila de `Recibo`; guardar solo una bitácora de cambios, sin el PDF anterior.

**Por qué**: con una fila por versión, cada lista, cada conteo y el Excel tendrían que acordarse de filtrar la vigente, y la base ya no podría impedir folios repetidos (R1). Así todo lo que ya existía muestra el recibo corregido sin cambios, y el enlace del condómino sigue funcionando. Los montos del formulario son los impresos, no los de la cuota vigente, para no cambiar lo que estaba bien.

## 2027-01-02 — Fase 2 renumerada en orden de ejecución

**Decisión** (del autor): la fase 2 es una sola lista, numerada en el orden en que se hace, sin secciones de hechas ni de quitadas. La lista de no pagados y la eliminación de un condominio pasan antes de producción. El nombre "Mis Recibos" queda confirmado, y el dato extra de la página general se hará al final, con el envío automático. Las citas del código y de los documentos usan ya los números nuevos; los commits, las ramas y los PR anteriores (hasta el 44) conservan los viejos.

| Antes | Ahora |
|---|---|
| 2.13 | 2.1 |
| 2.11 | 2.2 |
| 2.15 | 2.3 |
| 2.16 | 2.4 |
| 2.8 | 2.5 |
| 2.3 | 2.6 |
| 2.7 | 2.7 |
| 2.2 | 2.8 |
| 2.21 | 2.9 |
| 2.1 | 2.10 |
| 2.17 | 2.11 |
| 2.22 | 2.12 |
| 2.20 | 2.13 |
| 2.5 | 2.14 |
| 2.12 | 2.15 |
| 2.4 | 2.16 |
| 2.10 | 2.17 |

Quitadas: las antiguas 2.6 (corregir una cuota), 2.9 (varias administradoras), 2.14 (color propio), 2.18 (caja chica) y 2.19 (estado de cuenta por correo); los motivos están en "Hoja de ruta revisada".

**Alternativas**: conservar los números viejos, desordenados, para no tocar las citas.

**Por qué**: la hoja de ruta se lee a diario y las citas se cambian una sola vez.
