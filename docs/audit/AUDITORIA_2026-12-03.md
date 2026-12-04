# Auditoría del repositorio `wallapop-arbitrage` — 2026-12-03

Auditoría de solo lectura. Rutas relativas a la raíz del repo. Las líneas citadas
corresponden al árbol de trabajo actual (incluidos los cambios sin commitear).
Las pruebas "offline" marcadas como **[sonda]** se ejecutaron con scripts propios
fuera del repo (en el directorio temporal), usando el código real, sin red.

---

## A. Estado git

| Dato | Valor real |
|---|---|
| Rama actual | `feat/multiplatform-support` |
| Último commit (HEAD) | `b4cb6c5` — *feat(discovery): add open discovery and persistent game identity* (2026-10-11) |
| ¿Coincide con `26bfdbb`? | **NO.** `26bfdbb` (*feat(catalog): complete multi-platform game data (P4.6)*, 2026-08-18) es el **penúltimo** commit. Encima está `b4cb6c5`, que añade 100 ficheros (+14 010 / −2 505): descubrimiento abierto, SQLite, identidad persistente, IGDB. |
| Remoto | `origin/feat/multiplatform-support` = `b4cb6c5` (la rama está subida, sin commits locales pendientes de push). |
| Ramas | `main`, `feat/multiplatform-support` (+ sus remotas `origin/main`, `origin/feat/multiplatform-support`). |
| Diferencia con `main` | La rama va **10 commits por delante** y **0 por detrás**. `git diff --stat main...HEAD`: 121 ficheros, +24 796 / −1 583. |
| Cambios sin commitear | 18 ficheros modificados (+270 / −68): 11 de `src/` y 7 de `tests/` (lista en `git status`). 7 sin seguimiento: `CORRECTION_PLAN.md`, `src/infrastructure/matching/candidate_identity.py` y 5 tests de integración (`test_candidate_complete_identity.py`, `test_candidate_digital_format.py`, `test_comparable_complete_identity.py`, `test_comparable_format_coherence.py`, `test_lot_unresolved_content.py`). |
| Stash | `stash@{0}`: "backup before splitting accumulated local changes". |
| Contenido del trabajo sin commitear | Endurece la identidad del candidato (`needs_identity_resolution`, inyectada en `src/presentation/cli/composition.py:221`), añade `content_resolved`/`unresolved_items` al resultado de lotes (`src/application/interfaces/lot_opportunity_scanner.py`), y cambia `assess_sale_terms` (`src/domain/entities/sale_terms.py`) para listar los fragmentos de contenido no resuelto. |

---

## B. Mapa del proyecto

**Python**: `requires-python = ">=3.11"` (`pyproject.toml`). El `.venv` local usa **Python 3.13.1**.
**Gestor**: `uv` (`uv.lock`, `Makefile`).
**Dependencias de runtime** (`pyproject.toml`): `httpx`, `playwright>=1.61`, `pydantic`, `pydantic-settings`, `rapidfuzz`. **Dev**: `pytest`, `pytest-asyncio`, `pytest-cov`, `ruff`, `mypy`, `ipython`. **No hay SDK de Anthropic ni de ningún LLM.**

**Capas** (arquitectura hexagonal; `ARCHITECTURE.md`, `README.md`):

```
src/
  domain/          entidades (Decimal), interfaces, reglas puras
    entities/      candidate_listing, detected_game, game_identity, game_record,
                   lot_opportunity, resale_economics, sale_terms, search_coverage…
    interfaces/    IGameDetector, IPriceCollector, IMarketPriceEstimator…
  application/     casos de uso
    use_cases/     default_search_plan_generator, default_search_orchestrator,
                   default_opportunity_scanner, default_lot_opportunity_scanner
  infrastructure/  adaptadores
    marketplaces/wallapop/  playwright_client.py (activo), client.py (legacy httpx, 403)
    detectors/      fuzzy_game_detector, default_arbitrage_opportunity_detector
    classifiers/    rule_based_candidate_eligibility_policy
    collectors/     wallapop_price_collector
    filters/ statistics/ outliers/ estimators/ analyzers/ rankers/ dataset_builders/
    catalogs/       packaged_game_catalog (JSON), sqlite_game_registry
    discovery/      sqlite_catalog_discovery_recorder
    metadata/       igdb, resolver, scheduled_provider
    matching/       platform_lexical_matcher, game_text, candidate_identity (nuevo)
  presentation/cli/ main, composition, config, config_loader, terminal_report, json_report
catalog/           fuentes del catálogo por plataforma + manifest.json
tools/catalog/     build_catalog.py (genera resources/game_catalog.json)
tests/             unit/ (50 ficheros de test), integration/ (29), e2e/ (1 live)
examples/          19 scripts de ejemplo
```

Vacíos/sin uso: `src/shared/`, `src/domain/value_objects/`, `src/infrastructure/repositories/`, `src/infrastructure/detectors/resources/` solo contienen `__init__.py`.

**Instalación** (`README.md`):

```powershell
py -m uv sync --extra dev
py -m uv run playwright install chromium
```

**Ejecución** (único comando real, `src/presentation/cli/main.py:61-82`):

```powershell
wallapop-arbitrage scan --config config.toml --confirm-live [--verbose]
py -m uv run python -m presentation.cli scan --config config.toml --confirm-live
```

`--confirm-live` es obligatorio (`main.py:73-78`). Configuración de referencia: `config.example.toml` (búsqueda por títulos) y `config.discovery.example.toml` (descubrimiento por categoría).

---

## C. Qué hace HOY el bot, de principio a fin

