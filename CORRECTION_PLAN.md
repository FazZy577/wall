# Plan de correcciones acordado

B01 a B10: implementados y probados. B11 a B14: pendientes.

B05: las consultas conservan el nombre canónico completo y la plataforma. El
colector admite variantes opcionales verificadas por identidad como alternativa
cuando no obtiene comparables; la CLI utiliza por defecto el nombre canónico.
Cada comparable conserva su consulta de origen en `source_query` durante la
ejecución. B06 añade su persistencia entre ejecuciones cuando se activa SQLite.

B06: persistencia configurable por `[persistence]`, versiones de anuncios,
estados y evidencias de identificación, fechas e intentos sin duplicar contenido
idéntico. Se conservan las tablas antiguas y se notifican fallos de almacenamiento.
Validación: 2.483 pruebas superadas; cuatro pruebas live excluidas; tipos y estilo correctos.

B07: modo `discovery` sin objetivos de juegos, categoría oficial de consolas y
videojuegos y plataformas opcionales como palabras clave. Conserva las búsquedas
canónicas. Registra alcance, páginas y motivo de parada en terminal, JSON y
SQLite cuando se activa la persistencia. Ejemplo: `config.discovery.example.toml`.
Los filtros de categoría se contrastaron con la web oficial el 2026-10-02.
Validación: 2.500 pruebas superadas; cuatro pruebas live excluidas; tipos y estilo correctos.

B08: IDs persistentes de juego y lanzamiento, plataforma/edición/formato separados,
referencias externas opcionales y registro SQLite independiente del JSON una vez
inicializado. Semilla migrada con 553 juegos y 847 lanzamientos, IDs conservados
en las fuentes del catálogo (versión 10). Renombrar no cambia la identidad ni la
caché; los registros provisionales no son valorables; Switch 2 es independiente
de Switch. Se mantienen excluidas de la valoración las ediciones no estándar y
los formatos no físicos. No se consulta ningún proveedor externo en este bloque.
Validación: 2.519 pruebas superadas; cuatro pruebas live excluidas; tipos, estilo
y comprobación del artefacto del catálogo correctos.

B09: proveedor intercambiable de metadatos y adaptador IGDB opcional, activado
mediante `[metadata]` y credenciales de entorno. Confirma nombre completo,
plataforma y contenido; persiste identidad y procedencia de forma atómica y
actualiza la detección compartida. Los juegos nuevos confirmados se reconocen
tras reiniciar sin editar el catálogo. Los errores dejan pendientes los nuevos
y aparecen en el informe. Una coincidencia parcial con un nombre antiguo no
permite valorar una entrega/subtítulo nuevo si falla la confirmación externa.
Homónimos sin referencia común, DLC, ediciones y anuncios inseguros no se confirman.
Validación: 2.563 pruebas superadas (44 nuevas de B09), cuatro live excluidas;
tipos, estilo y comprobación del catálogo correctos. IGDB se ha probado con HTTP
simulado y SQLite real, sin credenciales ni consultas externas autenticadas.
Permanece desactivado por defecto; la activación y sus límites se documentan en
OPERATIONAL_CLI.md. B10 añade reintentos y caducidad; B12 mantiene el presupuesto global del marketplace.

B10: caché SQLite de respuestas por proveedor y consulta, plazos persistentes
para resultados pendientes y fallos, caducidad de metadatos y presupuesto de
búsquedas por escaneo. Revisión limitada de observaciones pendientes/caducadas
al iniciar cada escaneo, con migración de observaciones B06–B09. El mantenimiento
solo actualiza identidades y nunca valora anuncios históricos. Las reclamaciones
temporales evitan solicitudes duplicadas concurrentes; cancelar libera la consulta.
Actualiza aliases verificados de la misma referencia externa sin cambiar IDs ni
nombre local y rechaza colisiones con otras identidades. `seed_catalog=false`
permite iniciar el descubrimiento con base vacía y sin leer la semilla.
Validación: 2.588 pruebas superadas (25 nuevas de B10), cuatro live excluidas;
tipos, estilo y artefacto del catálogo correctos. Se comprobó descubrir sin
catálogo, persistir un pendiente, resolverlo en otro escaneo sin reencontrar el
anuncio y reutilizar su identidad después sin consultar de nuevo al proveedor.
Sin consultas reales. Los reintentos ocurren al ejecutar escaneos, no mediante
un proceso permanente en segundo plano.

