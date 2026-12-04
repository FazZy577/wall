# Estado del proyecto wallapop-arbitrage

Última actualización: 2026-12-04, tras el sub-bloque H2 (traspaso de sesión).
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
- El envío y la comisión real de Wallapop **aún NO se modelan**: llegan en el
  bloque 2 (costes reales).

### Limitaciones actuales
- Precio de mercado = mediana de los precios **PEDIDOS** en anuncios
  comparables (`DefaultMarketPriceEstimator`), no de precios de venta: es
  optimista.
- Comisión plana configurable (`selling_fee_rate`, 0.10 en
  `config.example.toml`), no la tarifa real.
- Envíos no modelados (ni coste ni quién lo paga).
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
Verificado con `git` el 2026-12-04.
- Rama `feat/multiplatform-support`, HEAD `b4cb6c5`
  (*feat(discovery): add open discovery and persistent game identity*), igual
  que `origin/feat/multiplatform-support`. Índice vacío.
- **Nada de lo hecho desde la auditoría está commiteado.** Sin commitear,
  agrupado por origen (atribución comprobada comparando contra las copias
  pre-1B1/pre-1B2/pre-1B3/pre-1B3b):
  - **Anterior a esta serie de sesiones** (trabajo C2.1–C4.1 de chats previos,
    ya presente en la auditoría): modificados `search_orchestrator.py`
    (interfaz), `default_search_orchestrator.py`, `rule_based_comparable_filter.py`,
    `metadata/resolver.py`, `default_price_statistics.py`, `composition.py`,
    `test_cli_entrypoint.py`, `test_application_architecture.py`,
    `test_default_price_statistics.py`, `test_default_search_orchestrator.py`,
    `test_search_orchestrator_contracts.py`, y primeras versiones de
    `sale_terms.py`, `candidate_classification.py`,
    `rule_based_candidate_eligibility_policy.py`, `lot_opportunity_scanner.py`,
    `default_lot_opportunity_scanner.py`, `test_candidate_classification.py`,
    `test_default_lot_opportunity_scanner.py`. Sin seguimiento:
    `CORRECTION_PLAN.md`, `src/infrastructure/matching/candidate_identity.py`,
    `tests/integration/test_candidate_complete_identity.py`,
    `test_candidate_digital_format.py`, `test_comparable_complete_identity.py`,
    `test_comparable_format_coherence.py`, `test_lot_unresolved_content.py`.
  - **Auditoría**: `docs/audit/AUDITORIA_2026-12-03.md`.
  - **1B-1**: `sale_terms.py`; nuevos `sale_text_lexicon.py` y
    `tests/unit/test_sale_terms_fragment_kinds.py`.
  - **0 / 0b**: `.claude/` (settings.json, skills) y `CLAUDE.md`.
  - **1B-2**: `sale_terms.py`, `sale_text_lexicon.py`,
    `candidate_classification.py`, `lot_opportunity.py`,
    `rule_based_candidate_eligibility_policy.py`,
    `default_lot_opportunity_analyzer.py`, `lot_opportunity_scanner.py`,
    `default_lot_opportunity_scanner.py`; tests `test_lot_unresolved_content.py`,
    `test_sale_terms_pipeline.py`, `test_search_orchestrator_pipeline.py`,
    `test_candidate_classification.py`, `test_default_lot_opportunity_scanner.py`,
    `test_sale_terms_fragment_kinds.py`; nuevos `test_lot_unknown_extras.py` y
    `test_sale_noise_lexicon_audit.py`.
  - **1B-3**: `terminal_report.py`, `json_report.py`; nuevos
    `tests/unit/test_cli_report_unknown_extras.py` y este documento.
  - **1B-3b**: `json_report.py`; nuevo
    `tests/unit/test_json_report_invisible_escape.py`.
  - **H2**: `CLAUDE.md`, `.claude/skills/wallapop/SKILL.md` y este documento.