**Comandos CLI existentes**: solo `scan` (+ `--version`, `--help`). `src/presentation/cli/main.py:59-82`. **No existe `catalog-discovery` ni ningún otro subcomando.**

Flujo de `scan`:

1. **Entrada** — `load_app_config` valida el TOML con Pydantic estricto (`src/presentation/cli/config.py`). Comprueba antes que el JSON de salida se puede escribir (`main.py:189-193`).
2. **Composición** — `build_operational_runtime` (`src/presentation/cli/composition.py:97-227`) monta todo. Si `[persistence].enabled`, usa `SqliteGameRegistry` como catálogo (sembrado desde el JSON si está vacío, líneas 109-116); si no, `PackagedGameCatalog`.
3. **Plan de búsqueda** — `DefaultSearchPlanGenerator` (`src/application/use_cases/default_search_plan_generator.py`):
   - `canonical_only`: una consulta `"<nombre canónico> <plataforma>"` por objetivo del TOML (línea 166-167). Máx. 20 consultas (`config.py:184`).
   - `discovery`: una consulta por palabra de plataforma (o una vacía) en la categoría "Consolas y videojuegos" (`category_id=24200`, `subcategory_ids=24203`, `playwright_client.py` en `_capture_search`) (líneas 93-102).
   - **Ninguna estrategia busca "lote"/"pack".**
4. **Scraping** — `WallapopPlaywrightClient` abre Chromium, navega a `https://es.wallapop.com/app/search?...` y **captura la respuesta JSON** de `api.wallapop.com/api/v3/search/section` (`playwright_client.py:78-80, 236-330`). Consultas **en serie** (`default_search_orchestrator.py:146`).
5. **Deduplicación** de consultas y de anuncios por `listing_id` (`default_search_orchestrator.py:139, 236`).
6. **Detección** — `FuzzyGameDetector.detect_games(título, descripción)` (`default_search_orchestrator.py:252`).
7. **Clasificación** — `RuleBasedCandidateEligibilityPolicy.classify` (`rule_based_candidate_eligibility_policy.py:235-345`) → `IGNORED` (hardware, accesorio, digital, sin juego), `AMBIGUOUS` (multiplataforma, edición no estándar, términos de venta sin resolver, identidad sin confirmar), `ELIGIBLE_INDIVIDUAL` o `ELIGIBLE_LOT`.
8. (Opcional, si `[metadata].enabled`) resolución de desconocidos vía IGDB y re-clasificación (`default_search_orchestrator.py:322-346`).
9. **Persistencia** (si está activada) de observaciones y cobertura de búsqueda en SQLite.
10. **Valoración individual** — `DefaultOpportunityScanner.scan_detected_multiple` (con caché de comparables por ejecución).
11. **Valoración de lotes** — `DefaultLotOpportunityScanner.scan_detected_lot`, **un lote tras otro** (`default_search_orchestrator.py:579`) y **un juego tras otro** dentro del lote (`default_lot_opportunity_scanner.py:154`).
12. Para cada juego: **comparables** (nueva búsqueda en Wallapop `"<nombre> <plataforma>"`) → filtro → dataset → estadística → IQR → mediana → confianza (ver E).
13. **Decisión BUY/MAYBE/SKIP** (ver E).
14. **Salida** — informe de terminal (`terminal_report.py`) y/o JSON schema v2 (`json_report.py`). Códigos de salida 0/1/2/3/4/5/6/7/8/70/130 (`main.py`).

---

## D. LOTES (prioridad máxima)

### Resumen

| Paso | Estado | Evidencia |
|---|---|---|
| (1) Buscar anuncios de lotes | **PARCIAL** | No hay búsqueda dirigida a lotes. Los lotes solo entran si aparecen por casualidad en una búsqueda de título o de categoría. |
| (2) Extraer juegos + plataforma | **PARCIAL (muy restrictivo)** | Funciona solo con lotes "limpios": todos los juegos en el catálogo, una sola plataforma, sin texto libre adicional. |
| (3) Buscar cada juego por separado | **EXISTE** | `default_lot_opportunity_scanner.py:154-160, 256`. En serie y sin caché compartida. |
| (4) Fórmula de rentabilidad del lote | **EXISTE (con lagunas)** | `default_lot_opportunity_analyzer.py:118-169`, `resale_economics.py:138-192`. Envío no modelado aparte; comisión plana; umbrales de lote parcialmente fijos en código. |
| (5) Resultado en segundos | **NO** | Navegador real, búsquedas secuenciales (1 por juego), sin paralelismo; no hay modo "analiza este anuncio/URL". Tiempo no medido. |

### Detalle

**¿Concepto de "lote" en el dominio?** Sí.
- `src/domain/entities/lot_opportunity.py` (`LotOpportunity`, `LotReasonCode`).
- `src/domain/entities/sale_terms.py` (`SaleTerms`: cantidades por juego, `PriceBasis` TOTAL/PER_UNIT/UNRESOLVED, `unresolved_items`).
- `CandidateDisposition.ELIGIBLE_LOT` (`src/domain/entities/candidate_classification.py`).
- Documentos: `LOT_DOMAIN_MODEL.md`, `LOT_OPPORTUNITY_SCANNER.md`.

**(1) Búsqueda de lotes.** `default_search_plan_generator.py:93-107` (descubrimiento) y `:162-175` (canónica) no generan consultas con "lote", "pack" o "juegos". **NO ENCONTRADO** ningún modo de búsqueda específico de lotes.

