# Estado del proyecto wallapop-arbitrage

Última actualización: 2026-12-06, tras 3A-commit (3A-1 y 3A-2 commiteados y
subidos).
Este documento es la fuente de verdad del estado actual. Se lee al empezar
cada sesión y se actualiza al terminar cada sub-bloque aprobado.

## 1. Qué es el proyecto y objetivo de producto
- Bot para un revendedor de videojuegos: encuentra anuncios de **LOTES** en
  Wallapop, extrae los juegos y plataformas de cada anuncio, valora cada juego
  por separado y calcula la rentabilidad del lote con fórmulas (comisiones,
  envío, margen, riesgo). Debe responder en segundos.
- **Núcleo determinista**: detección, valoración y rentabilidad con reglas y
  fórmulas. Dinero siempre con `Decimal`.
- **IA solo opcional**, separada y apagada por defecto. Hoy no existe ningún
  código de IA en el repo (ver sección 10).
- Ningún lote con contenido pendiente o desconocido puede salir BUY: el tope
  MAYBE es fijo en código y no configurable.
- Costes reales (2B, en los TOML de ejemplo): el vendedor no paga comisión
  (`selling_fee_rate = "0.00"`); vender cuesta el sobre, 0,50 € por juego;
  comprar con envío cuesta precio + Protección Wallapop (solo EUR) + 2,75 € de
  envío del lote. Sin `[economics.acquisition]` el cálculo es el de antes.
  Desde 2C la terminal y el JSON muestran los supuestos de coste, avisan si la
  configuración es neutra y desglosan compra y venta en cada oportunidad.

### Limitaciones actuales
- Precio de mercado = mediana de los precios **PEDIDOS** en anuncios
  comparables (`DefaultMarketPriceEstimator`), no de precios de venta: es
  optimista. Desde 3P-2 existe `[pricing] method = "typical"` (precio típico,
  moda con tolerancia), activo en los TOML de ejemplo; el valor por defecto del
  código sigue siendo la mediana. Los ejemplos usan `group_selection =
  "cheapest_supported"` y rebaja de venta rápida 0,50 por juego.
- La Protección es una tabla calibrada con 5 lecturas (2026-12-04); Wallapop
  puede cambiarla sin avisar (configurable en `[economics.acquisition]`).
- El envío del lote es una cifra fija por moneda (2,75 € en EUR), no por peso.
- No se modelan el tiempo del usuario ni la fiscalidad.
- La terminal redondea el dinero a 2 decimales con el helper de siempre
  (`f"{x:.2f}"`, mitad al par): 2,775 se ve 2,78 y 51,225 se ve 51,22. Los
  valores internos y el JSON conservan todos los decimales.
- No hay búsqueda dirigida de lotes: los lotes solo entran si aparecen en una
  búsqueda de título o de categoría.
- Búsquedas en serie, sin caché de comparables compartida entre lotes e
  individuales.
- No hay modo "analizar esta URL".
- Catálogo de 847 lanzamientos en 7 plataformas, solo 50 de PS4 (PS3 141,
  PS5 145, Switch 119, Xbox 360 126, Xbox One 146, Xbox Series 120).

## 2. Cómo se trabaja
- Por **sub-bloques** pequeños, cada uno con objetivo único y lista de NO TOCAR.
- Comando `/wallapop <tarea>` (`.claude/skills/wallapop/SKILL.md`): estructura
  obligatoria (snapshot fuera del repo → baseline → diseño → rojo → verde →
  validación → code-review → entrega), enrutado de skills por fase, invariantes y
  entorno. Solo lo invoca el usuario (`disable-model-invocation: true`).
- `CLAUDE.md` del proyecto: método, invariantes y orden de leer este documento
  al empezar. Tiene prioridad sobre plugins y skills.
- El usuario trae los prompts de sub-bloque desde **otro chat que revisa cada
  entrega**. Un prompt de sub-bloque ES el plan aprobado: no se reabre
  brainstorming; si algo no cuadra, se para y se explica.
- La primera línea de cada entrega dice qué skills se cargaron de verdad.
- Sin commit ni push salvo petición explícita.

## 3. Estado git
Verificado con `git` el 2026-12-06, tras 3A-commit.
- Rama `feat/multiplatform-support`, subida a `origin/feat/multiplatform-support`.
  `main` sin tocar (`f76897a`, igual que `origin/main`).