- **Stash** `stash@{0}` ("backup before splitting accumulated local changes",
  2026-10-10): base `26bfdbb`. Sus cambios + sus ficheros sin seguimiento
  (`^3`) equivalen al contenido de `b4cb6c5` (blobs comprobados), más dos
  ficheros que no están en HEAD: `CORRECTION_PLAN.md` y un fichero basura
  `covery)… add unknown-candidate recorder and AI classifier…`. No contiene
  nada del trabajo actual. No se toca.
- **Copias de seguridad** fuera del repo, en `C:\Users\Vlad5\wall-backups\`.
  Cada una tiene `<nombre>.patch` (`git diff HEAD --binary`), `untracked/`
  (ficheros sin seguimiento), `tree_raw/` (copia del árbol de trabajo) y
  `SHA256SUMS` (comprobado hoy: OK en las cuatro). Restauración verificada al
  crearlas.
  - `pre-1B1` (287 ficheros, además `modified_raw/`): estado tras la auditoría y
    1A, antes de tocar código.
  - `pre-1B2` (415): tras 1B-1, 0 y 0b.
  - `pre-1B3` (419): tras 1B-2.
  - `pre-1B3b` (423): tras 1B-3.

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
- `core.autocrlf=true` y el repo mezcla LF y CRLF: worktrees con
  `git -c core.autocrlf=false worktree add`; compara contenido ignorando CR. No
  hay `.gitattributes`.
- Comandos git de solo lectura con `GIT_OPTIONAL_LOCKS=0`.
- `mypy src` (strict): 0. `ruff check src tests`: baseline de 7 `UP017` en
  `test_default_outlier_removal.py:64`,
  `test_default_price_dataset_builder.py:406/408/411` y
  `test_default_price_statistics.py:63/81/100`. Nunca `ruff format` global.
- Commits solo si se piden, con `git commit -F <fichero>` y comillas rectas.
  Las comillas tipográficas ya generaron basura (`timated_price`, `covery)…`).
- Telemetría de superpowers desactivada (`SUPERPOWERS_DISABLE_TELEMETRY=1`).
- No crear `.superpowers/` (hoy no existe).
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
- Basura y código muerto (auditoría): `timated_price` en la raíz, versionado
  desde `c7a5d6d` (salida de `grep` con colores); el fichero `covery)…` (solo en
  el stash); `src/infrastructure/marketplaces/wallapop/client.py` (cliente httpx
  legado, 403); paquetes vacíos `src/shared/`, `src/domain/value_objects/`,
  `src/infrastructure/repositories/`, `src/infrastructure/detectors/resources/`.
- Falta `.gitattributes` (LF/CRLF mezclados) y `.superpowers/` no está en
  `.gitignore`. Origen: sub-bloque 0 / entorno.

## 9. Plan de bloques
1C limpieza y commits → 2 costes reales → 3 extractor tolerante y lote
incompleto → 4 analizar URL → 5 búsqueda de lotes → 6 velocidad → 7 precio
realista → 8 desconocidos / IA.

**Siguiente: 1C.**

## 10. Correcciones al documento de contexto antiguo
- **El clasificador con IA nunca existió.** Sin rastro de `anthropic`, LLM ni
  clasificador con IA en commits, reflog, stash ni blobs inalcanzables (1A). Su
  único rastro es el fichero basura `covery)… add unknown-candidate recorder and
  AI classifier…` del stash: un `git commit -m` con comillas tipográficas que la
  shell convirtió en redirección a fichero. El clasificador real es por reglas y
  está conectado.
- **No hay "P5"** ni "radar": el repo usa el plan B01–B14 de `CORRECTION_PLAN.md`
  (B01–B10 hechos, B11–B14 pendientes).
- **No hay comando `catalog-discovery`**: solo `scan` (con
  `strategy = "discovery"`). Lo que sí existe es el registrador SQLite
  `SqliteCatalogDiscoveryRecorder`, pero la CLI le pasa
  `NullCatalogDiscoveryRecorder` al orquestador.
- **HEAD real: `b4cb6c5`**, no otro.