**(2) Extractor de varios juegos.** Existe por reglas, no por IA:
- `FuzzyGameDetector` detecta coincidencias exactas por nombre canónico o alias del catálogo y, como respaldo, *fuzzy* (`fuzzy_game_detector.py:83-195, 356-381`).
- `RuleBasedCandidateEligibilityPolicy._included_games` decide qué juegos están "incluidos" (`rule_based_candidate_eligibility_policy.py:411-468`).
- `assess_sale_terms` extrae cantidades ("x2", "2 copias") y exige precio total (`sale_terms.py:91-262`).

**[sonda] Resultados con anuncios de ejemplo (código real, sin red):**

| Anuncio (título / descripción / precio) | Resultado |
|---|---|
| "Lote juegos PS4" / "Lote de 3 juegos: GTA V, Red Dead Redemption 2 y The Last of Us Part II" / 30 € | `eligible_lot`, 3 juegos, cantidades (1,1,1) ✅ |
| Igual pero un juego por línea | `eligible_lot` ✅ |
| Dos juegos por línea + "Todos funcionan perfectamente. Entrega en mano en Madrid" | **`ambiguous` / `unresolved_sale_terms`** — las dos frases de cortesía se marcan como "contenido no resuelto" y **el lote no se valora** ❌ |
| "Lote 5 juegos PS4" / "GTA V, Red Dead Redemption 2, FIFA 19, Uncharted 4 y otros" | **`ambiguous`** (FIFA 19 no está en el catálogo + "y otros") ❌ |
| Lote con precio 0 € | `ambiguous` (precio sin resolver) ✅ seguro |
| "GTA V + GTA V + Red Dead Redemption 2" | `eligible_lot` con cantidades **(1,1)** — la copia repetida no se cuenta (infravalora, no produce BUY falso) |
| "PS4: GTA V. PS5: Spider-Man 2" | `ambiguous_multiplatform` ❌ |

Conclusión: el extractor es **seguro pero muy estricto**. En anuncios reales de lotes (texto libre, juegos fuera del catálogo, "y más", mezcla de plataformas) lo previsible es que la mayoría acaben en `AMBIGUOUS` y **no se valoren**.

**(3) Búsqueda individual de cada juego.** Sí: `_value_game` → `price_collector.collect_comparables(game, …)` (`default_lot_opportunity_scanner.py:226-354`, llamada en `:256`). La consulta es `"<nombre canónico> <plataforma>"` (`wallapop_price_collector.py:190-234`). Se excluye el propio anuncio y otras monedas (`:261-275`). **Sin caché entre lotes ni con la valoración individual** (la caché solo existe en `default_opportunity_scanner.py:78-140`; pendiente como B12 en `CORRECTION_PLAN.md`).

**(4) Cálculo agregado.** Sí: `DefaultLotOpportunityAnalyzer.analyze` suma los valores de mercado de cada juego × cantidad y aplica la misma política económica que el individual (`default_lot_opportunity_analyzer.py:119-127`). Ver fórmulas en E.
Hallazgo: si **algún** juego del lote no se puede valorar, la regla "incompleto con beneficio → MAYBE" (`:221-225`) **en la práctica no se alcanza**: el analizador vuelve a evaluar los términos solo con los juegos valorados, el nombre del juego no valorado queda como "no resuelto" y el resultado se fuerza a `SKIP / UNRESOLVED_SALE_TERMS` (`:114, 147-149`). **[sonda]** confirmado con "GTA V + RDR2" valorando solo RDR2 → `content_resolved=False`.

**(5) Velocidad.** Cada lote de N juegos = N cargas de página de Wallapop en Chromium, una tras otra, cada una con `timeout_ms` (30 s por defecto) y sin reintentos. No hay comando para analizar un anuncio concreto. **No medido** (no se lanzaron búsquedas reales).

---

## E. FÓRMULAS

Todas con `Decimal` salvo confianza y puntuaciones (`float`).

### E.1 Precio de mercado de un juego
Ruta: comparables → `DefaultPriceDatasetBuilder` → `DefaultPriceStatistics` → `DefaultOutlierRemoval` → estadística de nuevo → `DefaultMarketPriceEstimator`.

- Comparables: anuncios **en venta** (precio pedido, no precio de venta real) de la búsqueda `"<juego> <plataforma>"`, que pasan el filtro `RuleBasedComparableFilter` (`rule_based_comparable_filter.py:40-121`): misma identidad exacta, mención de la plataforma, precio > 0, anuncio individual (no lote, no accesorio), coincidencia no *fuzzy*.
- Se piden hasta 100 resultados (`wallapop_price_collector.py:127`), limitados en la práctica por `max_pages` (1 por defecto, máx. 3; `config.py:63, 73-77`).
- Precios ≤ 0 descartados (`default_price_dataset_builder.py:196`).
- **Precio de mercado = mediana** de los precios tras quitar outliers (`default_market_price_estimator.py:86`).

### E.2 Valores atípicos (IQR de Tukey)
`src/infrastructure/outliers/default_outlier_removal.py`
- Si n < 4 → no se quita nada (`:60`). Si IQR = 0 → no se quita nada (`:68`).
- `límite_inferior = Q1 − 1,5·IQR`, `límite_superior = Q3 + 1,5·IQR` (`:76-77`); multiplicador 1,5 por defecto en el constructor (`:32`), **no configurable desde el TOML**.
- Cuartiles: `statistics.quantiles(n=100)` (interpolación de Python) (`default_price_statistics.py:92-107`).

### E.3 Confianza
`default_market_price_estimator.py`
- `factor_muestra = min(n / 20, 1)` (`:158`)
- `CV = desviación típica / media`; `factor_dispersión = max(0, 1 − CV)` (`:187-188`)
- `confianza = round(factor_muestra × factor_dispersión, 2)` (`:215`)
- Niveles: ≥0,90 muy alta, ≥0,75 alta, ≥0,50 media, ≥0,30 baja (`:43-46`). Constantes de clase, **no configurables**.
- Consecuencia: con menos de 10 comparables la confianza nunca llega a 0,50 → SKIP individual.