El texto siguiente conserva el alcance facilitado por el usuario.

1. B03 — Corregir composición, cantidades y precios de los lotes.
   Detectar qué artículos están realmente incluidos, cuántas unidades hay y si el importe corresponde al conjunto o a cada unidad. Dos juegos mencionados no bastan para afirmar que se venden juntos. Separar el número de títulos diferentes del número de copias.
   Para darlo por terminado: “50 € cada uno” nunca se interpreta como precio total; “busco otro juego” no aumenta el contenido; dos copias del mismo juego se representan correctamente. Un precio o contenido sin resolver impide emitir BUY.
2. B04 — Reconstruir la selección de comparables.
   Reutilizar el análisis del producto del bloque B02. Exigir coincidencia del juego, plataforma y características relevantes de la edición y formato. Excluir lotes, referencias contextuales y productos incompatibles. Eliminar la lista pequeña de nombres que actualmente decide si algo “parece un juego”.
   Para darlo por terminado: Elden Ring PS5 puede ser comparable aunque su descripción esté vacía; GTA V no sirve para valorar GTA IV; un lote no aporta su precio completo como precio de un juego; “FIFA 23, 20 euros” no se rechaza por confundir el importe con una versión.
3. B05 — Generar búsquedas de comparables sin cambiar la identidad.
   Construir consultas a partir de la identidad resuelta. Conservar entrega, subtítulo y plataforma. Utilizar variantes de nombre verificadas cuando existan; registrar qué consulta produjo cada resultado. Evitar abreviaciones construidas con reglas que puedan transformar un juego en otro.
   Para darlo por terminado: GTA IV nunca genera una búsqueda de GTA V; San Andreas mantiene su nombre; cambiar el alias del anuncio no altera arbitrariamente la identidad utilizada para valorar.
4. B06 — Guardar observaciones y desconocidos de verdad.
   Conectar persistencia a la CLI mediante configuración explícita. Aprovechar el trabajo SQLite existente, ampliándolo mediante un modelo adecuado: anuncio, texto observado, estado de identificación, evidencias, fechas e intentos. Evitar duplicar observaciones al procesar otra vez el mismo anuncio sin cambios.
   Para darlo por terminado: un juego desconocido sigue registrado después de reiniciar; el bot distingue un anuncio nuevo de uno ya visto; los fallos de almacenamiento aparecen de forma visible.
   El registrador actual de título y frecuencia sería una pieza de este bloque, pero por sí solo no constituye un sistema de descubrimiento.
5. B07 — Buscar anuncios sin exigir nombres de juegos conocidos.
   Añadir un modo de descubrimiento por categoría, plataforma y ubicación, usando los filtros que se compruebe que Wallapop admite. Conservar las búsquedas de títulos concretos como opción. Registrar el alcance de cada escaneo, sus páginas y sus límites para saber qué parte del mercado se ha consultado.
   Para darlo por terminado: un anuncio de un juego ausente del catálogo entra en el flujo sin añadir previamente su nombre. El informe permite distinguir un escaneo limitado de una búsqueda completa dentro del alcance configurado.
   No prometería descubrir todos los anuncios del mercado: la cobertura dependerá de los filtros, paginación y límites disponibles.
6. B08 — Crear una identidad de juego independiente del JSON.
   Introducir un identificador interno estable y referencias opcionales a proveedores externos. Separar juego, lanzamiento por plataforma y edición cuando sean relevantes para el precio. Mantener nombres alternativos como atributos, no como identidad. Permitir registros provisionales para desconocidos.
   Para darlo por terminado: cambiar un nombre no crea otro juego; versiones para plataformas diferentes no mezclan precios; Switch 2 nunca se interpreta como Switch original; un registro provisional no se trata como identidad confirmada.
   Este bloque prepara los contratos y la migración; todavía no necesita consultar un proveedor real.