- **Todo el trabajo está commiteado y subido.** Commits del sub-bloque 1C sobre
  `b4cb6c5`, cada uno verificado en su propio worktree (suite completa, mypy 0,
  ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `83644a0` | test(env): run CLI entrypoint tests with the installed environment | 2 588 |
  | `73785de` | fix(stats): support percentiles with a single observation | 2 589 |
  | `266efc6` | feat(lots): typed listing fragments, complete identity and capped extras | 3 182 |
  | `0738315` | feat(report): show unknown lot content and escape invisible JSON text | 3 201 |
  | `a130e38` | test: guard sources against literal invisible characters | 3 204 |
  | `174a332` | chore(tooling): add Claude Code project setup and ignore local files | 3 204 |
  | `feed375` | chore: remove stray timated_price file | 3 204 |
  | `c950084` | docs: add correction plan, audit and project state | 3 204 |
  | `2bd7d9c` | docs: update project state after 1C | 3 204 |
  - `266efc6` junta identidad (C2.1-C3.2) y lotes (C4.1, 1B-1, 1B-2): el
    registro de enrutado del orquestador usa `unresolved_items` de
    `candidate_classification.py`, así que por separado no quedan en verde.
- Commits del sub-bloque 1D:
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `bb04564` | chore: normalize line endings with .gitattributes | 3 204 (árbol principal, clon limpio y worktree normal) |
  | `20163ff` | docs: record line ending normalization | 3 204 |
- Commits del bloque 2, cada uno verificado en su propio worktree normal
  (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `188de29` | feat(domain): Wallapop buyer protection fee table calibrated from app readings | 3 282 |
  | `282311b` | feat(economics): real Wallapop acquisition and selling costs, configurable lot thresholds | 3 361 |
  | `ce6f60e` | feat(report): cost assumptions header and per-opportunity cost breakdown | 3 384 |
  | `a90ecc3` | docs: update project state after block 2 | 3 384 |
- Commits de 3-commit (R1, 3-0, 3P-1 y 3P-2), cada uno verificado en su propio
  worktree normal (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `bafa067` | test(fixtures): real lot listings dataset and extraction benchmark (R1/3-0) | 3 388 |
  | `127f483` | feat(pricing): alias-aware identity and typical market price (3P-1/3P-2) | 3 553 |
  | este commit | docs: update project state after R1, 3-0, 3P-1 and 3P-2 | 3 553 |
  - `127f483` junta 3P-1 y 3P-2: `needs_identity_resolution` exige `game_names`
    y la versión final de `composition.py` (la que lo pasa) también monta el
    precio típico; sin ella el 3P-1 queda en rojo (comprobado en un worktree:
    `TypeError ... missing 1 required positional argument: 'game_names'`).
  - Mini-arreglo antes de commitear: con `[pricing] method = "typical"`,
    `group_selection` es obligatorio (error "con method = 'typical' debes elegir
    group_selection: 'cheapest_supported' o 'largest'"); con `median` sigue
    prohibido. Nunca se usa en silencio una estrategia no elegida.
  - Privacidad final de `tests/fixtures/real_listings/`: `[UBICACION]` en r1 (5
    anuncios, punto de recogida) y en r3_0 (`g004`), `[VENDEDOR]` en `r1-071`
    (nombre de tienda, 2 menciones) y `[REFERENCIA]` en `g009` (código con 7
    dígitos). `r1_baseline_metrics.json` regenerado a propósito:
    `unknown_extra` 398 → 395 (el fragmento de recogida dejaba 3 extras en
    anuncios AMBIGUOUS; disposiciones y motivos iguales). Recall sin cambios.
  - Datos crudos e id reales en `output/` (ignorado). Copia `pre-3commit` (370
    ficheros, restauración verificada).
- Commits de 3A-commit (3A-1 y 3A-2), cada uno verificado en su propio
  worktree normal (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `2702067` | feat(lexicon,comparables): lot lexicon and comparable filter recall (3A-1/3A-2) | 3 642 |
  | este commit | docs: update project state after 3A | 3 642 |
  - `2702067` junta 3A-1 y 3A-2: los dos tocaron `sale_text_lexicon.py` y
    `sale_terms.py`, y con solo los ficheros de 3A-1 (en su versión final)
    sobre `d816ef3` la suite queda en rojo (comprobado en un worktree: 3
    fallos, `g024` cambia de veredicto por la ruta "incluye X" fuera de lote y
    las dos métricas guardadas no cuadran). Separarlos exigiría inventar un
    estado intermedio que nunca se ejecutó.
  - Copia `pre-3Acommit` (379 ficheros en `SHA256SUMS`, restauración
    verificada en un worktree: árbol idéntico).
- **Stash eliminado** tras el push. Era `54eeb9386f05a6f79a725348c5e4f8c7a4598173`
  (base `26bfdbb`, equivalente al contenido de `b4cb6c5` más
  `CORRECTION_PLAN.md` y el fichero basura `covery)…`). Exportado y comprobado en
  `C:\Users\Vlad5\wall-backups\pre-1C\stash\` (`stash.patch`, los 31 ficheros de
  `^3`, `STASH_COMMIT`, `PARENTS`, `SHA256SUMS`). Recuperable además con
  `git fsck` mientras el objeto no se purgue.
- **Copias de seguridad** fuera del repo, en `C:\Users\Vlad5\wall-backups\`.
  Cada una tiene `<nombre>.patch` (`git diff HEAD --binary`), `untracked/`
  (ficheros sin seguimiento), `tree_raw/` (copia del árbol de trabajo) y
  `SHA256SUMS`. Restauración verificada al crearlas.
  - `pre-1B1` (287 ficheros, además `modified_raw/`): estado tras la auditoría y
    1A, antes de tocar código.
  - `pre-1B2` (415): tras 1B-1, 0 y 0b.
  - `pre-1B3` (419): tras 1B-2.
  - `pre-1B3b` (423): tras 1B-3.
  - `pre-1C` (427, más `HEAD`, `status.txt` y `stash/`): todo el trabajo sin
    commitear justo antes de 1C.
  - `pre-1D` (341): árbol limpio en `2bd7d9c`, con los bytes del disco previos
    a la normalización (CRLF y mixtos incluidos) en `tree_raw/`.
  - `pre-2A` (344): árbol limpio en `20163ff`, antes de 2A.
  - `pre-2B` (348): con 2A sin commitear, antes de 2B.
  - `pre-2C` (352): con 2A y 2B sin commitear, antes de 2C.
  - `pre-2commit` (360): con 2A, 2B y 2C sin commitear, antes de sus commits.
  - `pre-3P1`, `pre-3P2`: antes de 3P-1 y de 3P-2.
  - `pre-3commit` (370): con R1, 3-0, 3P-1 y 3P-2 sin commitear, antes de 3-commit.
  - `pre-3A1`: antes de 3A-1.
  - `pre-3Acommit` (379): con 3A-1 y 3A-2 sin commitear, antes de 3A-commit.

## 4. Historial
Números de suite: `pytest -m "not live"` (4 deseleccionados `live`).

**Auditoría (2026-12-03)**, solo lectura → `docs/audit/AUDITORIA_2026-12-03.md`.
Estado real frente al documento de contexto: búsqueda de lotes y extractor
PARCIALES, sin IA, catálogo de 847 lanzamientos en 7 plataformas, solo existe el
subcomando `scan`. Suite: 4 fallos / 2 908 superados (606 s); los 4 fallos, de
lotes. Plan de mejoras con dependencias.

**1A**, diagnóstico sin cambios. Causa raíz de los 4 fallos: solo
`src/domain/entities/sale_terms.py` (el "contexto de lote" bloqueaba cualquier
palabra fuera de una lista cerrada). Bisección por fichero: HEAD + solo
`sale_terms.py` basta para fallar. HEAD: 5 fallos / 2 584 (entorno: `uv` no está
en el `.venv`); árbol: 4 fallos / 2 909 (con sonda).

**1B-1**, fragmentos tipados (`SaleFragmentKind`) en `sale_terms.py` y léxico en
`sale_text_lexicon.py`, sin cambiar decisiones. Arreglada la regresión de la
fixture A; la B seguía fallando por `UNKNOWN_EXTRA`. 205 tests nuevos. Suite:
2 fallos / 3 116 (3 115 sin la sonda). mypy 0 (105 ficheros), ruff 7 `UP017`.

**0 y 0b**, herramientas. Superpowers con ámbito de proyecto, 4 skills en
`.claude/skills/` (python-testing-patterns, software-architecture,
edge-case-generator, playwright-best-practices), skill `/wallapop`,
`CLAUDE.md` y `SUPERPOWERS_DISABLE_TELEMETRY=1` en `.claude/settings.json`. Sin
cambios de código.

**1B-2**, extras desconocidos. Con 2 o más títulos conocidos, precio TOTAL y sin
otros bloqueantes, los extras valen 0 € y el lote queda como máximo en MAYBE
(`UNKNOWN_CONTENT_RECOMMENDATION_CAP`, motivo `unknown_content_capped`,
`buy_blocked_by_unknown_content`). Auditoría del léxico de ruido. Bugs propios
corregidos: "varias copias" como extra; tope aplicado a lotes incompletos. Suite:
0 fallos / 3 182 (+28 léxico, +37 extras). mypy 0, ruff 7.

**1B-3**, informes. Terminal y JSON muestran extras, "Known games valued: X/Y",
tope y "Would be BUY without unknown content - review manually". Campos JSON
nuevos sin quitar ninguno; `schema_version` sigue en 2. Suite: 0 fallos /
3 188. mypy 0, ruff 7.

**1B-3b**, escape del JSON. DEL, C1, Cf (bidi, ancho cero, BOM), U+2028/U+2029 y
sustitutos sueltos se escriben como `\uXXXX` en todo el documento, sin pérdida;
ñ, acentos, emoji y CJK siguen legibles; informes sin esos caracteres, idénticos
byte a byte. Suite: 0 fallos / 3 201. mypy 0 (105 ficheros), ruff 7.

**H2**, traspaso de sesión: este documento completo, `CLAUDE.md` (leerlo al
empezar) y SKILL.md (actualizarlo al terminar). Solo documentación.

**1C**, commits y push. Copia `pre-1C` y stash exportado. Correcciones previas:
limitaciones actuales en este documento, `.gitignore` con `.superpowers/` y
`.claude/settings.local.json`, `timated_price` borrado y test guardián de
caracteres invisibles en `src/` y `tests/`. 9 commits temáticos, cada uno en
verde en su worktree; push a `origin/feat/multiplatform-support` y stash
eliminado. Suite final: 0 fallos / 3 204. mypy 0, ruff 7.
*Corrección (1D):* la entrega de 1C dijo "skills de terceros sin modificar"
comparando solo el disco (CRLF) con la copia de instalación. En el repo quedaron
en LF porque `autocrlf=true` convirtió al hacer `git add`. En 1D se descargó
cada skill de upstream en su commit fijado: los 68 ficheros del repo coinciden
**byte a byte** con upstream (todos LF allí). El CRLF lo añadió el checkout de
Windows al instalarlas; el repo guarda exactamente el original.

**1D**, finales de línea. Copia `pre-1D`. Diagnóstico: el índice ya estaba todo
en LF (336 `i/lf` y un vacío); la mezcla solo existía en el disco (196 `w/crlf`,
15 `w/mixed`) por `autocrlf=true`. `test_catalog_build_tool` fallaba en un
checkout CRLF porque `check_runtime_catalog` compara los bytes LF que genera
`build_catalog.py` con un `game_catalog.json` escrito como CRLF (reproducido en
un worktree normal). Sin código que arreglar (no hubo commit A).
`.gitattributes` con `* text=auto eol=lf`, sin exenciones; `--renormalize` no
cambió ningún blob (commit `bb04564` = solo `.gitattributes`). Árbol principal
refrescado (`rm --cached` + `reset --hard`): 337 `w/lf`, `.venv` e ignorados
intactos. Clon limpio y worktree normal, sin trucos: todo `w/lf`, 3 204 verdes.
`.git-blame-ignore-revs` y `.claude/skills/THIRD_PARTY.md` (origen, commit y
licencia de cada skill de terceros).

**2A**, tarifa de la Protección Wallapop (commit `188de29`). Objeto de dominio puro
en `src/domain/value_objects/buyer_protection.py`: `ProtectionTier`,
`BuyerProtectionFeeTable.fee_for(price)`, `ProtectionUnavailableError` y la
constante `WALLAPOP_BUYER_PROTECTION_2026_12`. Decimal en todo, inmutable,
validado al construirse, aritmética en un contexto decimal fijo. NO conectado
todavía a `resale_economics.py` ni a la configuración (2B). 78 tests nuevos en
`tests/unit/test_buyer_protection_fee.py` (rojo: 73 fallos con el esqueleto).
Code-review: 3 nits corregidos (cuanto solo potencia de diez, contexto decimal
fijo, `_raw_fee` privado). Suite: 0 fallos / 3 282. mypy 0 (106 ficheros),
ruff 7.

**2B**, costes reales en el cálculo (commit `282311b`). Dominio:
`AcquisitionCostModel(mode, protection)` y `AcquisitionMode` (SHIPPING /
IN_PERSON) en `ResaleEconomicPolicy.acquisition`; `acquisition_shipping_cost`
por moneda en `ResaleAbsoluteCosts` (mismo patrón que `acquisition_overhead`);
la Protección solo se cobra en EUR (`PROTECTION_CURRENCY`). `EconomicBreakdown`
gana `protection_fee`, `acquisition_shipping_cost` y `protection_available`
(aditivos). Coste de compra = precio + Protección + envío + overhead; punto de
equilibrio, margen y ROI no cambian de fórmula. Por encima de 2 500 € los dos
analizadores capturan `ProtectionUnavailableError` → SKIP con
`PROTECTION_UNAVAILABLE`, puntuación 0 y desglose informativo marcado
`protection_available=False`. Umbrales de lote configurables
(`lot_min_net_profit_margin_percent` 25,0 y `lot_min_aggregate_confidence_score`
0,50 por defecto); el tope MAYBE sigue fijo. Configuración:
`[economics.acquisition]` con `mode`, y opcionalmente `protection_rounding` y
`[[economics.acquisition.protection_tiers]]` (sin tramos → tabla calibrada).
Un `acquisition_shipping_cost` distinto de 0 exige la sección (si no, se
cobraría envío sin Protección). Valores por defecto neutros: un TOML antiguo da
exactamente los mismos números. Oráculos exactos: lote de 30 € con 20+25+15 €
→ 15,535 € y BUY (antes 12,925 € y MAYBE). 79 tests nuevos (incluido 1 del
review) en `test_acquisition_costs.py` y `test_cli_acquisition_config.py`.
Code-review: 1 importante corregido (envío sin sección), 2 nits aplazados.
Suite: 0 fallos / 3 361. mypy 0 (106 ficheros), ruff 7.

**2C**, informes con los costes reales (commit `ce6f60e`). Solo presentación.
`CostAssumptions` (vista de solo lectura de `[economics]`) que `main.py` pasa a
los dos informes. Terminal: bloque "COST ASSUMPTIONS" al principio (modo, tabla
de Protección y redondeo, envío y sobrecoste por moneda, comisión, coste fijo,
rebaja, colchón, umbrales) con "WARNING: neutral acquisition costs..." si no hay
`[economics.acquisition]` ni envío; en cada oportunidad, líneas "Purchase: ..."
y "Selling: ..." y, si falta la Protección, "Protection unavailable above 2500.00
EUR: figures are informative only". JSON: `cost_assumptions` (con
`neutral_acquisition_costs`) y, en cada oportunidad, `protection_fee`,
`acquisition_shipping_cost`, `protection_available` y `total_acquisition_cost`;
`schema_version` sigue en 2. Regresión contra la salida pre-2C guardada:
solo cambian la cabecera y las dos líneas por oportunidad. Code-review: 1
importante corregido (el detalle "(N x por juego)" podía contradecir el
desglose), 1 nit corregido (texto "in person" solo si no hay Protección ni
envío), 1 nit aplazado.
Suite: 0 fallos / 3 384 (23 tests nuevos). mypy 0 (107 ficheros), ruff 7.

**R1**, primera prueba real contra Wallapop (2026-12-05), solo observación; ni
código ni tests tocados. Red solo a Wallapop con el cliente Playwright del bot,
envuelto por un guardián externo (2,5 s entre búsquedas, presupuesto de 30
comparables, parada ante el primer 403/429/timeout/formato raro): 22 peticiones
(3 de candidatos, 3 de lotes, 16 de comparables), ningún bloqueo ni error.
- Parte A (`scan` real, descubrimiento PS4/PS5/Switch, 4 resultados por
  búsqueda): 12 anuncios, todos IGNORED (consolas y mandos), 18,7 s. La
  búsqueda por categoría + plataforma devuelve hardware, no lotes.
- Parte B ("lote juegos ps4/ps5/switch", 1 página): 109 anuncios únicos →
  10 ELIGIBLE_LOT, 76 AMBIGUOUS (34 `unresolved_sale_terms`, 21
  `ambiguous_multiplatform`, 20 `unsupported_edition`, 1 contextual), 23
  IGNORED (18 `no_included_game`). 69 anuncios con contenido no reconocido.
- 3 lotes valorados (uno por plataforma): los 3 salen SKIP (dos `overpriced_lot`
  y uno `incomplete_valuation`). GTA V PS4 se queda sin comparables (los 40
  resultados se descartan en el filtro).
- Tiempos: búsqueda de anuncios 1,1-5,9 s (primera, con arranque de Chromium);
  comparable 1,0-2,6 s (media 1,36 s); lote valorado 7,5-11,1 s, de los que la
  mayor parte es la pausa de cortesía entre búsquedas.
- Datos en `output/r1/` (ignorado por git), sin datos del vendedor; scripts
  fuera del repo. Detalle de hallazgos en la sección 8.
- Corrección (3-0): una descripción de R1 contenía el nombre de la tienda de un
  vendedor en su firma; se sustituyó por `[VENDEDOR]` en `output/r1/` y en el
  dataset. No había otros nombres (escaneo de líneas de firma).

**3-0**, diagnóstico de comparables y dataset real (commiteado en `bafa067` y `127f483`; sin cambiar
comportamiento). Una sola búsqueda real ("Grand Theft Auto V PS4", 1 página,
40 anuncios) con el guardián de R1, en `output/r3-0/`.
- De los 40: 6 descartes correctos (otro juego, solo carátula, solo caja, un
  lote, una consola, un código digital), 21 falsos negativos claros y 13
  dudosos ("Premium Edition", decisión de producto). Causa raíz en la sección 8.
- Los anuncios de comparables de FC 24 PS4 y Donkey Kong de R1 no se habían
  guardado: no se analizaron (sin más peticiones).
- Dataset `tests/fixtures/real_listings/r1_lots.json`: los 109 anuncios de R1
  anonimizados (ids sintéticos `r1-001`...`r1-109`, solo título, descripción,
  precio y moneda), con README. Benchmark `tools/benchmarks/extraction_benchmark.py`
  → `r1_baseline_metrics.json` (10 ELIGIBLE_LOT, 76 AMBIGUOUS, 23 IGNORED,
  idéntico a R1). `tests/unit/test_extraction_benchmark.py` exige regenerar las
  métricas a propósito si el extractor cambia.

**3P-1**, residuo de alias en `needs_identity_resolution` (commiteado en `127f483`).
- Antes se quitaba del texto solo la coincidencia más larga de un nombre; ahora
  se quitan todas las apariciones de todos los nombres de la MISMA identidad
  (nombre canónico, texto detectado y alias), de más largo a más corto y por
  palabras enteras. Los nombres de otras identidades nunca se quitan.
- Los alias llegan por un puerto de dominio, `IGameNameSource.names_for(game)`
  (`src/domain/interfaces/game_names.py`), implementado por el registro en uso:
  `PackagedGameCatalog` (índice en memoria) y `SqliteGameRegistry` (consulta por
  `release_id` en cada llamada, así ve los alias aprendidos después, p. ej. con
  IGDB). La composición inyecta el mismo registro en el filtro de comparables,
  en `VerifiedMetadataResolver` y en el orquestador. La coincidencia de identidad
  usa las reglas de `GameIdentity`.
- GTA V PS4 (40 anuncios reales, fixture `r3_0_gta_v_ps4_comparables.json`):
  comparables aceptados 0 → 15. La ruta individual ya no marca
  "Grand Theft Auto V (GTA V) PS4" como `UNCONFIRMED_IDENTITY`.
- Benchmark R1 sin cambios (109 lotes, ninguno ELIGIBLE_INDIVIDUAL: el paso de
  identidad no se les aplica). Suite 3 450.
- Solo el nombre canónico y el texto detectado hacen que una frase de la
  descripción cuente como "nombra el producto" (como antes); los alias solo se
  quitan como nombre. Lo exige un test (hallazgo de la revisión de 3P-1).

**3P-2**, precio típico (TERMINADO, commiteado en `127f483`).
- Red: 4 búsquedas reales de 1 página con el guardián de R1 (SMO, DKC Tropical
  Freeze, Super Mario Maker 2, AC Mirage PS5), sin bloqueos. Fixture anonimizado
  `r3p2_typical_price_comparables.json` (159 anuncios) con etiqueta de verdad
  por anuncio (`comparable_valido` true/false/"dudoso" y `motivo`, reglas en el
  README): 115 válidos, 24 no válidos, 20 dudosos.
- Algoritmo (dominio puro + `ResaleOutlierRemoval` + `TypicalMarketPriceEstimator`):
  basura < 0,50 × mediana; Tukey solo por arriba, recalculado tras la basura y con
  las abstenciones de siempre; apoyo en [p − t, p + t], t = max(5 % p, 0,50);
  mediana de la ventana elegida a céntimos (ROUND_HALF_UP); apoyo < 3 → mediana
  limpia y `typical_price_supported = False`. La confianza mantiene su fórmula.
  `group_selection`: "largest" (más apoyo, empate al más barato) o
  "cheapest_supported" (el precio más barato con apoyo ≥ 3).
- Primera calibración sobre los aceptados por el filtro: SMM 24,50 y ACM 12,00
  fuera de rango → parada. Decisión del usuario: calibrar el ESTIMADOR sobre los
  VÁLIDOS y medir el filtro aparte.
- Calibración sobre los válidos: ninguna estrategia acierta los 4. "largest":
  SMO 30,00 ✓, DKC 30,00 ✓, SMM 24,50 ✗ (19–20), ACM 12,00 ✗ (9,99–10).
  "cheapest_supported": SMO 27,00 ✗ (29,99–30), DKC 28,00 ✓, SMM 20,00 ✓,
  ACM 10,00 ✓. GTA V PS4: 15,00 / 12,00.
- Benchmark de recall del filtro (`comparable_recall_benchmark.py`,
  métricas guardadas): SMO 0,7667, DKC 0,2000, SMM 0,6552, ACM 0,8710; total
  0,6435 (precisión 0,9737). Es la cifra que tiene que subir el 3A.
- `[pricing]` en la config (por defecto `median`; parámetros solo con
  `typical`), composición en las dos rutas, línea "Price method" en la cabecera
  COST ASSUMPTIONS y `cost_assumptions.price_method` en el JSON.
- **Decisión del usuario (2026-12-05)**: `group_selection = "cheapest_supported"`
  (grupo claro más barato, más prudente frente a BUY falsos) y
  `quick_sale_discount_per_item = "0.50"` en los dos TOML de ejemplo (antes 1,50
  con la mediana). El código y el esquema siguen con `method = "median"` por
  defecto; "largest" sigue disponible y cubierto por tests unitarios.
- Regresión fija sobre los válidos (`test_typical_price_calibration.py`): SMO
  27,00 (apoyo 3), DKC 28,00 (7), SMM 20,00 (9), ACM 10,00 (7), GTA V PS4 12,00
  (3); venta con rebaja 0,50: 26,50 / 27,50 / 19,50 / 9,50 / 11,50. El usuario
  validó exactamente ACM 9,50 y GTA V 11,50; SMM y DKC se corrigieron al etiquetar
  los válidos.
- Oráculo de los TOML de ejemplo (lote 30 €, referencias 20/25/15) cambiado a
  propósito por la rebaja: ingreso 58,50, sobres 1,50, colchón 2,925, compra
  35,69, beneficio 18,385 (antes 15,535), margen 31,43 %, ROI 51,51 %. Los
  oráculos del 2B con configuración explícita (15,535 y 12,925) no cambian.

### 3A-1: léxico de lotes (2026-12-06, commit `2702067`)
- Redacción de plantilla que ya no cuenta como contenido, en 4 categorías
  documentadas en `docs/lexicon/README.md` y en `LOT_LEXICON_CATEGORIES` (un
  test exige que cada entrada esté en su sección):
  a) cabeceras de plantilla, que se reconocen a nivel de cláusula: con conteo
  son `count_claim` (validado contra los juegos detectados) y sin conteo son
  `noise`; la consola solo cuenta tras una palabra de juego;
  b) logística y comercio como frases completas (la regla 1B-2 se mantiene);
  c) estado neutro: idiomas y papel del propio juego, en singular;
  d) formato: "PlayStation N" se escribe psN, el paréntesis solo con la
  plataforma es ruido y no se corta tras una inicial (salvo I, V, X).
- Riesgo (`CONDITION_RISK`), filtro de comparables, estimador, economía,
  detector y catálogo sin tocar. `_BOX_OR_MANUAL_ONLY` (ruta fuera de lote) sin
  tocar.
- R1: **ninguna disposición cambia** (10 ELIGIBLE_LOT / 76 AMBIGUOUS / 23
  IGNORED). Fragmentos bloqueantes en AMBIGUOUS: unknown_extra 395 → 366,
  identity_conflict 26 → 25, condition_risk 11, count_conflict 1 → 0. Los
  lotes que pierden bloqueantes conservan otros: juegos que el catálogo no
  detecta (la cabecera "Lote de 6" no cuadra con las unidades detectadas),
  ediciones (3E), "(5€)", riesgo por juego (3D), alias (3B) y multiplataforma
  (3C).
- Artefactos corregidos de paso: "PlayStation 4. juegos" ya no se lee como "4
  juegos" (r1-030: count_conflict falso → unknown_extra) y el "3" de
  "PlayStation 3" ya no da conflicto de identidad (r1-012).
- Comparables r3p2: idéntico (recall 0,6435, precisión 0,9737, mismos ids). El
  filtro no pasa por este lector: subir el recall es 3A-2.
- Validación: suite 3 624 passed, 4 skipped (3 553 + 71 nuevos); mypy 0; ruff
  los mismos 7 `UP017`; guard de invisibles en verde. Rojo comprobado con el
  código anterior: 38 de los tests nuevos fallan y los 30 restantes, que son
  contra-ejemplos y sondas ya neutras, pasan.

### 3A-2: filtro de comparables (2026-12-06, commit `2702067`)
- Diagnóstico de los 41 falsos negativos de r3p2 más `g004` y `g019`: la
  elegibilidad (ruta "incluye X" fuera de lote, 27), el residuo de identidad
  (descripción 7, título 5) y `_OTHER_PRODUCT` ("funda original", "protector
  para el polvo", 3).
- Arreglos, con el léxico de 3A-1 y sin léxico nuevo de riesgo (categorías en
  `docs/lexicon/README.md` y `COMPARABLE_LEXICON_CATEGORIES`):
  a) estado neutro en el residuo de identidad = la categoría c) de lotes
  (`NEUTRAL_STATE_WORDS`); el título no admite caja, manual ni soporte;
  b) la caja o funda del propio juego en la DESCRIPCIÓN (`OWN_PACKAGING`) no es
  otro producto; con "de/para", marca, plataforma o consola detrás sigue siendo
  accesorio, y en el título sigue rechazando;
  c) "solo cartucho", "solo disco", "sin caja", "no incluye caja/carátula"
  rechazan el comparable con `CONDITION_RISK` ("no incluye/no viene con" = "sin").
  `_BOX_OR_MANUAL_ONLY` desaparece: la ruta fuera de lote usa el léxico c).
- Recall / precisión r3p2 (antes → después): SMO 0,7667 → 0,9000 / 0,9583 →
  1,0000; DKC 0,2000 → 0,3600 / 1,0 → 1,0; SMM 0,6552 → 0,8621 / 0,9500 →
  1,0000; ACM (Assassin's Creed Mirage) 0,8710 → 0,9355 / 1,0 → 1,0; total 0,6435 → 0,7826 / 0,9737 →
  1,0000. Los 16 aceptados nuevos están etiquetados válidos; `smo005` y
  `smm040` pasan a rechazados.
- GTA V: el fixture r3_0 separa la VERDAD del comportamiento
  (`comparable_valido`/`motivo`, mismas reglas que r3p2): 19 válidos, 7 falsos,
  14 dudosos (edición). `g024` aceptado (decisión del usuario), `g019`
  aceptado; quedan `g004` (emojis como separador) y `g029` ("mapa físico
  original en el interior"). Recall GTA 15/19 → 17/19, precisión 1,0. El
  benchmark de recall mide ya 5 juegos (total 0,7985, precisión 1,0) y el test
  de GTA comprueba la regla dura (todo aceptado es válido) y fija el recall.
- Calibración GTA V desde las etiquetas: 12,00 igual, apoyo 3 → 4 (`g024`),
  actualizado a propósito.
- Precio típico (cheapest_supported) sobre los ACEPTADOS frente a lo calibrado:
  SMO 28,50 (27), DKC 28,00 (28), SMM 18,00 (20), ACM 10,00 (10), GTA V 12,00
  (12). SMO y SMM siguen desviados porque entre los aceptados hay dudosos
  (SMM 5, SMO 2).
- R1: ninguna disposición cambia; `unknown_extra` 366 → 364 ("fotos" en
  `r1-052` y `r1-070`, correcto).
- Métrica nueva de R1, `blockers_per_ambiguous_listing` (solo medición): de 76
  AMBIGUOUS, por número de categorías 1:10, 2:33, 3:24, 4:5, 5:4; con una sola
  categoría: juego no reconocido 8, riesgo por juego 1, otro 1; desbloqueables
  si desapareciera una categoría: juego no reconocido 8, riesgo por juego 1, el
  resto 0. Presencia: juego no reconocido 70, otro 31, multiplataforma 22,
  edición 20, precio por juego 17, alias 17, riesgo 11.
- Validación: suite 3 642 passed, 4 skipped; mypy 0; ruff los mismos 7
  `UP017`; formato de lo tocado limpio; guard de invisibles en verde (17).
  Revisión: el agujero de `OWN_PACKAGING` con marca o plataforma detrás
  ("Funda original Nintendo") se arregló con tests en rojo primero.


## 5. Decisiones de producto
- **Tipos de fragmento** (`SaleFragmentKind`): `KNOWN_ITEM`, `NOISE`,
  `COUNT_CLAIM`, `CONTEXT_REFERENCE`, `UNKNOWN_EXTRA`, `COUNT_CONFLICT`,
  `IDENTITY_CONFLICT`, `CONDITION_RISK`, `EXCLUSION`. Bloquean
  (`BLOCKING_FRAGMENT_KINDS`): `UNKNOWN_EXTRA`, `COUNT_CONFLICT`,
  `IDENTITY_CONFLICT`, `CONDITION_RISK`, `EXCLUSION`.
- Bloqueante distinto de `UNKNOWN_EXTRA` → AMBIGUOUS, sin valorar. "Varias
  copias" es conflicto de conteo.
- **Exclusiones**: solo bloquean si nombran un juego del lote (decisión del
  usuario en 1B-1: "Bloquear si toca el lote").
- **Extras desconocidos = 0 €** con tope MAYBE fijo, solo si: precio TOTAL,
  evidencia de cantidades correcta, 2 o más títulos conocidos (en código
  `len(quantities) >= 2`) y todos los bloqueantes son `UNKNOWN_EXTRA`
  (`SaleTerms.only_unknown_extras_pending`). El tope solo se aplica si la
  valoración está completa. Un solo título conocido + extras sigue AMBIGUOUS.
- **"Sin caja", "sin manual", "sin carátula" y "solo disco"** → `CONDITION_RISK`
  (bloquean). Es conservador; se revisa en el bloque 3.
- **Léxico de ruido auditado** en 1B-2 (`test_sale_noise_lexicon_audit.py`): la
  entrega o el envío ya no esconden un título ("Entrega en mano FIFA 19" →
  extra); "pack/bundle con algo" → conflicto de identidad.
- **Escape del JSON** (1B-3b): `write_json_report` post-procesa la salida de
  `json.dumps` en un único punto (`_escape_invisible`), con `ensure_ascii=False`.
  La terminal sanea aparte con `_one_line` y corta fragmentos a 80 caracteres.
- **Protección Wallapop** (2A): la paga el COMPRADOR que compra con envío (el
  vendedor no paga comisión), así que es un coste de ADQUISICIÓN del lote. Tabla
  calibrada `WALLAPOP_BUYER_PROTECTION_2026_12` con lecturas reales del resumen
  de pago de la app, hechas por el usuario el **2026-12-04**: 10,00 → 1,69;
  15,00 → 1,81; 35,00 → 3,31; 60,00 → 5,19; 150,00 → 11,94. Modelo que las
  reproduce exactamente:
  - precio ≤ 13,00 → 1,69 fijo (fuentes secundarias; confirmado por la lectura
    de 10 €);
  - 13,00 < precio ≤ 657,00 → 0,69 + 0,075 × precio, truncado a céntimos
    (ROUND_DOWN);
  - 657,00 < precio ≤ 2500,00 → 50,00 fijo (fuentes secundarias);
  - precio > 2500,00 → sin Protección (`ProtectionUnavailableError`): no se
    puede comprar con envío.
  Discontinuidad conocida y conservada: de 13,01 a 13,33 € la fórmula da menos
  de 1,69 (13,01 → 1,66); vuelve a 1,69 en 13,34. Wallapop puede cambiar la
  tarifa sin avisar: desde 2B es configurable en el TOML.
- **Costes reales** (2B, decididos con el usuario): Wallapop no cobra al
  vendedor (comisión 0); vender cuesta el sobre, 0,50 €/juego (a todos, por
  prudencia); comprar con envío = precio + Protección + 2,75 € de envío del lote
  (fijo, no por peso), igual en la ruta individual y en la de lote; en mano
  (`in_person`) sin Protección ni envío. Se mantienen la rebaja de venta rápida
  (1,50 €/juego) y el colchón del 5 %. La Protección solo se aplica a EUR
  (tarifa de Wallapop España). No se modelan tiempo ni fiscalidad.
- **Compra por encima de 2 500 €**: SKIP con `protection_unavailable`, nunca una
  excepción hacia fuera del analizador.
- **Plataformas del usuario (3-0)**: PS3, PS4, PS5, Xbox 360, Xbox One, Xbox
  Series X|S, Nintendo Switch y **Nintendo Switch 2** (plataforma nueva). Estado
  actual: las 8 existen en `Platform` y en el emparejador de plataformas, pero
  el catálogo solo tiene 7 ficheros (falta Switch 2) y PS4 solo 50 títulos.
- **Lista de juegos que crece sola con IGDB (3-0)**: el catálogo no se mantiene
  a mano; los juegos no reconocidos se identifican con IGDB (proveedor que ya
  existe, opcional y apagado por defecto) y pasan a la lista. Diseño pendiente
  (bloque 3 / 8): cuándo se consulta, cómo se confirma y cómo se guarda.

- **Precio típico (3P-2)**: regla del revendedor ("vendo 1 €, como mucho 2, por
  debajo del precio al que está la mayoría"): el precio de referencia es la moda
  con tolerancia (parámetros fijos 0,50 / 5 % / 0,50 € / 3, no se ajustan a los
  datos) y la rebaja de venta rápida (0,50 en los ejemplos) se aplica después.
  Aprobado: IQR tras el paso 1, ventana cerrada, ROUND_HALF_UP y formato
  "0.50 EUR" en la cabecera. Estrategia elegida por el usuario:
  "cheapest_supported" (el grupo claro más barato).
- **Calibración con verdad etiquetada (3P-2)**: el estimador se calibra sobre los
  anuncios VÁLIDOS del fixture; el filtro se mide aparte con recall. Silencio
  sobre la caja = completo; ediciones con nombre, región japonesa y formato
  ambiguo ("formato tarjeta", "cartucho de juego") = dudoso (excluidos).

## 6. Recorrido de un anuncio de lote
1. `src/presentation/cli/main.py` `main()` → `composition.py`
   `build_operational_runtime()` → `runtime.search_orchestrator.execute(plan)`
   (`main.py:192`).
2. `application/use_cases/default_search_orchestrator.py`
   `DefaultSearchOrchestrator.execute()` (`:114`) →
   `candidate_search.search_candidates(query)` (`:150`):
   `WallapopCandidateSearchAdapter` sobre `WallapopPlaywrightClient`
   (`infrastructure/marketplaces/wallapop/playwright_client.py`).
3. `game_detector.detect_games()` (`:252`): `FuzzyGameDetector`
   (`infrastructure/detectors/fuzzy_game_detector.py`).
4. `candidate_eligibility_policy.classify()` (`:282`):
   `RuleBasedCandidateEligibilityPolicy.classify()`
   (`infrastructure/classifiers/rule_based_candidate_eligibility_policy.py:235`),
   que llama a `assess_sale_terms()` (`:325`; `domain/entities/sale_terms.py:224`,
   léxico en `sale_text_lexicon.py`) y devuelve `CandidateClassification`.
5. Si es `ELIGIBLE_LOT` (`:388`) → `lot_opportunity_scanner.scan_detected_lot()`
   (`:581`): `DefaultLotOpportunityScanner.scan_detected_lot()`
   (`default_lot_opportunity_scanner.py:111`). Vuelve a evaluar los términos
   (`:129`) y solo valora si `resolved or only_unknown_extras_pending` (`:132`).
   Por juego: `WallapopPriceCollector.collect_comparables()` (`:259`),
   `statistics.calculate()` (`:307`), outliers y recálculo (`:320`).
6. `lot_analyzer.analyze()` (`:179`): `DefaultLotOpportunityAnalyzer.analyze()`
   (`infrastructure/analyzers/default_lot_opportunity_analyzer.py:91`): términos
   (`:118`), `ResaleEconomicPolicy.calculate()` (`:123`,
   `domain/entities/resale_economics.py`), reglas de decisión, tope MAYBE
   (`:155-169`) y puntuación (`:172`).
7. Resultado: `LotOpportunity` (`domain/entities/lot_opportunity.py`; constante
   del tope `:40`, invariante en `__setattr__` `:86` y `__post_init__` `:122`)
   dentro de `LotScanResult` → `SearchOrchestrationResult`.
8. Informes: `render_terminal_report()` (`terminal_report.py:491`) y
   `build_json_report()` / `write_json_report()` (`json_report.py:336/499`),
   llamados desde `main.py:195/204`.

## 7. Entorno y trampas
- pytest, sin cobertura ni caché:
  `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe -m pytest -o addopts="" --strict-markers --strict-config -p no:cacheprovider -m "not live" <tests>`.
  La suite completa tarda 3-10 min.
- El `.venv` tiene instalación editable que apunta al repo principal. En
  worktrees: `PYTHONPATH=<worktree>\src` y verificar el origen del import.
- Finales de línea: resuelto en 1D con `.gitattributes` (`text=auto eol=lf`).
  Todo checkout sale en LF con cualquier `core.autocrlf`; los worktrees y clones
  se crean con `git worktree add` / `git clone` normales.
- Comandos git de solo lectura con `GIT_OPTIONAL_LOCKS=0`.
- `mypy src` (strict): 0. `ruff check src tests`: baseline de 7 `UP017` en
  `test_default_outlier_removal.py:64`,
  `test_default_price_dataset_builder.py:406/408/411` y
  `test_default_price_statistics.py:63/81/100`. Nunca `ruff format` global.
- Commits solo si se piden, con `git commit -F <fichero>` y comillas rectas.
  Las comillas tipográficas ya generaron basura (`timated_price`, `covery)…`).
- Telemetría de superpowers desactivada (`SUPERPOWERS_DISABLE_TELEMETRY=1`).
- No crear `.superpowers/` (hoy no existe; está en `.gitignore`).
- Las herramientas Edit/Write pueden convertir `\uXXXX` en caracteres invisibles
  literales: en scripts, construir la barra con `chr(92)` y escanear el fuente.

## 8. Deuda aplazada
Ninguno de estos puntos produce un BUY falso salvo que se indique.
- Falsos negativos de comparables que quedan tras 3A-2 (fuera de su alcance,
  solo bajan el recall):
  - "Incluye el modo Funky" (ruta "incluye X" fuera de lote): 13 (DKC).
  - "Más juegos en mi perfil" / "50 unidades disponible" (cantidades fuera de
    lista): 4 (`smo032`, `smm039`, `acm022`, `acm024`).
  - "Open&Play" como referencia contextual: 2 (`dkc021`, `dkc027`).
  - "que incluye:" sin lista resuelta: 1 (`smo003`).
  - Multiplataforma: 1 (`smm015`, bloque 3C).
  - Emojis como separador de frase: `g004`.
  - Residuos de título: "Switc", "#A4173", "Switch 1".
  - "mapa físico original en el interior": `g029`.
  - El precio típico sobre los aceptados de SMO (28,50 frente a 27) y SMM
    (18,00 frente a 20) incluye dudosos.
- 3A-2 (revisión, menor): `CONDITION_RISK` se aplica ahora a los comparables,
  así que "no le falta nada" rechazaría uno válido (solo recall; ninguno en
  los datos etiquetados). El benchmark de R1 llama a métodos privados de la
  política (`_has_unsupported_variant`, `_included_games`).
- 3A-1 (menores, ninguno abre un lote):
  - Una cabecera con conteo acepta números sueltos extra sin validarlos
    ("Lote de 2 juegos 7").
  - La regla de la inicial une frases tras una letra suelta legítima
    ("Pokémon Y. Mando" da un solo fragmento identity_conflict).
- 3P-2, precio típico (deuda, sin implementar):
  - La confianza no se penaliza cuando el apoyo del grupo es bajo (p. ej. SMO
    con apoyo 3, 27,00 frente a la lectura 29,99–30), ni cuando
    `typical_price_supported = False`; tampoco se muestra por oportunidad.
  - `window_min_eur` se aplica en la moneda del dataset aunque se llame EUR.
- Revisión 3P-1, no aplicado:
  - Con persistencia, `SqliteGameRegistry.names_for` abre una conexión por
    llamada (una por comparable y por candidato). Coste de velocidad (bloque 6).
  - `RuleBasedComparableFilter` y `VerifiedMetadataResolver` usan el catálogo
    empaquetado si no se les inyecta `game_names`; la composición sí lo inyecta,
    pero ningún test comprueba que todos reciban el mismo registro.
  - Previo: la búsqueda de palabras de lote u otro producto del filtro solo
    quita el nombre canónico y el texto detectado, no los alias.
- Prefijos "red" o "god" en exclusiones: una palabra inicial común marca
  exclusión ("Busco funda red" en un lote con RDR2). Origen: code-review 1B-1.
- "No le falta nada" bloquea porque contiene "falta". Origen: 1B-1.
- Conteos comparados con unidades y no con títulos. Origen: code-review 1B-1.
- Doble fuente de verdad `content_resolved` / `fragments` en `SaleTerms`, sin
  unificar. Origen: 1B-2.
- `dataclasses.replace` sobre `SaleTerms` pierde `quantity_evidence_resolved`
  (se reconstruye desde `content_resolved` ya forzado). Solo más restrictivo.
  Origen: code-review 1B-2.
- "Envío a <palabra>" toma una palabra como lugar ("Envío a Bloodborne" →
  ruido): puede esconder valor, nunca añadirlo. Origen: code-review 1B-2.
- Los lotes con tope conservan la puntuación sin tope y pueden subir en el
  ranking. Origen: code-review 1B-2, aplazado en 1B-3.
- Terminal: restos visibles e inertes de secuencias de escape ("[2J"); corte por
  puntos de código y no por ancho de columna. Origen: 1B-3.
- Regla de lote incompleto (un juego sin comparables) sin cambiar: debería poder
  dar MAYBE con valoración parcial. Origen: auditoría.
- Un solo título conocido + extras sigue AMBIGUOUS. Origen: 1B-2 (fuera de
  alcance).
- B11–B14 de `CORRECTION_PLAN.md`, pendientes: B11 arranque, cierre y
  correlación de respuestas de Playwright; B12 carga, caché compartida y
  resultados parciales; B13 compatibilidad técnica (estadística con una
  observación, fechas con zona, `overwrite=false` concurrente); B14 ejemplos,
  distribución y documentación. Origen: `CORRECTION_PLAN.md`, auditoría.
- Código muerto (auditoría; `timated_price` se borró en 1C y el fichero
  `covery)…` se fue con el stash):
  `src/infrastructure/marketplaces/wallapop/client.py` (cliente httpx legado, 403); paquetes vacíos `src/shared/`,
  `src/infrastructure/repositories/`, `src/infrastructure/detectors/resources/`.
- 2B, code-review (nits): `calculate_without_protection` marca siempre
  `protection_available=False` aunque no aplique tarifa (solo lo llaman los
  analizadores tras `ProtectionUnavailableError`); el respaldo try/except está
  duplicado en los dos analizadores.
- 2C, code-review (nit): la suma de la línea "Purchase" (`purchase_total`)
  suma cuatro campos con nombre; si el dominio añade otro componente al coste
  de compra, habría que añadirlo también allí (un test la compara hoy con
  `total_acquisition_cost`).

### Hallazgos de R1 (2026-12-05, 109 anuncios reales de "lote juegos ...")
Ordenados por impacto (nº de anuncios afectados; un anuncio puede tener varios):
1. **Cabeceras de plantilla leídas como contenido desconocido** (63 anuncios,
   54 AMBIGUOUS): el título repetido en la descripción y frases como
   "Conjunto de cinco videojuegos para la consola PlayStation 4." o
   "Lote de 5 juegos para PS4" acaban como `UNKNOWN_EXTRA`. Además, 24
   fragmentos de logística/precio ("envío rápido", "precio fijo", "envíos cada
   día...") también se leen como extras.
2. **Huecos del catálogo** (55 anuncios con viñetas de juegos no reconocidos,
   50 AMBIGUOUS; 18 IGNORED como `no_included_game` aunque listan juegos): los
   más repetidos no existen en PS4 (FIFA 16-21, Rayman Legends, Crash Bandicoot
   N. Sane Trilogy, Mafia III, CoD Black Ops 4, Watch Dogs, LEGO Jurassic World,
   Crash Team Racing). PS4 solo tiene 50 títulos.
3. **`ambiguous_multiplatform`** (21 anuncios): lotes PS4 + PS5 y juegos PS4
   detectados como su versión PS5 (p. ej. "Resident Evil Village / PS5" en un
   lote de PS4).
4. **`unsupported_edition` sobre el lote entero** (20 anuncios): una sola
   mención basta para descartar todo: "sin caja/manual/carátula/disco" (8),
   "DLCs" (6), "deluxe/edición coleccionista/steelbook" (6). Los 7 anuncios con
   "sin caja"/"solo disco" quedaron AMBIGUOUS (decisión pendiente del bloque 3).
5. **Títulos partidos y alias en español**: "Crash Bandicoot N" / "Sane
   Trilogy", "New Super Mario Bros. U" / "U Deluxe" (el punto parte la frase);
   "Uncharted 4: El desenlace del ladrón" y "God of War (PlayStation Hits)" dan
   `IDENTITY_CONFLICT` (26 fragmentos).
- Además: la búsqueda de descubrimiento (categoría + plataforma) solo trae
  hardware; GTA V PS4 se quedó sin comparables tras el filtro; varios juegos
  tienen pocos comparables (FC 24 PS4: 3, confianza 0,10).

### Diagnóstico 3-0: GTA V PS4 sin comparables (40 anuncios reales)
| Regla que descarta | Anuncios | Correctos / falsos negativos |
|---|---|---|
| `candidate_identity.py:53-56` vía `rule_based_comparable_filter.py:91` (`needs_identity_resolution`) | 18 | 1 correcto (solo carátula) / 17 falsos negativos |
| `rule_based_comparable_filter.py:89`, elegibilidad `unsupported_edition` ("Premium Edition", patrón de `rule_based_candidate_eligibility_policy.py:73`) | 14 | 1 correcto (solo caja) / 13 dudosos |
| `rule_based_comparable_filter.py:89`, `unresolved_sale_terms` | 4 | 4 falsos negativos |
| `rule_based_comparable_filter.py:89`, multiplataforma / hardware / formato | 3 | 3 correctos (lote, consola, código) |
| `wallapop_price_collector.py:299` (identidad no detectada) | 1 | 1 correcto (Mafia Trilogy) |
- **Causa raíz principal**: `needs_identity_resolution` quita del título solo la
  coincidencia MÁS LARGA del nombre; el alias del mismo juego entre paréntesis
  ("Grand Theft Auto V (GTA V) - PS4") queda como residuo y se toma por una
  identidad incompleta (16 anuncios). La misma función se usa para candidatos
  individuales (`UNCONFIRMED_IDENTITY`), así que también afecta a esa ruta.
- **Segunda causa**: "Premium Edition" es una edición no soportada global; en
  estos 40 anuncios es lo más común para GTA V PS4 (13).
- **Tercera**: "Incluye el mapa / el disco / el folleto" se lee como contenido
  desconocido (`UNKNOWN_EXTRA`), igual que el hallazgo 1 de R1.
- **Arreglo propuesto** (el punto 1 se aplicó en 3P-1): (1) en `partial()` quitar todas las
  coincidencias de todos los nombres y alias de la MISMA identidad (no solo la
  más larga) antes de medir el residuo; riesgo: un alias corto que sea prefijo
  de otro juego; tests: los títulos reales de este diagnóstico con alias
  (aceptados), y "GTA V (GTA IV)", "GTA V Online", "GTA V Premium" y secuelas
  (rechazados). (2) Ediciones por identidad en el catálogo en vez de una lista
  global (decisión del usuario para "Premium Edition"). (3) Contenido estándar
  ("mapa", "folleto", "disco del juego") como ruido en el léxico, dentro del
  bloque 3.

## 9. Plan de bloques
1C limpieza y commits (hecho) → 1D finales de línea (hecho) → 2 costes reales → 3 extractor tolerante y lote
incompleto → 4 analizar URL → 5 búsqueda de lotes → 6 velocidad → 7 precio
realista → 8 desconocidos / IA.

**Bloque 2 hecho, commiteado y subido** (2A, 2B y 2C). **R1 hecho** (prueba
real, solo observación).
**3-0 hecho** (diagnóstico de GTA V y dataset real con benchmark).
**3P-1 hecho** (residuo de alias; GTA V 0 → 15 comparables).
**3P-2 hecho** (precio típico, "cheapest_supported" y rebaja 0,50 en los ejemplos).
**3-commit hecho**: R1, 3-0, 3P-1 y 3P-2 commiteados y subidos, con el
mini-arreglo de `group_selection` obligatorio.
**3A-1 hecho** (léxico de lotes; ninguna disposición de R1 cambia, 29
fragmentos unknown_extra menos).
**3A-2 hecho** (filtro de comparables: recall r3p2 0,6435 → 0,7826, precisión
0,9737 → 1,0; GTA V en el benchmark con etiquetas de verdad; métrica de
bloqueantes por anuncio en R1).
**3A-commit hecho**: 3A-1 y 3A-2 commiteados juntos (`2702067`) y subidos.
**Siguiente: 3B-0: diagnóstico y diseño del catálogo que crece con IGDB.** La
métrica de bloqueantes lo respalda: "juego no reconocido" aparece en 70 de los
76 AMBIGUOUS de R1 y es la única categoría de 8 de ellos.

## 10. Correcciones al documento de contexto antiguo
- **El clasificador con IA nunca existió.** Sin rastro de `anthropic`, LLM ni
  clasificador con IA en commits, reflog, stash ni blobs inalcanzables (1A). Su
  único rastro es el fichero basura `covery)… add unknown-candidate recorder and
  AI classifier…` del stash (eliminado en 1C; exportado en
  `wall-backups\pre-1C\stash\`): un `git commit -m` con comillas tipográficas que la
  shell convirtió en redirección a fichero. El clasificador real es por reglas y
  está conectado.
- **No hay "P5"** ni "radar": el repo usa el plan B01–B14 de `CORRECTION_PLAN.md`
  (B01–B10 hechos, B11–B14 pendientes).
- **No hay comando `catalog-discovery`**: solo `scan` (con
  `strategy = "discovery"`). Lo que sí existe es el registrador SQLite
  `SqliteCatalogDiscoveryRecorder`, pero la CLI le pasa
  `NullCatalogDiscoveryRecorder` al orquestador.
- **HEAD real: `b4cb6c5`**, no otro.