### E.4 Economía de reventa (común a individual y lote)
`src/domain/entities/resale_economics.py:138-192` — `ResaleEconomicPolicy.calculate(precios_ref[], precio_compra)`:

```
precio_esperado_i       = max(0, precio_ref_i − descuento_venta_rápida_por_artículo)
valor_ref_mercado       = Σ precio_ref_i
ingreso_esperado        = Σ precio_esperado_i
comisiones_venta        = ingreso_esperado × selling_fee_rate
costes_fijos_venta      = nº_artículos × fixed_selling_cost_per_item
colchón_seguridad       = ingreso_esperado × safety_buffer_rate
coste_total_compra      = precio_compra + acquisition_overhead
ingreso_neto_esperado   = ingreso_esperado − comisiones − costes_fijos − colchón
beneficio_neto          = ingreso_neto_esperado − coste_total_compra
punto_equilibrio        = (coste_total_compra + costes_fijos) / (1 − fee_rate − buffer_rate)
margen_neto_%           = beneficio_neto / ingreso_esperado × 100     (:48-52)
ROI_%                   = beneficio_neto / coste_total_compra × 100   (:54-58)
```

Constantes (todas configurables en `[economics]` del TOML; valores de `config.example.toml`):

| Parámetro | Ejemplo | Significado |
|---|---|---|
| `selling_fee_rate` | 0,10 | comisión **plana** sobre el ingreso |
| `safety_buffer_rate` | 0,05 | colchón de riesgo |
| `quick_sale_discount_per_item` | 1,50 € | rebaja para vender rápido |
| `fixed_selling_cost_per_item` | 0,75 € | coste fijo por artículo vendido |
| `acquisition_overhead` | 2,00 € | coste fijo por compra (p. ej. envío de entrada) |
| `individual_min_net_profit` | 10 € | mínimo BUY individual |
| `lot_min_net_profit` | 15 € | mínimo BUY lote |
| `individual_min_net_profit_margin_percent` | 25 % | margen mínimo BUY individual |
| `individual_min_confidence_score` | 0,50 | confianza mínima individual |

**¿Se modela la comisión real de Wallapop?** **NO.** Solo hay un porcentaje plano configurable; no hay tabla de tarifas de Wallapop, ni distinción venta en mano/envío, ni comisión de protección al comprador. **Envíos: NO modelados explícitamente** (búsqueda de `shipping|envío` en `src/`: solo aparecen como palabras a ignorar en texto). Solo pueden aproximarse metiéndolos en `acquisition_overhead` o `fixed_selling_cost_per_item`.

**[sonda] Ejemplo** (constantes del ejemplo, lote 30 € con 3 juegos de 20 + 25 + 15 €): valor ref 60 €, ingreso esperado 55,50 €, comisiones 5,55 €, fijos 2,25 €, colchón 2,78 €, coste compra 32 €, **beneficio 12,93 €, margen 23,3 %, ROI 40,4 %** → no llega a BUY de lote (15 € / 25 %) → MAYBE.

### E.5 Decisión individual
`src/infrastructure/detectors/default_arbitrage_opportunity_detector.py:165-213` (en orden):
1. precio ≤ 0 → SKIP `INVALID_LISTING_PRICE`
2. confianza < mín. → SKIP `LOW_CONFIDENCE`
3. beneficio ≤ 0 → SKIP `OVERPRICED`
4. beneficio ≥ mín. **y** margen ≥ mín. **y** confianza ≥ mín. → **BUY**
5. resto → MAYBE (`LOW_EXPECTED_PROFIT` o `FAIR_PRICE`)
6. Si los términos de venta no están resueltos o unidades ≠ 1 → forzado a SKIP (`:146-148`); y si el precio no es total → excepción (`:110-111`).

Puntuación 0-100 (`:250-277`): `0,40·min(margen/50·100,100) + 0,30·min(beneficio/20·100,100) + 0,20·confianza·100 + 0,10·min(ROI,100)`, recortada a [0,100]. Pesos y escalas fijos en código.

### E.6 Decisión de lote
`src/infrastructure/analyzers/default_lot_opportunity_analyzer.py:192-248`:
1. 0 juegos → SKIP; 2. precio ≤ 0 → SKIP; 3. 0 valorados → SKIP;
4. incompleto → MAYBE si beneficio > 0, si no SKIP (pero ver hallazgo en D: en la práctica acaba en SKIP);
5. confianza media < **0,50** → SKIP; 6. beneficio < 0 → SKIP; 7. beneficio = 0 → SKIP;
8. beneficio ≥ `lot_min_net_profit` y margen ≥ **25 %** y confianza ≥ 0,50 → **BUY**; 9. resto → MAYBE.
- Confianza del lote = **media aritmética simple** de las confianzas (`:176-186`), no ponderada por valor.
- **Margen mínimo 25 % y confianza 0,50 del lote están fijos en código** (`:31-32`), **no configurables** (a diferencia del individual).
- Puntuación (`:264-294`): `0,35·margen + 0,30·beneficio(0→50 €) + 0,20·confianza + 0,15·completitud`.

### E.7 Ranking
`src/infrastructure/rankers/default_opportunity_ranker.py` (34 líneas) ordena oportunidades individuales.

---

## F. Detección de juegos