7. B09 — Identificar juegos nuevos mediante fuentes externas.
   Implementar un proveedor intercambiable de metadatos. Buscar candidatos por el nombre extraído del anuncio y contrastar plataforma, entrega, subtítulo y tipo de contenido. Guardar resultados y procedencia en la base local.
   Para darlo por terminado: un juego ausente de los archivos iniciales puede identificarse automáticamente, persistirse y reconocerse en una ejecución posterior. Si el proveedor falla, los juegos conocidos siguen funcionando y los nuevos quedan pendientes.
   IGDB es una primera candidata técnica: ofrece identificadores, nombres alternativos, plataformas y relaciones entre juegos. Su documentación contempla acuerdos para integración comercial; habría que encajar el uso previsto antes de fijarlo como proveedor. Los precios de segunda mano se obtendrían de comparables del mercado. [Documentación oficial de IGDB](https://api-docs.igdb.com/).
8. B10 — Automatizar actualizaciones, reintentos y aprendizaje controlado.
   Resolver desconocidos cuando aparezcan y volver a consultar los pendientes tras un intervalo configurable. Actualizar metadatos con caducidad y límites de consultas. Distinguir “no encontrado”, “ambiguo” y “proveedor temporalmente caído”. No convertir automáticamente cualquier texto de vendedor en alias confirmado.
   Para darlo por terminado: un juego inicialmente desconocido puede pasar a identificado en una ejecución posterior sin editar archivos. No se repiten consultas idénticas continuamente ni se acumulan asociaciones incorrectas.
   La prueba decisiva: arrancar con la base local vacía, encontrar un juego nuevo, resolverlo, conservarlo y reutilizarlo. Así comprobaremos que el catálogo inicial ha dejado de ser obligatorio.
9. B11 — Corregir el arranque, cierre y captura de Playwright.
   Asegurar limpieza de recursos incluso si se cancela durante el arranque. Relacionar las respuestas con la búsqueda activa y su paginación. Descartar respuestas atrasadas o ajenas. Mantener errores diferenciados de navegación, captura y contenido.
   Para darlo por terminado: cancelar en cualquier etapa libera los recursos; una respuesta de FIFA no puede satisfacer una consulta de GTA. Primero se valida con simulaciones y después mediante una comprobación real acotada.
10. B12 — Controlar carga, caché y resultados parciales.
    Aplicar pausas entre búsquedas, presupuestos globales de peticiones y reintentos limitados para errores recuperables. Compartir comparables entre valoración individual y lotes dentro de un contexto compatible. Conservar páginas válidas si falla una posterior, marcando la búsqueda como incompleta.
    Para darlo por terminado: el límite incluye búsquedas iniciales y comparables; una segunda página fallida no borra la primera; dos lotes con el mismo juego reutilizan datos adecuados. La valoración sigue excluyendo el propio anuncio de cada candidato.
11. B13 — Resolver compatibilidad y consistencia técnica.
    Corregir estadísticas con una sola observación en las versiones de Python soportadas. Unificar fechas con zona horaria. Mantener Decimal en todo el cálculo monetario. Cerrar la posibilidad de sobrescritura concurrente cuando overwrite=false.
    Para darlo por terminado: las pruebas relevantes pasan en las versiones declaradas; fechas y cálculos son consistentes; dos ejecuciones no pueden sobrescribirse silenciosamente con la protección activada.
12. B14 — Actualizar ejemplos, distribución y documentación.
    Reparar los cuatro ejemplos defectuosos, las incidencias de Ruff y las instrucciones de desarrollo. Actualizar documentación al funcionamiento real, incluido descubrimiento automático. Generar y comprobar el paquete instalable desde una ubicación ajena al repositorio.
    Para darlo por terminado: una instalación limpia reproduce el comportamiento documentado, los ejemplos funcionan y el paquete distribuido contiene los recursos correctos. Este bloque se haría al cerrar los cambios funcionales.
