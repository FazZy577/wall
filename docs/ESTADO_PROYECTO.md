# Estado del proyecto wallapop-arbitrage

Última actualización: 2026-12-05, tras commitear y subir el bloque 2 (2A, 2B y 2C).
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
  optimista.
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
Verificado con `git` el 2026-12-05, tras el commit del bloque 2.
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
  | (este) | docs: update project state after block 2 | 3 384 |
  - Ningún fichero lo tocaron dos sub-bloques del bloque 2: cada uno va entero
    en el commit de su tema. Copias `pre-2A`, `pre-2B`, `pre-2C` y `pre-2commit`.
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

## 9. Plan de bloques
1C limpieza y commits (hecho) → 1D finales de línea (hecho) → 2 costes reales → 3 extractor tolerante y lote
incompleto → 4 analizar URL → 5 búsqueda de lotes → 6 velocidad → 7 precio
realista → 8 desconocidos / IA.

**Bloque 2 hecho, commiteado y subido** (2A, 2B y 2C).
**Siguiente: prueba real con Wallapop (sub-bloque R1)**; después, el bloque 3.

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