- **Exacta**: patrones `(?<!\w)nombre(?!\w)` sobre texto normalizado, por nombre canónico y aliases (`fuzzy_game_detector.py:383-408`). Confianza 1,0, `EXACT_MATCH`.
- **Plataforma**: `PlatformLexicalMatcher` (`src/infrastructure/matching/platform_lexical_matcher.py`) detecta menciones en cada segmento; si una sección tiene una sola plataforma se hereda a la otra (`fuzzy_game_detector.py:420-429`); se ignoran menciones de "compatible con" (`:443-448`).
- **Fuzzy**: `rapidfuzz.fuzz.token_sort_ratio` sobre el texto residual, umbral **80** (`:62-66, 356-381`), solo si el segmento tiene exactamente una plataforma. Los resultados fuzzy **no sirven como comparables** (`rule_based_comparable_filter.py:96-97`) y si no se localizan literalmente dejan el anuncio sin resolver.
- **Catálogo real** (contado en `src/infrastructure/catalogs/resources/game_catalog.json` y `catalog/platforms/*.json`): **847 lanzamientos**, 1 106 aliases.

| Plataforma | Juegos |
|---|---|
| Xbox One | 146 |
| PS5 | 145 |
| PS3 | 141 |
| Xbox 360 | 126 |
| Xbox Series | 120 |
| Nintendo Switch | 119 |
| PS4 | **50** |
| **Total** | **847** |

`CORRECTION_PLAN.md` habla de 553 juegos y 847 lanzamientos (un mismo juego en varias plataformas). El enum `Platform` incluye además PS2, Xbox, GameCube, Wii… (`src/domain/entities/detected_game.py:9-21`) sin datos de catálogo.
- **Lo que no reconoce**: clasificación `IGNORED / NO_INCLUDED_GAME`; si la persistencia está activa se guarda como observación `unknown` en SQLite; con `[metadata]` activo se intenta identificar vía IGDB. En un lote, un juego no reconocido deja todo el lote como `AMBIGUOUS` (ver D).

---

## G. Scraping / Playwright

`src/infrastructure/marketplaces/wallapop/playwright_client.py`
- **Acceso**: Chromium real (`:151`), contexto `es-ES`, viewport 1440×900, user-agent fijo (`:84, 152-156`), permiso de geolocalización. Navega a la página de búsqueda y **escucha la respuesta del API interno** `api.wallapop.com/api/v3/search/section` (`:78-80, 248-252`). No usa selectores CSS del DOM → menos frágil ante cambios visuales, pero **depende de la estructura del JSON** (`data.section.items`, `meta.next_page`; `:363-425`) y de los parámetros `category_id=24200 / subcategory_ids=24203` "comprobados el 2026-10-02".
- **Esperas**: `goto(wait_until="domcontentloaded", timeout=timeout_ms)` y espera a la respuesta con `asyncio.wait_for(timeout_ms)` (`:266-279, 332-344`). Paginación por scroll (`:319`), pausa `request_delay` (1 s) entre páginas.
- **Reintentos**: **NO hay** (no aparece `retry` en el fichero). Un timeout hace fallar la consulta.
- **Concurrencia**: un navegador, un contexto y **una página reutilizada**; todo **en serie**.
- **Riesgo conocido** (B11 pendiente en `CORRECTION_PLAN.md`): la cola acepta cualquier respuesta del endpoint de búsqueda; no se correlaciona con la consulta activa.
- **Sesión/cookies**: **no se cargan ni guardan cookies ni `storage_state`**; el contexto es nuevo en cada ejecución, sin login. `.gitignore` ignora `playwright-profile/` y `storage-state.json` (no existen en el repo).
- No se filtran anuncios **reservados/vendidos** ni se lee el flag de envío (búsqueda de `reserved|sold|shipping` en `src/infrastructure/marketplaces/`: **NO ENCONTRADO**). La descripción usada es la que trae la respuesta de búsqueda; **no se abre la ficha del anuncio** (NO ENCONTRADO ningún acceso a detalle de ítem).
- `client.py` (httpx) es legado: su docstring dice que el endpoint devuelve 403; solo lo usan tests.

---

## H. IA

- **No se usa ninguna IA/LLM hoy.** Búsqueda de `anthropic|claude|openai|llm` en `src/`: **NO ENCONTRADO** (solo comentarios/documentos que dicen expresamente que *no* se usa LLM: `README.md:57-58`, `ARCHITECTURE.md:144`). `pyproject.toml` no tiene SDK de Anthropic.
- Lo más parecido es el **proveedor de metadatos IGDB** (`src/infrastructure/metadata/igdb.py`), apagado por defecto (`MetadataConfig.enabled = False`, `config.py:401`), que identifica juegos desconocidos (nombre/plataforma), no precios.
- **Gestión de la clave IGDB**: variables de entorno `IGDB_CLIENT_ID` / `IGDB_CLIENT_SECRET` leídas en `composition.py:197-198`; token OAuth de Twitch pedido en tiempo de ejecución (`igdb.py:48-57`), guardado solo en memoria. No hay `.env` en el repo (`.env` está en `.gitignore:46`).

---

## I. Fase P5 ("radar de juegos nuevos")

En el código y la documentación del repo **no existe la denominación "P5"** ni "radar" (búsqueda en `*.md`: NO ENCONTRADO). El repo usa el plan **B01–B14** de `CORRECTION_PLAN.md` (fichero **sin commitear**): B01–B10 "implementados y probados", B11–B14 pendientes.

| Pieza mencionada en el documento de contexto | Estado real |
|---|---|
| "Puerto" (interfaz) | Existen `ICatalogDiscoveryRecorder` (`src/application/interfaces/catalog_discovery_recorder.py`), `IListingObservationRecorder`, `IGameMetadataProvider`/`IUnknownGameResolver` (`src/application/interfaces/game_metadata.py`), `IGameRegistry`. |
| "Libreta SQLite apagada por defecto" | `SqliteCatalogDiscoveryRecorder` (`src/infrastructure/discovery/sqlite_catalog_discovery_recorder.py`, tablas `catalog_discovery_observations`, `query_scans`, `listing_observations`, `listing_identifications`, `listing_observation_queries`) y `SqliteGameRegistry`. `PersistenceConfig.enabled = False` por defecto (`config.py:378`), **pero los dos TOML de ejemplo la activan** (`enabled = true`). Conectada a la CLI como registrador de observaciones (`composition.py:109-116`). **Pero** el registrador de "no reconocidos" que recibe el orquestador es siempre `NullCatalogDiscoveryRecorder()` (`composition.py:211`), así que la tabla `catalog_discovery_observations` no se alimenta desde la CLI (los desconocidos sí quedan en `listing_observations` con estado `unknown`). |
| "Clasificador con Anthropic sin conectar" | **NO ENCONTRADO.** No hay ningún clasificador con IA. El clasificador existente es por reglas (`rule_based_candidate_eligibility_policy.py`) y **sí está conectado**. La identificación externa es IGDB, también conectada (opcional). |
| "Comando catalog-discovery" | **NO ENCONTRADO.** Solo existe `scan`; el descubrimiento es `strategy = "discovery"` dentro de `scan`. |

Qué falta para cerrar el "radar": decidir si se quiere IA (no existe nada) o IGDB (existe); conectar `SqliteCatalogDiscoveryRecorder` como `catalog_discovery_recorder` o retirar esa tabla; un comando/informe para revisar desconocidos; B11 (Playwright), B12 (presupuesto, caché, parciales), B13, B14; commitear el trabajo pendiente.

---

## J. Calidad

Ejecutado offline con el `.venv` del proyecto (Python 3.13.1).

| Herramienta | Resultado |
|---|---|
| `pytest -m "not live"` | **4 fallidos, 2 908 superados, 4 deseleccionados (live)** en 606 s (10 min 6 s). Árbol de trabajo actual, con cambios sin commitear. |
| Cobertura (`--cov=src`) | **96 %** (5 494 sentencias, 198 sin cubrir). Dinero: `resale_economics.py` 98 %, `default_lot_opportunity_analyzer.py` 100 %, `default_arbitrage_opportunity_detector.py` 96 %, `default_market_price_estimator.py` 98 %, `default_outlier_removal.py` 100 %, `default_price_statistics.py` 100 %, `sale_terms.py` 99 %, `default_lot_opportunity_scanner.py` 100 %. `playwright_client.py` 89 %. |
| `mypy src` (strict) | **0 errores** en 104 ficheros ("Success: no issues found"). Aviso: sección `[[tool.mypy.overrides]] module = tests.*` sin uso. |
| `ruff check src` | **0 errores** |
| `ruff check src tests` | **7 errores** (todos `UP017`, en tests: `test_default_outlier_removal.py`, `test_default_price_dataset_builder.py`, `test_default_price_statistics.py`) |
| `ruff check src tests examples` (comando del README) | **47 errores** (29 `F541`, 10 `UP017`, 3 `SIM102`, 2 `SIM118`, 2 `F401`, 1 `F841`); 40 de ellos en `examples/` |
| `ruff format --check src tests` | **119 ficheros se reformatearían**, 73 ya formateados |

**Los 4 tests que fallan tratan sobre lotes**, y todos fallan por lo mismo: un anuncio de lote que antes se clasificaba como `ELIGIBLE_LOT` ahora **no produce ningún resultado de lote**:
- `tests/integration/test_search_orchestrator_pipeline.py::test_complete_lot_pipeline_keeps_lot_results_separate`: `len(result.lot_results)` sale 0 y se esperaba 1.
- `tests/integration/test_search_orchestrator_pipeline.py::test_mixed_pipeline_deduplicates_queries_and_candidates_stably`: `lot_candidates` sale 0 y se esperaba 1.
- `tests/integration/test_cli_json_report_pipeline.py::test_json_report_pipeline_is_offline_and_serializable`: `loaded["lot_results"]` está vacío.
- `tests/integration/test_cli_terminal_report_pipeline.py::test_terminal_renderer_composes_with_full_offline_pipeline`: se esperaba `Ambiguous candidates: 2`.

Lo más probable es que sea una **regresión del trabajo sin commitear**: `sale_terms.py` y la política de elegibilidad están modificados y ahora marcan más contenido como "no resuelto" (coincide con la sonda de D). `CORRECTION_PLAN.md` decía que B10 se validó con 2 588 tests superados; **hoy la suite no está en verde.** No he comprobado si `HEAD` limpio pasa, porque habría tenido que cambiar el árbol de trabajo.

Nota: la primera ejecución con los `addopts` de `pyproject.toml` (`--cov`) **borró el fichero ignorado `.coverage`** (un artefacto de cobertura de octubre que se puede regenerar) antes de que la detuviera. La ejecución válida escribió la cobertura en el directorio temporal.

Zonas críticas y tests: el dinero sí tiene tests dedicados (`tests/unit/test_resale_economics.py`, `test_decimal_money.py`, `test_default_lot_opportunity_analyzer.py`, `test_default_arbitrage_opportunity_detector.py`, `test_default_market_price_estimator.py`, `test_default_outlier_removal.py`, `test_zero_iqr_outlier_policy.py`, `test_currency_safety.py`). Lagunas detectadas:
- No hay test que demuestre que un lote **incompleto** llega a MAYBE con el código real de `assess_sale_terms` (la sonda muestra que acaba en SKIP).
- No hay tests de **anuncios de lote realistas** con texto libre (cortesía, ubicación, estado).
- Los tests "live" (`tests/integration/test_wallapop_playwright_live.py`, `tests/e2e/test_search_orchestrator_live.py`) están excluidos; **la estructura actual del API de Wallapop no se valida** en la suite normal.
- No hay test de calibración: nada compara el precio estimado con precios reales de venta.

---

## K. Riesgos y deuda

**Riesgos de BUY falso o de valor engañoso**
1. **Precio de mercado = mediana de precios pedidos**, no de ventas cerradas. Los anuncios que no se venden (caros) siguen publicados y empujan la mediana hacia arriba → **sobrevaloración sistemática** → posibles BUY/MAYBE falsos. No hay descuento por liquidez salvo `quick_sale_discount_per_item` fijo.
2. **Anuncios reservados/vendidos** no se filtran (NO ENCONTRADO el filtro) → pueden entrar como comparables o candidatos.
3. **Descripción de la respuesta de búsqueda**: no se abre la ficha del anuncio; si la búsqueda trae descripciones recortadas, la clasificación decide con información parcial (no verificable offline).
4. **Pocos comparables**: con < 4 no se quitan outliers; la confianza (n/20) protege y fuerza SKIP con < 10 comparables, pero con 10-20 comparables muy parecidos (p. ej. el mismo vendedor republicando) la confianza puede pasar de 0,50.
5. **Comparables de otras zonas/tiempos**: se buscan con la misma latitud/longitud, sin límite de antigüedad ni de distancia explícito.
6. **Comisión plana**: si `selling_fee_rate` no refleja la tarifa real de Wallapop y los envíos, el beneficio queda inflado.

**Protecciones que sí existen frente a datos malos**
- Precio 0 o negativo → SKIP (`default_arbitrage_opportunity_detector.py:185-186`, `default_lot_opportunity_analyzer.py:214-215`); en lotes ni siquiera llega a valorarse (sonda).
- Descripción vacía: el detector trabaja con el título; un lote sin descripción solo se valora si el título nombra los juegos.
- Juego repetido: se deduplica por identidad (`default_lot_opportunity_scanner.py:214-224`) y no se multiplica salvo cantidad explícita ("x2", "2 copias") → infravalora, no sobrevalora.
- "50 € cada uno" → `PER_UNIT` → no se valora como total (`sale_terms.py:67-70, 113-114`).
- Importe en el texto distinto del precio del anuncio → precio sin resolver (`sale_terms.py:117-122`).

**Bugs probables / incoherencias**
- **Suite en rojo**: 4 tests de integración de lotes fallan con el árbol actual (ver J). Es probable que los cambios sin commitear en `sale_terms.py` y en la política de elegibilidad hayan roto la ruta de lotes.
- Lote incompleto → la regla MAYBE es inalcanzable en la práctica (ver D y E.6).
- Umbrales de lote (25 %, 0,50) fijos en código, umbrales individuales configurables (`default_lot_opportunity_analyzer.py:31-32` vs `config.py`).
- `composition.py:211` pasa siempre `NullCatalogDiscoveryRecorder` aunque haya SQLite.
- `composition.py:195` usa `assert` para garantizar el tipo del catálogo (con `python -O` desaparece).
- `WallapopPlaywrightClient.headless` vale `False` por defecto (`playwright_client.py:96`) mientras la config vale `True` (`config.py:61`).
- Imports dentro de funciones en caliente (`default_arbitrage_opportunity_detector.py:100`, `default_lot_opportunity_analyzer.py:105`, `default_lot_opportunity_scanner.py:217`).

**Código muerto / basura**
- `src/infrastructure/marketplaces/wallapop/client.py` (cliente httpx legado, 403).
- Paquetes vacíos: `src/shared/`, `src/domain/value_objects/`, `src/infrastructure/repositories/`, `src/infrastructure/detectors/resources/`.
- **`timated_price`** en la raíz: está **versionado** (commit `c7a5d6d`) y es la salida de un `grep` con códigos de color; basura.
- ~25 documentos `.md` en la raíz, varios de julio (p. ej. `AUDIT_REPORT.md`, `IMPLEMENTATION_SUMMARY.md`, `VALIDATION_REPORT.md`) probablemente desactualizados respecto a B01–B10.
- `dist/` contiene un wheel/sdist de agosto (ignorado).

**Duplicidades**
- `RuleBasedComparableFilter` instancia su propia `RuleBasedCandidateEligibilityPolicy` y llama a un método privado `_is_contextual_product` (`rule_based_comparable_filter.py:38, 116`).
- Regex de importes "N €" repetida en `sale_terms.py:118-120` y `rule_based_comparable_filter.py:72-78`.
- Dos fuentes del catálogo: `catalog/platforms/*.json` y el generado `src/infrastructure/catalogs/resources/game_catalog.json` (se mantiene con `tools/catalog/build_catalog.py`).

**TODOs**: búsqueda de `TODO|FIXME|XXX|HACK` en `src/`, `tools/`, `examples/` (.py): **ninguno**.

**Secretos y ficheros sensibles** (contenido NO mostrado):
| Ruta | ¿Versionado? |
|---|---|
| `cURL.txt` (captura de una petición HTTP, 221 KB) | No — ignorado (`.gitignore:62`) |
| `response.json`, `response.txt`, `responses/*.json` (respuestas capturadas de Wallapop) | No — ignorados |
| `.openclaude/settings.local.json` | No — ignorado |
| `.env` | No existe |
| Credenciales IGDB | Solo variables de entorno; no hay ficheros |
No se encontró ningún secreto versionado en `git ls-files`.

---

## Resumen para no técnicos

1. HOY el bot puede buscar en Wallapop juegos concretos que le digas (o toda la categoría de videojuegos) y decirte si un anuncio de **un solo juego** está barato: BUY / MAYBE / SKIP con beneficio, margen y confianza.
2. También sabe valorar **lotes**, pero solo los muy "limpios": todos los juegos conocidos, una plataforma, sin frases extra. Un "entrega en mano en Madrid" o un "y otros" hace que el lote se descarte como dudoso.
3. No busca lotes a propósito: solo los ve si salen por casualidad.
4. Para cada juego del lote hace una búsqueda real en Wallapop, uno detrás de otro: no es "en segundos".
5. El "precio de venta" que usa es la mediana de lo que **piden** otros vendedores, no de lo que realmente se vende: tiende a ser optimista.
6. La comisión de Wallapop y los envíos no se calculan con la tarifa real: es un porcentaje y unos importes fijos que tú pones en el fichero de configuración.
7. Conoce 847 juegos (solo 50 de PS4). Lo que no conoce lo ignora o lo guarda para revisar.
8. No usa inteligencia artificial en ningún punto.
9. Es muy prudente: prefiere no recomendar a recomendar mal, pero esa prudencia hace que hoy apenas analice lotes reales.
10. El código está bien tipado y muy probado (96 % de cobertura), pero hoy hay 4 tests de lotes fallando por cambios que aún no se han guardado en git.

## Brecha hacia el bot de lotes

Orden recomendado. Tamaño: S (horas-1 día), M (días), L (1-2 semanas+).

0. **Volver a verde**: arreglar los 4 tests de lotes que fallan, o revertir la parte de los cambios sin commitear que los rompe; después, commitear — **S/M**. Es requisito previo de todo lo demás.
1. **Comando "analiza este anuncio"** (URL o ID → valora ese lote) — **M**. Dep.: abrir la ficha del anuncio (punto 2). Es lo que da el resultado "en segundos" para un lote que ya tienes delante.
2. **Leer la ficha completa del anuncio** (descripción entera, reservado/vendido, envío) — **M**. Dep.: B11 (correlación de respuestas en Playwright).
3. **Extractor de lotes tolerante**: ignorar frases de cortesía/estado/entrega en vez de marcarlas como contenido sin resolver; valorar parcialmente con lo reconocido y señalar lo desconocido — **M**. Dep.: ninguna (cambio en `sale_terms.py` y la política).
4. **Arreglar la regla de lote incompleto** (que pueda dar MAYBE con valoración parcial y riesgo explícito) — **S**. Dep.: 3.
5. **Búsqueda dirigida de lotes** ("lote juegos ps4", "pack juegos switch"…) en el plan de búsqueda — **S**. Dep.: ninguna.
6. **Caché de comparables compartida** entre lotes e individuales y con caducidad persistente (SQLite) — **M**. Dep.: B12. Clave para la velocidad.
7. **Paralelizar búsquedas de comparables** (varias páginas con límite de concurrencia y pausas) — **M**. Dep.: 6, B11, B12.
8. **Modelo de costes real**: tarifa de Wallapop por tramo, envío de venta por artículo, envío de compra del lote, todo configurable; umbrales de lote configurables — **S/M**. Dep.: ninguna.
9. **Precio de venta más realista**: descuento por "precio pedido vs vendido", percentil (p. ej. P25-P40) en lugar de mediana, antigüedad del anuncio — **M**. Dep.: 2 (fechas), idealmente historial SQLite.
10. **Ampliar catálogo** (sobre todo PS4: 50) o activar identificación externa (IGDB ya existe) / extractor con IA para juegos fuera de catálogo — **M/L**. Dep.: 3.
11. **Lotes multiplataforma** (valorar cada bloque de plataforma) — **M**. Dep.: 3.
12. **Riesgo del lote**: dispersión de valor, % de valor en un solo juego, juegos sin valorar, liquidez — **S/M**. Dep.: 4, 9.
13. Higiene: commitear el trabajo pendiente, `ruff format`, borrar `timated_price`, retirar código muerto — **S**.

## Discrepancias con el documento de contexto

| Documento de contexto | Realidad |
|---|---|
| Último commit `26bfdbb` | Último commit es **`b4cb6c5`** (2026-10-11), ya subido; `26bfdbb` es el anterior. Además hay 18 ficheros modificados + 7 sin seguimiento sin commitear y un stash; con ellos, la suite tiene 4 fallos. |
| Catálogo de 847 juegos en 7 plataformas | **Coincide**: 847 entradas en 7 plataformas (son *lanzamientos*; según `CORRECTION_PLAN.md`, 553 juegos distintos). |
| Fase "P5 radar de juegos nuevos" | El repo no usa "P5"; usa B01–B14. El descubrimiento (B07), identidad persistente (B08), IGDB (B09) y reintentos (B10) están hechos y commiteados en `b4cb6c5`. |
| Sub-bloque: puerto + SQLite apagado por defecto | **Parcialmente coincide**: los puertos existen y `persistence.enabled` es `False` por defecto en el código, pero los TOML de ejemplo lo activan y la CLI lo usa. El registrador de "no reconocidos" está a `Null` en la composición. |
| Clasificador con Anthropic sin conectar | **NO EXISTE.** No hay código ni dependencia de Anthropic/LLM. Hay un clasificador por reglas (conectado) e IGDB opcional (conectado). |
| Comando catalog-discovery | **NO EXISTE.** Solo `scan` (con `strategy = "discovery"`). |
