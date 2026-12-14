# Estado del proyecto wallapop-arbitrage

Última actualización: 2026-12-14, tras 3A-3a (los candidatos a título de un
lote salen también de listas sin viñeta, de líneas con varios juegos y con
copias; fixture de textos de lote de P-2). Siguiente: 3A-3b, léxico de
venta/ruido y filtro previo a IGDB.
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
- Precio de mercado a partir de precios **PEDIDOS** en anuncios comparables,
  no de precios de venta. El valor por defecto del código sigue siendo la
  mediana (`DefaultMarketPriceEstimator`). Desde 7-1 los TOML de ejemplo usan
  `[pricing] method = "undercut_cheapest"`, la regla del usuario (ver 7-1 en
  la sección 4), con la rebaja de venta rápida a 0; `"typical"` (3P-2) sigue
  disponible como opción, documentada en los ejemplos.
- Los comparables salen de 1 página ordenada por relevancia: el más barato
  real puede no aparecer (deuda de 7-1, a medir en P-3).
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
Verificado con `git` el 2026-12-14, tras 3A-3a.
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
- Commits de 3B-commit (3B-1, 3B-2 y 3B-3) sobre `9f34f0b`, cada uno
  verificado en su propio worktree normal (suite completa, mypy 0, ruff 7
  `UP017`) y con su árbol comparado con el verificado:
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `b0cad9d` | feat(titles): keep titles whole across abbreviations; extract title candidates from lots (3B-1) | 3 727 |
  | `a8834fe` | feat(registry): safe lot-title learning with seed linking, alias filter and migration (3B-2) | 3 805 |
  | `3c6b26e` | feat(orchestrator): resolve unknown lot titles before classification; reports and simulation (3B-3) | 3 848 |
  | este commit | docs: update project state after 3B-1..3B-3 | 3 848 |
  - Cada fichero entra en su versión final en el commit de su sub-bloque.
    Algunos los tocaron dos sub-bloques; entran enteros en el primero, sin
    inventar estados intermedios: `sale_text_lexicon.py` y
    `docs/lexicon/README.md` (3B-1, con las palabras de alias del 3B-2;
    `test_title_candidates.py` lee el README), `title_candidates.py` (3B-1, con
    `is_lot_title` del 3B-3) y los dos `title_resolver.py` (3B-2, con
    `queries_used` del 3B-3). Por separado los cuatro quedan en verde.
  - Mini-arreglo: `/config.toml` en `.gitignore` (configuración personal de la
    raíz; `git check-ignore` lo confirma y deja fuera de la regla los dos TOML
    de ejemplo y cualquier `config.toml` de una subcarpeta). Va en el commit de
    docs.
  - Antes de commitear: `r1_title_candidates.json` pasado de CRLF a LF (lo que
    git guarda igualmente); revisión de secretos (las variables IGDB del
    entorno no aparecen; solo valores de test falsos) y de privacidad (los 827
    fragmentos de `r1_title_candidates.json` salen literales de `r1_lots.json`,
    ya anonimizado; las métricas solo llevan ids `r1-NNN`).
  - Copia `pre-3Bcommit` (396 ficheros en `SHA256SUMS`, restauración verificada:
    árbol idéntico).
- Commits de 3B-commit 2 (3B-4 a 3B-10) sobre `f51b499`, cada uno
  verificado en su propio worktree normal (suite completa, mypy 0, ruff 7
  `UP017`; el de código, además, con su árbol comparado byte a byte con el
  estado verificado de la parte 1):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `abe4e41` | fix(igdb): unreleased games, editions, remasters and ports, generic names, alias kinds, credential handling (3B-5) | 3 848 |
  | `2171524` | feat(aliases): alias rule, saga prefixes, numerals and listing platform; KNOWN only on identical names (3B-5, 3B-7 to 3B-10) | 4 123 |
  | este commit | docs: project state after block 3B, with the real IGDB runs and their markers | 4 123 |
  - Los commits 2 y 3 del plan van juntos: el filtro de alias, el aprendizaje
    de títulos y el registro, en su versión final, importan el helper de
    numerales del 3B-9, y el detector aproximado lleva a la vez la plataforma
    del anuncio (3B-8) y la regla de numerales (3B-9). Separarlos obligaba a
    inventar estados intermedios.
  - El 3B-5 se reparte: su parte de proveedor (IGDB, metadatos, resolvedor,
    configuración, simulación) en `abe4e41`; su parte de registro (ports con su
    juego padre, tipos de alias) y `test_lot_title_resolver_3b5.py` en
    `2171524`, porque esos ficheros los tocaron también 3B-7 a 3B-10. El aviso
    de credenciales rechazadas en el informe llega con el orquestador, en
    `2171524`.
  - Cada fichero entra en su versión final. `test_lot_title_resolver.py` entra
    en `abe4e41` (con los ajustes de 3B-7 y 3B-9, que ya pasan ahí);
    `docs/lexicon/README.md` en `2171524`.
  - Antes de cada commit (en el primero, justo después y antes del push):
    credenciales del entorno 0 apariciones (comparadas en memoria), sin
    `Bearer` ni `access_token`, sin correo, ningún fichero de `output/`
    (`git check-ignore` lo confirma) y ningún JSON con forma de respuesta de
    IGDB; las métricas de R1 solo llevan recuentos e ids `r1-NNN`.
  - Copia `pre-3B2commit` (425 entradas en `SHA256SUMS`, restauración
    verificada en un worktree: los 40 cambios, idénticos byte a byte).
- Commits de ROB-1 sobre `8faaae2`, cada uno verificado en su propio worktree
  normal (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `5374d03` | feat(scraping): global request pacing, stop on block signals and per-run request budget (ROB-1) | 4 208 |
  | este commit | docs: project state after ROB-1 | 4 208 |
  - Copia `pre-ROB1` (411 entradas en `SHA256SUMS`, restauración verificada en
    un worktree: árbol idéntico).
  - Antes de cada commit, sobre el índice: 0 apariciones de las credenciales
    del entorno, sin `Bearer`, `access_token` ni correo, ningún fichero de
    `output/` ni JSON con forma de respuesta de IGDB.
- Commits de ROB-2 sobre `cdcd149` (P-1 no cambió código; línea base en un
  worktree limpio de `cdcd149`: 4 208, mypy 0, ruff 7), cada uno verificado en
  su propio worktree normal (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `658c897` | fix(report): JSON first, terminal can never fail the run, trace on internal error, real links, contact redaction, request log (ROB-2) | 4 290 |
  | `e08f303` | docs: project state after ROB-2 | 4 290 |
- Commits de 5-1 sobre `e08f303` (línea base en un worktree limpio de
  `e08f303`: 4 290, mypy 0, ruff 7), cada uno verificado en su propio worktree
  (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `ff0638e` | feat(discovery): free-text lot searches with dedup and persisted listing links (5-1) | 4 319 |
  | `15c205a` | docs: project state after 5-1 | 4 319 |
- P-2 no cambia código: un solo commit de docs sobre `15c205a`,
  "docs: project state after second supervised live run (P-2)". Control del
  índice antes: 0 credenciales, 0 URLs o ids de wallapop, 0 rutas de `output/`.
- Commits de ROB-3 sobre `aec8e15` (línea base en un worktree limpio de
  `aec8e15`: 4 319, mypy 0, ruff 7), cada uno verificado en su propio worktree
  (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `1d8973f` | feat(igdb,report): fair per-listing IGDB scheduling, realistic budget, budget exhaustion as a warning; url and search provenance for every listing; actual slept pause (ROB-3) | 4 341 |
  | `747bd90` | docs: project state after ROB-3 | 4 341 |
- 7-0 no cambia código: un solo commit de docs sobre `747bd90`,
  "docs: price audit 7-0 on P-2 comparables" (suite en su worktree: 4 341).
  Control del índice antes: 0 credenciales, 0 URLs o ids de wallapop, 0 rutas
  de `output/`.
- Commits de 7-1 sobre `f8a09f3` (línea base en un worktree limpio de
  `f8a09f3`: 4 341, mypy 0, ruff 7), cada uno verificado en su propio worktree
  (suite completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `56bb252` | test(fixtures): P-2 price audit comparables with ground truth and user references | 4 341 |
  | `b8eb9db` | feat(price): undercut_cheapest method replicating the user's pricing rule (7-1) | 4 514 |
  | (este) | docs: project state after 7-1 | 4 514 |
  - El fixture va solo (datos + sección del README); su test usa el código
    nuevo y va en el commit de feat. Antes de cada commit, sobre el índice:
    0 credenciales, 0 URLs o ids reales de wallapop (el fixture solo con
    `p2-NNN`), 0 teléfonos ni correos, 0 rutas de `output/`.
  - Un solo commit de código: `schema_version` sube una vez (3 → 4) y esa
    versión lleva a la vez el aviso y el uso de IGDB por búsqueda y la
    `url`/`searches` de cada anuncio; el dorado y las aserciones de esquema
    cubren las dos partes, así que por separado no quedan en verde.
  - Antes de cada commit, sobre el índice: 0 credenciales, ningún fichero ni
    ruta de `output/`, solo ids sintéticos (`1000000001`, `lot-1`), ningún
    teléfono ni correo.
  - Antes de cada commit, sobre el índice: 0 credenciales, ningún fichero de
    `output/`, ninguna URL ni id real de wallapop (solo sintéticos), solo
    teléfonos y correos sintéticos.
  - Un solo commit de código: `main.py` y los informes llevan a la vez la
    salida segura, el tachado y el resumen de pausas, así que por separado no
    quedan en verde.
  - Antes de cada commit, sobre el índice: 0 apariciones de las credenciales
    del entorno, sin `Bearer`, `access_token` ni correo real, ningún fichero
    de `output/`, ninguna URL de wallapop.com con id real (solo sintéticos) y
    solo teléfonos y correos sintéticos (`example.com`) en los tests.
- Commits de 3A-3a sobre `cb0785c` (línea base en un worktree limpio de
  `cb0785c`: 4 513 + 1 rojo intermitente, el del "600", que es el primer
  commit; mypy 0, ruff 7), cada uno verificado en su propio worktree (suite
  completa, mypy 0, ruff 7 `UP017`):
  | Commit | Mensaje | Suite |
  |---|---|---|
  | `88d4b5e` | test: make seller-text leak check deterministic | 4 514 |
  | `167f2fd` | test(fixtures): P-2 lot texts with expected titles | 4 514 |
  | `e0c448f` | feat(extraction): unbulleted list blocks, multi-title lines and copy counts (3A-3a) | 4 594 |
  | (este) | docs: project state after 3A-3a | 4 594 |
  - Antes de cada commit, sobre las líneas añadidas del índice: 0
    credenciales (variables de entorno de IGDB), 0 ids reales de P-2, 0 URLs,
    0 teléfonos ni correos, 0 lugares, 0 rutas de `output/`.
  - El test del fixture usa `TitleCandidate.copies`, así que va en el commit
    de feat; el fixture va solo, con su sección del README.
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
  - `pre-3B1`, `pre-3B2`, `pre-3B3`: antes de 3B-1, 3B-2 y 3B-3.
  - `pre-3Bcommit` (396): con 3B-1, 3B-2 y 3B-3 sin commitear, antes de
    3B-commit.
  - `pre-3B5`, `pre-3B6`, `pre-3B7`, `pre-3B8`, `pre-3B9` y `pre-3B10`: antes de cada uno de esos sub-bloques.
  - `pre-3B2commit` (425): con 3B-4 a 3B-10 sin commitear, antes de 3B-commit 2.
  - `pre-ROB1` (411): árbol limpio en `8faaae2`, antes de ROB-1.
  - `pre-ROB2` (415): árbol limpio en `cdcd149`, antes de ROB-2.
  - `pre-5-1` (423): árbol limpio en `e08f303`, antes de 5-1.
  - `pre-ROB3` (422): árbol limpio en `aec8e15`, antes de ROB-3.
  - `pre-7-1`: árbol limpio en `f8a09f3`, antes de 7-1 (restauración probada
    en un worktree desechable).
  - `pre-3A-3a`: árbol limpio en `cb0785c`, antes de 3A-3a (SHA256SUMS y
    restauración probada).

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

### 3B-0: diagnóstico del catálogo que crece con IGDB (2026-12-06, solo lectura)
- IGDB solo se usa hoy para anuncios de un juego; el registro rechaza nombres
  que chocan con la semilla (71 de 241 títulos reales de R1 lo hacen).
- 686 candidatos a título en los `unknown_extra` de R1: reales 241, con errata o
  ruido 68, no son juego 345, dudosos 32. Techo: 9 de los 76 AMBIGUOUS pasarían a
  ELIGIBLE_LOT (4 limpios, 5 con tope MAYBE).
- El usuario respondió con las 7 decisiones del bloque 3B (sección 5).

### 3B-1: separador de títulos y candidatos a título (2026-12-06, commit `b0cad9d`)
- Fixture de verdad `tests/fixtures/real_listings/r1_title_candidates.json`
  (827 filas: a 289, b 83, c 430, d 25; `titulo_esperado` en a y b, `null` con
  motivo en 30 b). Reglas en el README del fixture.
- Separador de cláusulas (`_clauses` en `sale_terms.py`, solo el lector de la
  lista): no parte tras una abreviatura de título (`TITLE_ABBREVIATIONS`: Bros.,
  Dr., Mr., Mrs., Jr., St., Vol., vs., Lt.) ni en "Gear.Club" (letra.MAYÚSCULA);
  nunca une contexto, ni una frase siguiente con lectura propia ("incluye",
  "contiene", contexto, "por separado", riesgo). Categoría d) del léxico.
- `extract_title_candidates` (`src/domain/entities/title_candidates.py`), pura
  y sin red: elementos de las líneas con marcador de lista de los fragmentos
  `unknown_extra`/`identity_conflict`, partidos en "," y "+", normalizados y
  filtrados con categorías documentadas (`TITLE_CANDIDATE_CATEGORIES`).
- Medida (`tools/benchmarks/title_candidates_benchmark.py`,
  `r1_title_candidates_metrics.json`): recall de (a) 278/289 = 0,962 (objetivo
  0,90); ningún (c) como título; (b) con título 28/53 = 0,528 (informativo); (d)
  16/25 salen (informativo). Fallos de (a): 10 sin marcador de lista y r1-070
  (GTA V detectado, otra plataforma). Las 12 salidas sin etiqueta se revisaron a
  mano: todas son títulos (con errata, sin "New" o sin etiqueta propia).
- R1: ninguna disposición ni razón cambia; 8 anuncios leen títulos unidos
  (r1-014, 030, 074, 083, 085, 087, 091, 099, auditados uno a uno);
  `unknown_extra` bloqueante 364 → 352; "otro" desaparece en r1-014, r1-083,
  r1-085 y r1-087 (31 → 27); categoría única "juego no reconocido" 8 → 9.
  Métricas regeneradas a propósito.
- Revisión: dos agujeros del separador (el contexto o una frase de una unión
  se tragaban un riesgo) y un efecto en r1-052 ("oferta.solo") se arreglaron
  con tests en rojo primero.
- Validación (`.venv`): suite 3 727 passed, 4 deselected (`live`); 85 tests
  nuevos; mypy 0 (112 ficheros); ruff los mismos 7 `UP017`; formato de lo nuevo
  limpio (los 6 bloques sin formato de `sale_terms.py` ya estaban en HEAD);
  guard de invisibles en verde (17).
- Ficheros: `sale_terms.py`, `sale_text_lexicon.py`, `title_candidates.py`
  (nuevo), `tools/benchmarks/title_candidates_benchmark.py` (nuevo),
  `r1_title_candidates.json` y `r1_title_candidates_metrics.json` (nuevos),
  `r1_baseline_metrics.json`, los dos README y tres ficheros de test nuevos.

### 3B-2: resolvedor de títulos de lote y aprendizaje en el registro (2026-12-07, commit `a8834fe`)
- Puerto `ITitleResolver` (`application/interfaces/title_resolver.py`): estados
  LEARNED, KNOWN, NOT_FOUND, AMBIGUOUS, DEFERRED, UNAVAILABLE con su motivo;
  `TitleResolutionBudget` (20 por ejecución, 15 por anuncio, configurables).
- `MetadataTitleResolver` (`infrastructure/metadata/title_resolver.py`), sin
  integrar en el orquestador (eso es el 3B-3). Por candidato: sin plataforma →
  AMBIGUOUS `no_platform`; registro local (`known_releases`) → KNOWN sin
  proveedor (dos juegos → AMBIGUOUS `local_duplicates`); caché
  `lot_title_resolutions` (texto normalizado + plataforma, 7 días, guarda la
  release y la reconstruye); presupuestos → DEFERRED; proveedor caído o sin
  credenciales → UNAVAILABLE sin excepciones; `select_title_match` (pura,
  reglas 1-4); `learn_lot_title` (una transacción).
- Aprendizaje (`infrastructure/catalogs/title_learning.py`): juego nuevo solo
  si ningún juego confirmado tiene el nombre; enlace con la semilla solo con un
  único juego del mismo nombre canónico, sin referencia de IGDB y plataformas
  subconjunto; cualquier otro choque → AMBIGUOUS `name_taken`; referencia de
  un juego no confirmado → `unconfirmed_game`. Nunca fusión por nombre.
- Filtro de alias (`infrastructure/catalogs/alias_filter.py`): corto (≤3),
  numérico, plataforma, genérico (`GENERIC_ALIAS_WORDS`, documentado en
  `docs/lexicon/README.md`) y colisión; cada descarte en `discarded_aliases`.
- Truncado: `MetadataTruncated` (subclase de `MetadataUnavailable`) en el
  adaptador de IGDB (≥50 filas); la caché programada lo guarda con caducidad
  de 7 días. Para B09 el resultado es el mismo (`provider_error`), solo cambia
  el reintento: 7 días en vez de 5 minutos.
- Migración: `games.source` ('seed'/'igdb'), `games.learned_at` (ISO UTC) y
  `metadata_resolutions.subject` ('listing'/'lot_title') con `ALTER TABLE ADD
  COLUMN`, idempotente; filas e ids intactos. B09 escribe ahora `source='igdb'`.
- Privacidad: la evidencia de un título de lote guarda id del anuncio, título
  normalizado y plataforma; título y descripción del vendedor vacíos.
- Medida: casos sintéticos con precisión 100 % y 0 fusiones; propiedad (12
  semillas × 40 pasos) sin violar ningún invariante (22 aprendidos: 20 nuevos y
  2 enlaces). R1, comparables, oráculos y calibración sin cambios.
- Revisión: tres arreglos con test en rojo primero (caché de una identidad sin
  su entrada, referencia de un juego provisional, motivo `too_short`).
- Validación (`.venv`): suite 3 805 passed, 4 deselected (`live`) (antes 3 727;
  78 tests nuevos); mypy 0 (116 ficheros); ruff los mismos 7 `UP017`; formato
  de lo nuevo limpio (en los ficheros tocados, solo quedan los bloques sin
  formato que ya estaban en HEAD); guard de invisibles en verde (17); métricas
  de R1 y de candidatos idénticas (sha256) a las de antes del 3B-2; tests de
  B09 sin tocar.
- Ficheros: `game_metadata.py`, `igdb.py`, `scheduled_provider.py`,
  `sqlite_game_registry.py`, `sqlite_catalog_discovery_recorder.py` (INSERT con
  columnas), `sale_text_lexicon.py`, `docs/lexicon/README.md`; nuevos
  `title_resolver.py` (puerto e implementación), `title_learning.py`,
  `alias_filter.py` y cuatro ficheros de test.

### 3B-3: resolvedor de títulos de lote en el orquestador (2026-12-07, commit `3c6b26e`)
- Flujo por anuncio cuyo TÍTULO anuncia un lote (`is_lot_title`: lote, lot,
  pack, bundle o "N juegos", mismo léxico que `sale_terms`): detector →
  `extract_title_candidates` → `resolve_titles` → si algún título es LEARNED, o
  KNOWN con una identidad que el detector no vio, `detector.refresh()` y UNA
  nueva detección → la política clasifica UNA vez. Lo no resuelto queda como
  hoy (AMBIGUOUS o lote con extras desconocidos, tope MAYBE). `begin_run()` una
  vez por ejecución. Si la nueva detección falla: `game_detection_error` y la
  detección anterior; si falla el resolvedor: `metadata_resolution_error` con
  mensaje fijo.
- B09 sin cambios para un juego; un anuncio con título de lote ya no llama a
  `resolve(listing)` (test).
- Configuración `[metadata]`: `lot_titles_per_run` (20), `lot_titles_per_listing`
  (15, nunca mayor que el de ejecución), `lot_title_ttl_seconds` (7 días);
  validados y en los dos TOML de ejemplo. Solo con `enabled = true`. Comparte el
  proveedor programado y el registro de B09. Sin `IGDB_CLIENT_ID` o
  `IGDB_CLIENT_SECRET`: no se crea el resolvedor; un aviso por ejecución en el
  log y en el informe ("IGDB no disponible: sin credenciales; los juegos
  desconocidos no se aprenden"), sin valores de credenciales (test con caplog,
  terminal y JSON). Con `enabled = false`: informe idéntico byte a byte (golden
  generado con el código de antes del 3B-3).
- Informes (aditivos): por lote "Aprendido: X (plataforma) vía IGDB" y "Sin
  resolver: título - estado (motivo)"; en JSON `lot_titles` (learned,
  unresolved). Resumen: "Títulos de lote (IGDB): consultas q/b, aprendidos,
  enlazados con la semilla, aplazados" y el aviso.
- Simulación R1 con "IGDB perfecto"
  (`tools/benchmarks/title_resolution_simulation.py`, métricas en
  `r1_title_resolution_simulation_metrics.json`): orquestador real, registro
  sembrado; el proveedor falso responde solo a los `titulo_esperado` de clase
  (a), con las plataformas de su anuncio, juego principal.
  | Ejecución | ELIGIBLE_LOT | limpios / tope MAYBE | consultas | aprendidos / enlazados / aplazados |
  |---|---|---|---|---|
  | Apagado | 10 | 2 / 8 | 0 | 0 / 0 / 0 (idéntico a `r1_baseline_metrics`) |
  | Presupuesto suficiente | 23 | 4 / 19 | 164 | 108 / 4 / 0 |
  | 20 / 15 | 12 | 2 / 10 | 20 | 10 / 0 / 173 |
  Del techo 3B-0 (9) entran 7. Faltan r1-014 y r1-022, y r1-006, 008 y 025
  quedan con tope MAYBE en vez de limpios: en los tres casos un título se llama
  igual que un juego de la semilla en otras plataformas y el falso solo da la
  plataforma del anuncio, así que la regla del 3B-2 lo deja `name_taken` (con
  el IGDB real, que da todas las plataformas, enlazaría). Entran 6 fuera del
  techo: r1-038 (era IGNORED, el 3B-0 solo miró los AMBIGUOUS; 5 títulos reales,
  limpio), r1-088 ("Leyendas Pokémon: Arceus"), r1-089, 098 y 106 (aprender
  "Just Dance 2019/2020/2022" sustituye las detecciones falsas de Just Dance
  2023/2024) y r1-030 (tras el separador del 3B-1; tope MAYBE con 10 extras).
  Auditoría uno a uno: ninguna identidad falsa; ningún lote con un título sin
  resolver sale limpio (comprobado en las tres ejecuciones).
- 133 candidatos (a) quedan `no_platform`: el anuncio tiene juegos detectados
  de varias plataformas o ninguno (3C).
- Validación (`.venv`): suite 3 848 passed, 4 deselected (`live`) (antes 3 805;
  43 tests nuevos); mypy 0 (116 ficheros); ruff los mismos 7 `UP017`; formato
  de lo nuevo limpio (en los modificados solo quedan líneas sin formato que ya
  estaban en HEAD); métricas de R1, candidatos y comparables idénticas; dos
  arreglos de la revisión (fallo de la nueva detección etiquetado como del
  proveedor; nombre de IGDB sin sanear en el JSON), el primero con test en rojo.
- Ficheros: `default_search_orchestrator.py`, `search_orchestrator.py`,
  `title_resolver.py` (puerto: `budget`, `queries_used`), `game_detector.py`
  (`refresh`), `title_candidates.py` (`is_lot_title`), `composition.py`,
  `config.py`, `terminal_report.py`, `json_report.py`, los dos TOML de ejemplo,
  dos tests de firma actualizados; nuevos: la herramienta de simulación, sus
  métricas, dos goldens de informe (`tests/fixtures/golden/`, fuera del
  `reports/` que ignora `.gitignore`) y cinco ficheros de test.


### 3B-4: primera prueba real con IGDB (2026-12-08, PARADA por un aprendizaje incorrecto)
- Script fuera del repo versionado (`output/r3b4/run_3b4.py` y `review_3b4.py`,
  ignorados): orquestador real con los 109 anuncios guardados de R1, registro
  nuevo en `output/r3b4/registry.sqlite`, adaptador real de IGDB con un
  transporte que solo permite `id.twitch.tv` y `api.igdb.com`, se para al
  primer error y guarda solo campos mínimos en `output/r3b4/igdb_responses/`.
- Intento 0: token 400 por un espacio final en `IGDB_CLIENT_ID` (corregido por
  el usuario). El código no limpia la variable: `composition.py:233-236`
  (solo `:250` usa `strip()`). Artefactos en `output/r3b4/attempt0_twitch400/`.
- Intento 1 (primera pasada, presupuesto 250/25): 162 consultas a IGDB, 1 token,
  solo 200, 99 s. Por título: aprendidos 59 (57 nuevos, 2 releases nuevas),
  enlazados con la semilla 11, KNOWN 8, NOT_FOUND 81 (54 sin coincidencia, 27
  `unsupported_content`), AMBIGUOUS 168 (132 `no_platform`, 23 varios
  candidatos, 9 `name_taken`, 4 truncados: thief, god of war, mario, connect),
  DEFERRED 0, UNAVAILABLE 0.
- R1 (ELIGIBLE limpios / tope MAYBE / AMBIGUOUS / IGNORED): apagado 2/8/76/23;
  IGDB perfecto 4/19/66/20; IGDB real 3/19/65/22.
- Revisión uno a uno de los 70 aprendidos o enlazados: 68 correctos, 1 dudoso
  (r1-046 "Star Wars: Galactic Racer", etiqueta (d), juego sin publicar) y
  **1 INCORRECTO**: r1-084 "Monopoly para Nintendo Switch + Monopoly Madness" →
  candidato "monopoly" → IGDB #305234 "Monopoly" (2024). El vendedor tiene el
  pack #178280 "Monopoly and Monopoly Madness" (Switch). Fallaron dos reglas
  juntas: el extractor quita la plataforma del título ("para Nintendo Switch",
  deuda del 3B-1) y deja un nombre genérico, y la unicidad por plataforma no
  basta cuando IGDB tiene decenas de juegos con ese mismo nombre exacto (22
  "Monopoly", uno solo en Switch). **Prueba parada**: sin segunda pasada.
- Hallazgos sin arreglar (para un sub-bloque propio):
  - `igdb.py:93` marca como edición toda fila con `parent_game`, así que
    remaster, remake y port nunca se aprenden aunque `LEARNABLE_CONTENT` los
    admita (NFS Hot Pursuit Remastered, FIFA 18 de Switch, Pikmin 1).
  - Ediciones con el nombre base como alias ("Just Cause 4: Gold Edition")
    cuentan como segunda coincidencia exacta → AMBIGUOUS (23 casos).
  - El filtro de alias guarda nombres en clave (`Olympus`, `Project Z`,
    `Project 2017`), ejecutables (`*.exe`) y otros juegos (`Call of Duty:
    Warzone` como alias de Modern Warfare 2019).
- Hechos de IGDB verificados: ids de plataforma PS2 8, PS3 9, Xbox 360 12, PS4
  48, Xbox One 49, Switch 130, PS5 167, "Xbox Series X|S" 169, "Nintendo Switch
  2" 508 (el nombre coincide con `Platform.SWITCH_2`). La API no devolvió
  cabeceras de límite de peticiones.
- Escaneo de credenciales en `output/r3b4/`: 0 apariciones (171 ficheros).

### 3B-5: correcciones de la prueba real de IGDB (2026-12-10, offline, commits `abe4e41` y `2171524`)
- Arreglo 1, nombre genérico: si IGDB tiene `lot_title_generic_threshold` (3 por
  defecto, 2-50, en `[metadata]` y en los dos TOML de ejemplo) o más juegos
  distintos con EXACTAMENTE ese nombre (cualquier plataforma; sin ediciones,
  packs, DLC ni bundles; un port o remaster del mismo nombre cuenta con su
  padre), el título no se aprende: AMBIGUOUS `generic_name`. Caso Monopoly (22).
- Arreglo 2, sin publicar: se piden `first_release_date` y `game_status.status`
  (SIN VERIFICAR contra una respuesta real). Sin fecha, con fecha futura o con
  estado alpha, beta, early access, cancelled o rumored: NOT_FOUND `unreleased`.
  Si el campo no llega, NADA se aprende (lado seguro) y todo sale `unreleased`.
- Arreglo 3: una edición, bundle o pack cuyo padre es un juego coincidente no
  compite con él (Just Cause 4 + Gold/Complete/Reloaded → Just Cause 4). La de
  otro juego, o un DLC del mismo, sigue compitiendo → AMBIGUOUS.
- Arreglo 4 (`igdb.py`): solo `version_parent` o `version_title` hacen edición;
  `parent_game` ya no. Nuevo `GameMetadata.parent_external_id`. Un port o
  remaster con el mismo nombre que su padre (presente en la respuesta) se aprende
  COMO el padre (referencia del padre, release de la plataforma, sin duplicado:
  FIFA 18 de Switch). Nombre distinto → juego nuevo (NFS Hot Pursuit
  Remastered). Un remake, o un port sin su padre en la respuesta, es su propia
  identidad (nunca fusión; si choca por nombre, `name_taken`). Dos versiones en
  la misma plataforma → AMBIGUOUS (Ratchet & Clank en PS4).
- Arreglo 5 (`alias_filter.screen_provider_aliases`, antes de las reglas del
  3B-2): se pide `alternative_names.comment`; se guardan solo los tipos
  permitidos (abreviatura, acrónimo, grafía alternativa, estilizado, título
  español o inglés; valores SIN VERIFICAR); fuera `file_name` (`.exe`…),
  `other_game` (nombre o alias de otro juego de la misma respuesta), `no_kind`
  (sin comentario: por defecto se descarta) y `name_kind`. Documentado en
  `docs/lexicon/README.md`. La coincidencia sigue usando todos los nombres.
- Arreglo 6: `composition.py` hace `strip()` de las dos variables. Twitch
  400/401/403, IGDB 403 o dos 401 seguidos con token nuevo → `MetadataAuthRejected`,
  el adaptador no vuelve a llamar en el proceso, y un aviso por ejecución en el
  log, la terminal y el JSON: "IGDB ha rechazado las credenciales: revisa
  IGDB_CLIENT_ID e IGDB_CLIENT_SECRET", sin valores. Un 429 o 500 no es rechazo.
- B09: solo cambia por el arreglo 4 (puede confirmar remaster, remake o port con
  `parent_game`; un port del mismo nombre crea su propia identidad). Sigue
  guardando los alias sin filtrar (deuda).
- Repetición offline (`output/r3b5/replay_3b5.py`, sin red ni versionar) de la
  primera pasada del 3B-4 con las respuestas grabadas. Sin fecha ni comentario
  en las grabaciones, tal cual: 74 `unreleased`, nada aprendido (el arreglo 2
  bloquea, como debe). Con fecha sintética y tipo permitido (aísla 1, 3 y 4):
  de los 70 del 3B-4 se mantienen 68 y se pierden 2, Monopoly (el incorrecto)
  y Killer Instinct de Xbox One (correcto, 3 juegos con ese nombre); con umbral
  4 se mantienen 69 y solo se pierde Monopoly. 22 aprendizajes nuevos, 21
  correctos y 1 dudoso (AC Black Flag Resynced, r1-046, depende del arreglo 2).
  Star Wars: Galactic Racer sigue aprendido en la repetición (fecha sintética).
  R1: 4 limpios / 19 tope MAYBE / 64 AMBIGUOUS / 22 IGNORED (3B-4 real 3/19/65/22;
  r1-014 pasa a limpio, r1-025 entra con tope); igual sin tipos de alias.
- Tests: casos sintéticos (ids e idiomas inventados; ninguna respuesta de IGDB
  versionada). El helper `game()` del 3B-2 crea un juego publicado con alias de
  tipo permitido; la propiedad "nunca fusión por nombre" genera además padres,
  tipos de alias y fechas (21 aprendizajes en 12 semillas, verde); la simulación
  del 3B-3 marca su IGDB perfecto como publicado (fecha sintética).
- Validación (`.venv`): suite 3 933 passed, 4 deselected (`live`) (antes 3 848; 85
  tests nuevos); simulación R1 del 3B-3 y goldens idénticos; mypy 0; ruff los
  mismos 7 `UP017`; formato de lo nuevo limpio. Revisión: 4 hallazgos menores o
  previos, anotados en la deuda.
- Por verificar con red: los nombres de campo `first_release_date` y
  `game_status.status`, los valores de `alternative_names.comment`, el umbral
  (3 o 4) y una segunda pasada.

### 3B-6: prueba real con IGDB tras el 3B-5 (2026-12-10, PARADA tras la primera pasada por alias incorrectos)
- Script `output/r3b6/run_3b6.py` y revisión `review_3b6.py` (ignorados):
  registro y caché nuevos en `output/r3b6/`, umbral 4, presupuesto 250/25,
  transporte restringido a `id.twitch.tv` y `api.igdb.com`.
- Paso 0, campos verificados con 4 consultas sueltas: `first_release_date` llega
  (Witcher 3, 16/16 filas); `game_status.status` es el nombre real: Scalebound
  `Cancelled`, Subnautica 2 `Early Access` (con fecha pasada → `unreleased`);
  sin estado en juegos publicados (IGDB omite los nulos). Star Wars: Galactic
  Racer: fecha 2026-10-06, sin estado (ya publicado según IGDB).
- Valores reales de `alternative_names.comment` vistos: permitidos
  `Abbreviation`, `Acronym`, `Alternative spelling`, `Alternative title`
  (permitido desde el 3B-6, con test en rojo primero), `Stylized title`,
  `Spanish title`; descartados (`name_kind`) `Working title`, `Common Name`,
  `Other`, `Windows Executable`, títulos chinos, japoneses, coreanos, rusos,
  checos, polacos, franceses, alemanes, italianos y neerlandeses. Lista en
  `docs/lexicon/README.md`.
- Umbral 4 en los dos TOML de ejemplo (motivo: Killer Instinct de Xbox One) y
  la aserción de `test_lot_title_resolver_3b5.py` a 4; el valor por defecto del
  código sigue en 3.
- Primera pasada: 162 consultas, 1 token, solo 200, 112 s. LEARNED 73 (68
  nuevos, 5 releases), enlazados 18, KNOWN 8, NOT_FOUND 69 (54 sin coincidencia,
  15 `unsupported_content`, 0 `unreleased`), AMBIGUOUS 152 (131 `no_platform`,
  10 `name_taken`, 6 varios candidatos, 4 truncados, 1 `generic_name`:
  Monopoly), DEFERRED 0, UNAVAILABLE 0.
- Revisión de los 91 aprendidos o enlazados: las 91 IDENTIDADES son correctas
  (Star Wars: Galactic Racer y AC Black Flag Resynced, publicados según IGDB, se
  aprenden). Marcas: 1 con exactamente 3 coincidencias (Killer Instinct, Xbox
  One, correcto); 3 unidos a su padre (Rayman Legends PS4 por el port #1968,
  FIFA 18 y FIFA 19 de Switch); 22 que el 3B-4 no aprendía; del 3B-4 solo se
  pierde Monopoly.
- **Parada: alias incorrectos guardados.** IGDB tipifica mal algunos nombres y
  la regla `other_game` solo ve los juegos de la misma respuesta:
  `Call of Duty: Warzone` (`Alternative title`) en Modern Warfare 2019 (Warzone
  no venía en esa respuesta), `Project Z` (`Alternative spelling`, nombre en
  clave) en Dragon Ball Z: Kakarot, `Assassin's Creed Victory` (`Alternative
  title`; la variante con dos puntos sí cayó como `Working title`) en AC
  Syndicate, y `Roman Rumble in Las Vegum: Asterix & Obelix XXL 2` (el juego de
  2005) en el remaster. Bien descartados: `Olympus`, `Gods & Monsters`,
  `Assassin's Creed: Victory` (`Working title`), 36 `.exe` (`file_name`).
  Sin segunda pasada.
- R1 con la primera pasada: 4 limpios / 19 tope MAYBE / 64 AMBIGUOUS / 22
  IGNORED (igual que la repetición offline del 3B-5). Los 4 limpios (r1-004,
  r1-014, r1-017, r1-081) revisados a mano: 14 juegos, todos coincidencia exacta
  de una línea de la descripción y correctos.
- Escaneo de credenciales en `output/r3b6/`: 0 apariciones (180 ficheros).

### 3B-7: regla de alias por texto (`new_words`) y prueba real final (2026-12-10, commit `2171524`)
- Regla nueva en `alias_filter.py` (`introduces_new_words`, `screen_new_words`,
  `screen_learned_aliases`): un alias solo se guarda si cada palabra viene del
  nombre (palabra del nombre, vacía, numeral equivalente, sigla de un tramo o
  palabras juntas/separadas) y trae al menos una distintiva; si no, motivo
  `new_words`. Exentos: `Spanish title`/`English title` (y variantes). Documentada
  con ejemplos en `docs/lexicon/README.md`.
- B09 (`record_resolution`) usa ya el mismo filtro completo
  (`screen_learned_aliases` + `filter_aliases`) y registra los descartes en
  `discarded_aliases`; la comprobación de colisión de B09 sigue siendo estricta
  sobre los alias sin filtrar (ambiguous).
- Tests: 2 ficheros nuevos (`tests/unit/test_alias_new_words.py`,
  `tests/integration/test_alias_rule_3b7.py`), 19 en rojo primero. Ajustados por
  el cambio de comportamiento: el `game()` de `test_lot_title_resolver.py` (tipo
  `spanish title`), `metadata()` de `test_external_game_metadata.py` (tipo
  `Spanish title`), el alias nuevo de `test_metadata_schedule.py` y `CoD MW` en
  `test_lot_title_resolver_3b5.py`.
- Repetición offline con las grabaciones del 3B-6 (`output/r3b7/offline/`): de
  los 72 alias que el 3B-6 guardaba, 35 se guardan y 37 caen por `new_words`,
  entre ellos los 4 falsos. Identidades: 91 iguales. R1 4/19/64/22.
- Prueba real (`output/r3b7/`, solo `id.twitch.tv` y `api.igdb.com`): pasada 1
  con 162 consultas y 1 token, todo 200, idéntica a la offline (91 identidades
  iguales a las del 3B-6, R1 4/19/64/22, 35 alias guardados, 0 falsos, 2 dudosos:
  `MGSV` y `Metal Gear Solid V`). Pasada 2 con 4 consultas y 3 aprendizajes
  nuevos correctos (Tennis World Tour, Little Friends: Puppy Island; UFC 3 se
  repite con el mismo juego): R1 4/22/64/19, mismos 4 limpios.
- La pasada 2 NO repite la 1 por el ORDEN: r1-012, r1-054, r1-077 y r1-086
  detectan juegos que aprendió un anuncio POSTERIOR en la pasada 1; un lote sin
  ningún juego detectado se ignora sin resolver sus títulos. Previo al 3B-7.
- Escaneo de credenciales en `output/r3b7/`: 0 apariciones.

### 3B-8: alias de saga, plataforma del anuncio y colisión B09 filtrada (2026-12-10, commit `2171524`)
- Alias (`alias_filter.py`): `drops_numeral` (un alias nunca quita un numeral
  del nombre, en ninguna forma equivalente) y `series_prefix` (un alias que
  quita el subtítulo o es sigla del tramo sin él solo se guarda si ningún otro
  juego de la misma respuesta, fuera de la familia del propio juego, ni del
  registro empieza por él). Se aplican a todos los tipos, también traducciones.
  Documentado en `docs/lexicon/README.md`.
- Plataforma del anuncio: `IGameDetector.listing_platforms` (por defecto `()`),
  implementado en `FuzzyGameDetector` con el mismo matcher y la regla de
  "compatible con". `extract_title_candidates(..., listing_platforms=...)` la usa
  solo si los juegos detectados no dan una y el anuncio menciona EXACTAMENTE una.
  El orquestador la pasa (un fallo se registra y deja `()`).
- B09: la colisión se comprueba sobre los alias YA filtrados (un alias
  descartado no bloquea; el nombre sí) y los descartes se guardan solo si se
  aprende o refresca. Cambian dos tests: `test_alias_rule_3b7` (renombrado a
  `test_b09_drops_an_alias_that_names_another_game_and_learns_the_game`) y
  `test_metadata_schedule::test_refresh_rejects_alias_of_another_identity...`
  (de ambiguous a confirmed con el alias descartado).
- Offline (grabaciones del 3B-7, regla 2 apagada): 91 identidades iguales; de
  los 35 alias caen 7 (5 de MGSV: buscado; `Marvel Ultimate Alliance 3` y `MUA3`
  por un Expansion Pass sin padre en la respuesta: coste). `no_platform`: de 131
  a 77 (54 candidatos de 15 anuncios con una sola plataforma, revisados: ninguno
  mal asignado).
- Prueba real (`output/r3b8/`, base y caché nuevas, 400/25): pasada 1 = 203
  consultas, todas 200; 98 aprendidos + 22 enlazados (32 nuevos frente al 3B-7,
  revisados uno a uno: todos correctos). Alias guardados: 39, 0 falsos; MGSV y
  `Metal Gear Solid V` descartados (`series_prefix`). Pasada 2 = 0 consultas
  (3B-7: 4). Marcador R1 (limpios/tope MAYBE/AMBIGUOUS/IGNORED): pasada 1 =
  4/25/71/9, pasada 2 = 4/23/74/8 (3B-7: 4/19/64/22). Los 4 limpios son los
  mismos (r1-004, r1-014, r1-017, r1-081): ningún lote limpio nuevo. Escaneo de
  credenciales: 0.
- Pendiente detectado: (1) el detector difuso casa "Formula One 06" con "Formula
  One 2003" (numeral distinto; acaba AMBIGUOUS, seguro pero falso); (2) "Call of
  Duty: Black Ops III" se aprende como juego nuevo junto a la semilla "Black Ops
  3" (ya pasaba en el 3B-7); (3) el marcador aún cambia entre pasadas por orden
  (5 anuncios, todos hacia AMBIGUOUS salvo r1-012, que queda con tope MAYBE).

### 3B-9: los numerales tienen que coincidir (2026-12-10, offline, commit `2171524`)
- Helper de dominio único `domain/value_objects/numerals.py` (`numeral_value`,
  `numerals_equivalent`, `same_numerals`, `same_name`, `has_name`): árabes,
  romanos i-xx (+ `iiii`), palabras en inglés y español 1-20, años 2↔4 cifras solo
  19xx/20xx. `alias_filter` deja sus tablas propias y lo usa.
- Detector aproximado: se descarta la coincidencia aproximada si los numerales
  del texto y del nombre no son equivalentes (sin sustituirla por otra). Las
  exactas no cambian.
- Registro: semilla, KNOWN (`known_releases`), nombre ocupado (lotes y B09) y
  colisión/otro juego de alias comparan con `has_name`.
- Propiedad del 3B-2: vocabulario con "Star Road II/Two/3/III", 24 semillas e
  invariante 5 nuevo (un aprendizaje apunta a un juego del MISMO título, con
  oráculo escrito a mano); una mutación (todos los numerales iguales) la rompe.
- Repetición offline con las grabaciones del 3B-8 (`output/r3b9/offline/`): 120
  identidades IGDB iguales; Black Ops III ya ENLAZADO a la semilla "Black Ops 3"
  (seed_link, sin juego nuevo). r1-053 no detecta "Formula One 2003" y r1-057 ya no
  casa "MotoGP 4" con "MotoGP 3" (otra identidad falsa del 3B-8). Alias: los 39 del
  3B-8 siguen; nuevos `Call of Duty: Black Ops III` y `COD:BO3` (en la semilla) y
  `EA FC 2024`. R1: pasada 1 = 4/26/70/9, pasada 2 = 4/25/72/8 (3B-8: 4/25/71/9 y
  4/23/74/8); los 4 limpios, los mismos.
- Benchmark de extracción (sin IGDB): 11 anuncios pierden coincidencias
  aproximadas falsas (FC 25/26 por "FC 27", MW II/III por "Modern Warfare", Just
  Dance 2023/24 por 2019-2022, RE2/RE3/Requiem por "resident evil y/8", etc.); solo
  r1-089 cambia de disposición (AMBIGUOUS → IGNORED). Métricas de extracción y de
  simulación regeneradas a propósito; candidatos de título: +1 (r1-018 "resident
  evil 2", antes tapado por una coincidencia falsa). Comparables: idénticos
  (recall 0,7985, precisión 1,0).
- Tests cambiados por la regla: `test_detect_grand_theft_auto` (sin numeral ya no
  adivina GTA V), `test_a_seed_alias_with_the_name_is_a_clash_not_a_link` (la
  semilla "FIFA Seventeen" pasa a llamarse distinto: seventeen = 17) y
  `test_b09_learns_the_game_when_a_kept_alias_would_collide_and_drops_it` (el
  otro juego "Zyxqv Odyssey 9: Beyond Stars" era ya el MISMO nombre, 9 = IX).
- Riesgo abierto (decisión del usuario): la regla iguala formas que a veces son
  juegos distintos. En la semilla: "Modern Warfare 2" (2009) / "II" (2022) y
  "Modern Warfare 3" (2011) / "III" (2023); como ambos están, se niega
  (AMBIGUOUS), sin fusión. Si solo uno está registrado (p. ej. "Mega Man X" sin
  "Mega Man 10"), KNOWN o el enlace con la semilla podrían tomar uno por otro.
  Falta una lista de excepciones (dato a aportar por el usuario).

### 3B-10: la equivalencia de numerales bloquea, nunca confirma (2026-12-11, offline, commit `2171524`)
- Decisión del revisor: sin lista de excepciones. KNOWN (`known_releases`) vuelve
  a exigir el nombre normalizado IDÉNTICO; un nombre solo equivalente por el
  numeral consulta a IGDB. El enlace con la semilla por numeral equivalente sigue
  tras el guardia de plataformas existente; si no se cumple, `name_taken`.
- Regla d) escrita en el detector y probada: una coincidencia aproximada aceptada
  por numeral equivalente no es comparable (filtro de comparables), una sola deja
  el anuncio para resolver identidad y en un lote su texto queda sin resolver
  (0 elegibles con una aproximada incluida en R1, con semilla y con registro).
- Tests: Mega Man 10 frente a Mega Man X (no KNOWN, `name_taken`), MWII de IGDB
  frente a la semilla MW2 de PS3/X360 (`name_taken`, sin enlace), Black Ops III
  (enlaza), Hitman III/3 (no KNOWN; enlaza o `name_taken` según plataformas). El
  test del 3B-9 `test_known_accepts_another_form_of_the_numeral` pasa a
  `test_known_does_not_accept_another_form_of_the_numeral`.
- Repetición offline (grabaciones del 3B-8, `output/r3b10/offline/`): igual que el
  3B-9; 0 consultas extra; 120 identidades; R1 4/26/70/9 y 4/25/72/8.
- Riesgo residual aceptado por la regla b): si una semilla de un juego tiene sus
  plataformas dentro de las de otro juego cuyo nombre solo cambia la forma del
  numeral, el enlace ocurre tras IGDB (p. ej. una semilla "Mega Man X" solo en
  Switch y un IGDB "Mega Man 10" en Switch).

### ROB-1: pausa global, parada ante bloqueo y presupuesto (2026-12-11, offline, commit `5374d03`)
- Punto único de paso: `IRequestPacer` (`domain/interfaces/request_pacer.py`) y
  `RequestPacer` (`infrastructure/marketplaces/request_pacer.py`, reloj, sleeper
  y fuente de jitter inyectables). El cliente Playwright lo exige en el
  constructor y toda petición (navegación de la búsqueda y scroll de cada
  página) pasa por `_send`, que primero espera al pacer. Un pacer por
  ejecución, compartido por las búsquedas de candidatos, sus páginas y las de
  comparables; la pausa de páginas es la misma (sin doble pausa).
- Pausa = `request_delay` (mínimo) + jitter uniforme en [0, `request_jitter`],
  antes de cada petición salvo la primera de la ejecución, contada desde la
  última respuesta. Suelo fijo en código `MIN_REQUEST_DELAY_FLOOR` = 2,0 s.
- Valores (`[wallapop]` en los dos TOML de ejemplo y por defecto):
  `request_delay = 4.0`, `request_jitter = 3.0` (4-7 s entre peticiones, ritmo
  de una persona que mira resultados), `max_requests_per_run = 60` (unos 5-7
  min; cubre ~10 búsquedas de 1 página y las de comparables de unos pocos
  lotes; si no alcanza, parada limpia con informe parcial). No existe
  `config.toml` en la raíz: solo se tocaron los ejemplos.
- Resultado de cada petición (`RequestOutcome`): OK (JSON capturado, aunque
  tenga 0 ítems), BLOCKED_HTTP (403/429 en la API o en la navegación),
  BLOCKED_CHALLENGE (URL de la página o de un frame con "captcha" o
  "challenge" en host o ruta; título con "captcha", "just a moment",
  "attention required" o "access denied", quitando antes las palabras
  buscadas), NO_RESPONSE (sin JSON en el timeout) y ERROR (otro estado,
  JSON roto, error del navegador). Solo OK cuenta como resultados.
- Política: BLOCKED_* y NO_RESPONSE → STOPPED_BLOCKED; ERROR → STOPPED_ERROR
  (un error desconocido puede ser un bloqueo disfrazado: se para también);
  presupuesto agotado → STOPPED_BUDGET. Tras la parada el pacer rechaza toda
  petición sin esperar ni reintentar; el orquestador no empieza más búsquedas
  y los lotes ya recibidos se analizan sin red (sus comparables se rechazan).
- Informe: con pacer, sección `RUN STATUS` y `run_status` en el JSON (estado,
  búsqueda donde paró, señal, detalle sin datos de la página, peticiones
  hechas/rechazadas, presupuesto, búsquedas sin hacer). Si no es COMPLETE,
  banner "INFORME PARCIAL", lotes con `[PARCIAL]` y `"partial": true`.
- Códigos de salida: 9 STOPPED_BLOCKED, 10 STOPPED_BUDGET, 11 STOPPED_ERROR
  (prioridad sobre 0, 1 y 6). Resto sin cambios: 2 sin `--confirm-live`,
  3 configuración, 4 objetivo desconocido, 5 límite del plan, 6 fallo del
  marketplace, 7 informe JSON, 8 almacenamiento, 70 interno, 130 cancelado.
- Tests: 4 ficheros nuevos (`test_request_pacer_rob1.py`,
  `test_playwright_client_pacing_rob1.py`, `test_run_stop_rob1.py`,
  `test_pacing_config_rob1.py`), en rojo primero; incluyen un test AST que
  falla si una llamada de navegación del cliente no pasa por `_send` y otro
  que exige que solo el cliente pausado y el legado (no compuesto) hablen con
  Wallapop. Ajustados por el suelo nuevo: los valores de `request_delay` por
  debajo de 2 s en tests de CLI y los clientes falsos (`pacer` en lugar de
  `request_delay`). Benchmarks idénticos (los 4, sin `--write`).

### P-1: primera prueba real supervisada con Wallapop (2026-12-11, sin cambios de código)
- Una sola ejecución live, con visto bueno del usuario: discovery con 2
  búsquedas ("Nintendo Switch" y "PS4"; el modo discovery solo admite
  plataformas, no "lote juegos ..."), 1 página, 20 resultados, pausa 4,0 s +
  jitter 3,0 s, presupuesto 40, costes reales, IGDB activo (credenciales
  presentes), base de datos nueva en `output/`. Salidas solo en `output/p1/`.
- Duración 32 s. **Código de salida 70** ("Internal error while running
  scan."), sin informe en terminal ni JSON.
- Lo que hizo (de su propia base de datos): 3 peticiones a Wallapop (2
  búsquedas y 1 de comparables), todas OK; ningún 403, 429, desafío ni falta
  de respuesta. Estado real COMPLETE (sin parada), presupuesto 3 de 40, 0
  rechazadas, 0 búsquedas sin hacer; el `run_status` se perdió con el informe.
- Ritmo: no hay tiempos por petición en el log. Solo cotas: la segunda
  búsqueda (pausa + carga) duró 7,8 s desde su inicio registrado, dentro de lo
  esperado (pausa 4-7 s).
- Causa del 70, reproducida offline repitiendo las respuestas guardadas de la
  ejecución (sin red): `sys.stdout.write(terminal_report)` lanza
  `UnicodeEncodeError` con la consola en cp1251 por el carácter "≥" del texto
  fijo del informe ("support ≥ 3"). El JSON se escribe después del informe de
  terminal, así que también se pierde. Con salida UTF-8 la repetición termina
  con código 0.
- Recuentos (repetición offline con UTF-8, mismas respuestas, IGDB sin
  credenciales; la base de la ejecución real da lo mismo: 32 ignorados + 5
  desconocidos, 2 ambiguos, 1 identificado): 40 anuncios vistos; IGNORED 37
  (21 hardware, 11 accesorios, 5 sin juego incluido); AMBIGUOUS 2 (1
  multiplataforma, 1 condiciones de venta sin resolver); ELIGIBLE 1 individual
  y 0 lotes; BUY 0, MAYBE 0, SKIP 1 (sobreprecio); tope MAYBE 0.
- IGDB en la ejecución real: 4 consultas (fragmentos de títulos, ninguno era
  un juego), 0 títulos aprendidos, 0 enlazados.
- Hallazgos (sin arreglar):
  1. BLOQUEANTE (ROB): el informe de terminal falla si la salida no es UTF-8
     (consola Windows cp1251 o salida redirigida) y arrastra el JSON: la
     ejecución se pierde entera aunque las búsquedas fueran bien.
  2. IMPORTANTE (ROB): el código 70 no deja la causa sin `--verbose`; un fallo
     tras ejecutar las búsquedas no deja ni el `run_status`.
  3. IMPORTANTE (5): discovery solo busca por plataforma; con 2 búsquedas
     salieron 0 lotes y 37 de 40 anuncios ignorados. Para probar lotes hace
     falta búsqueda por palabras ("lote juegos ...").
  4. MENOR (ROB): sin tiempos por petición en el log no se puede medir la
     pausa real.
  5. MENOR (3E): IGDB gasta consultas en fragmentos que no son juegos (4 de 4
     en esta ejecución).
  6. IMPORTANTE (ROB): la persistencia guarda título y descripción de cada
     anuncio (texto del vendedor, que puede contener datos de contacto);
     revisar frente a la regla de ROB-1 de no guardar datos de vendedores.

### ROB-2: lo que rompió P-1 (2026-12-11, offline, commit `658c897`)
- **Informe**: el JSON se escribe primero (atómico, como antes) y después la
  terminal. La terminal no puede cambiar el código de salida ni lanzar: se
  pasa stdout a UTF-8 con `errors="replace"` si se puede; si no, se sustituye
  lo que su codificación no admite; cualquier otro fallo (también al pintar
  el informe) deja solo un aviso en stderr. El texto fijo del informe es
  ASCII ("support >= 3", "+/-", "via IGDB", "Titulos de lote"); los títulos
  de los anuncios siguen como son.
- **Código 70**: deja siempre `error_trace.txt` junto al JSON (o en
  `output/run-<hora UTC>/` junto a la config si no hay `json_path`) con solo
  tipos de excepción (y su cadena de causas), ficheros (últimas 3 partes de la
  ruta), líneas y funciones; nunca el mensaje de la excepción, argumentos ni
  variables, porque el mensaje puede citar un título, una búsqueda o una
  credencial. Además un JSON mínimo (`internal_error: true`, `error_type`,
  `trace_path`, `run_status` de la ejecución o del pacer) en `json_path` o,
  si el JSON completo ya se escribió o no hay `json_path`, en
  `scan_error.json`: un JSON completo nunca se sustituye por el mínimo. La
  terminal dice dónde está la traza.
- **Enlaces**: el campo real es `web_slug` (formato `texto-número`; 160
  enlaces de R1 y 3-0 lo usan, ninguno es solo el id). Sin `web_slug`: en la
  terminal "URL: no disponible (id X)" y en el JSON `"url": null` (antes
  cadena vacía; `schema_version` sigue en 2). Nunca se construye una dirección
  con el id. **Error de la entrega de P-1**: los 3 enlaces `/item/<id>` que
  di salían de mi repetición, que ponía `web_slug = id`; no eran enlaces
  reales. P-1 no guardó `web_slug`, así que esos enlaces no se pueden
  recuperar sin otra ejecución live.
- **Datos de contacto** (`domain/contact_redaction.py`): se tachan teléfonos
  [TELEFONO], correos [EMAIL] y contactos de mensajería [CONTACTO] en título y
  descripción antes de escribir en la base (observaciones, título provisional
  del catálogo, candidatos no reconocidos, resoluciones de metadatos, lista de
  vigilancia y su migración) y en todo texto del vendedor de los informes.
  Regla: teléfono = 9 dígitos que empiezan por 6-9, juntos o en grupos 3-3-3,
  3-2-2-2 o 2-3-2-2 con un espacio, punto o guion, con +34 o 0034 opcional, y
  sin otro dígito pegado (ni tras un separador); correo = `local@dominio.tld`;
  mensajería = enlaces `wa.me/`, `t.me/`, `telegram.me/` (con o sin https y
  www) y `@usuario` de 3 o más caracteres. No toca precios ("15€", "1.000
  €"), años, códigos (HAC-P-AAAAA, CUSA-12345), números de 4-6 cifras, "lote
  de 12", ids de 10 cifras ni EAN-13. La huella de versión del anuncio se
  sigue calculando con el texto original (el recuento de vistas no cambia).
  Residuos: tres números de 3 cifras seguidos que empiecen por 6-9 ("700 800
  900") se tachan como teléfono; el slug del enlace público lo escribe
  Wallapop a partir del título; los fragmentos que van a IGDB no se tachan
  (IGDB fuera de alcance).
- **Log por petición**: `requests.log` junto al informe, una línea por
  petición (`request=N kind=search|page|comparables at=<UTC> pause=…s
  duration=…s outcome=…`), sin palabras de búsqueda, URLs ni datos de
  anuncios. El `run_status` del JSON trae `pauses` (mín/media/máx/número) y
  `requests`; la terminal, "Pauses between requests: min … s, mean … s, max
  … s (n)". El pacer y su política de parada no cambian (solo miden).
- Repetición offline de P-1 **sin forzar UTF-8** (stdout cp1251), con las
  respuestas guardadas y sin inventar `web_slug`: código 0, JSON completo
  (`run_status` COMPLETE, 3 peticiones), 0 teléfonos y 0 correos en las
  salidas, el único enlace del informe sale "no disponible (id …)".
- Pruebas: 82 nuevas (4 208 → 4 290) (tachado con edge-case-generator, persistencia, CLI
  cp1251/stdout que falla/traza/enlaces/log, tiempos del pacer). Benchmarks
  idénticos sin `--write`; fixtures sin tocar.
- **f) ¿Discovery admite consultas de texto libre? NO.** `discovery_platforms`
  solo acepta plataformas (las consultas son sus nombres) y el modo canónico
  usa juegos del catálogo; "lote juegos …" necesita el bloque 5.
- Destino de los hallazgos de P-1: H1, H2, H4 y la parte de contacto de H6,
  resueltos aquí; H3 → bloque 5; H6 → 3A-3; H5 → 3E.

### 5-1: búsquedas de lotes por texto libre (2026-12-11, offline, commit `ff0638e`)
- **Configuración** (`[[search.lot_searches]]`, solo con `strategy =
  "discovery"`): `text` obligatorio (recortado, espacios colapsados, no
  vacío), `pages` 1-3 (por defecto 1; 3 es el mismo tope que `[wallapop]
  max_pages`: 8 búsquedas × 3 = 24 peticiones, dentro del presupuesto de
  40-60), `platform` opcional (una plataforma concreta; Unknown y las que no
  existen se rechazan). Sin filtro de precio: el cliente solo envía palabras,
  categoría y ubicación, así que no se ofrece. Máximo 20 búsquedas. Textos
  repetidos tras normalizar (mayúsculas y espacios) → error. Misma categoría
  que discovery (consolas y videojuegos, 24200/24203), sin ids nuevos.
- **Cambio de comportamiento**: discovery sin `lot_searches` ni
  `discovery_platforms` ya no busca en toda la categoría; la configuración da
  error ("nothing to search"). El generador de planes lo sigue admitiendo para
  quien lo llame directamente.
- **La etiqueta no es evidencia de plataforma.** Solo vive en
  `SearchQuery.platform_label`; detección, resolución de títulos y
  clasificación no la leen. Test: un lote sin plataforma encontrado con
  "lote juegos switch" (etiqueta Nintendo Switch) sale igual que sin etiqueta
  (títulos sin resolver por `no_platform`, sin preguntar a IGDB). Se mide
  aparte (`searches.platform_hint`, `used: false`): anuncios de búsquedas
  etiquetadas, cuántos no tienen plataforma propia, cuántos resolvería la
  etiqueta y cuántos tienen etiquetas en conflicto.
- **Deduplicación**: un anuncio que sale en varias búsquedas se analiza y se
  guarda una vez (`seen_count` 1); el informe lista en qué búsquedas apareció
  (`searches.repeated_listings` y la sección LOT SEARCHES de la terminal).
  `repeated_listings` de cada búsqueda cuenta los ya vistos antes en la
  ejecución (en otra búsqueda o en otra página de la misma).
- **Orden y presupuesto**: todas las búsquedas de lotes van primero (antes que
  las de plataforma) y los comparables después, en los escáneres. Todas pasan
  por el pacer (tipo SEARCH, páginas PAGE). Un bloqueo en la búsqueda 4 de 8
  → STOPPED_BLOCKED; las búsquedas 5-8 salen `not_run` con 0 peticiones.
- **Enlace guardado**: `listing_observations.url` (columna nueva, añadida con
  `ALTER TABLE` a las bases viejas), el enlace hecho con `web_slug`; sin él,
  NULL, nunca construido con el id. Un NULL posterior no borra un enlace ya
  guardado. También para los comparables.
- **JSON `schema_version` 3**: bloque nuevo `searches` (cada búsqueda con su
  texto, etiqueta, páginas, estado done/failed/not_run, peticiones, anuncios,
  nuevos y repetidos; los anuncios repetidos; la medida de la etiqueta). Las
  consultas de texto libre llevan además `free_text`, `max_pages` y
  `platform_label`. El dorado `metadata_off_report.json` solo cambia en
  `schema_version` (2 → 3) y el bloque `searches` añadido; la terminal dorada
  es idéntica byte a byte.
- **Ejemplo** (`config.discovery.example.toml`): las 8 búsquedas "lote juegos
  ps3/ps4/ps5/xbox 360/xbox one/xbox series/switch/switch 2", 1 página cada
  una, `max_queries = 8`, `discovery_platforms = []` y el comentario de la
  regla de la etiqueta.
- **Simulación offline de 8 búsquedas** (respuestas sintéticas de 18-20
  anuncios, 2 compartidos entre cada pareja vecina, juegos del catálogo):
  8 peticiones de búsqueda + 40 de comparables = 48 de 60, COMPLETE; 156
  anuncios recibidos, 142 únicos, 14 repetidos; etiqueta: 8 de 142 sin
  plataforma propia, los 8 los resolvería la etiqueta, 0 en conflicto.
  Tiempo estimado: 47 pausas × 4-7 s = 188-329 s; con unos 2 s de carga por
  página, 284-425 s (5-7 min). **Para el bloque 6**: las búsquedas cuestan
  poco (1 petición cada una); lo caro son los comparables (2 por lote en la
  simulación) y la caché de comparables solo vive dentro de un escaneo, así
  que el mismo juego puede buscarse otra vez para cada lote.
- El catálogo no tiene juegos de Nintendo Switch 2 (0); sus lotes no se pueden
  valorar hasta que IGDB aprenda títulos. No se inventan.
- Pruebas: 29 nuevas (4 290 → 4 319). Tests existentes reescritos, uno a uno:
  `schema_version` 2 → 3 en 6 aserciones, las claves del informe con
  `searches`, los campos de `SearchQuery` con los 3 nuevos, y el pipeline de
  discovery con 8 respuestas (el ejemplo ahora lanza 8 búsquedas). Benchmarks
  idénticos sin `--write`.

### P-2: segunda prueba real supervisada (2026-12-11, sin cambios de código)
- Una sola ejecución live con el visto bueno del usuario: 3 búsquedas de
  lotes por texto libre (Switch, PS4, PS3; 1 página cada una), pausa 4,0 s +
  0-3 s, presupuesto 60, costes y umbrales reales, IGDB activo, base nueva
  solo con la semilla. Salidas solo en la carpeta de salidas p2, sin versionar.
- Duración 327 s. **Código de salida 1** (no es una parada: COMPLETE, pero un
  aplazamiento de IGDB por presupuesto cuenta como fallo estructurado).
- `run_status`: COMPLETE, 45 peticiones de 60 (3 de búsqueda + 42 de
  comparables), 0 rechazadas, 0 búsquedas sin hacer, todas OK. Sin captcha,
  403, 429 ni falta de respuesta.
- Pausas reales (de la respuesta anterior al inicio de la petición, con el
  trabajo intermedio incluido; corregido en ROB-3, antes ponía "de inicio a
  inicio"): mínima 4,22 s, media 5,97 s, máxima 19,15 s (44); la máxima es la
  espera entre la última búsqueda y el primer comparable, con el trabajo de
  IGDB en medio. Duración por petición:
  búsqueda 1,16 / 2,89 / 6,26 s (mín/media/máx), comparables 0,93 / 1,09 /
  1,57 s.
- Búsquedas: 20 anuncios cada una, todos nuevos; 0 repetidos entre búsquedas.
  Etiqueta (medida, sin usar): 2 de 60 sin plataforma propia, los 2 los
  resolvería la etiqueta, 0 en conflicto.
- Recuentos: 60 únicos; IGNORED 14 (no_included_game 10,
  unsupported_hardware 4); AMBIGUOUS 38 (unresolved_sale_terms 15,
  unsupported_edition 12, ambiguous_multiplatform 10,
  contextual_reference_only 1); ELIGIBLE 8 lotes y 0 individuales; BUY 0,
  MAYBE 0, SKIP 8 (overpriced_lot 3, low_aggregate_confidence 5); tope MAYBE
  0.
- IGDB: 20 de 20 consultas, 8 títulos aprendidos y 5 enlazados con la
  semilla (todos de Switch: el presupuesto se agotó en la primera búsqueda),
  6 sin resultado, 1 nombre ya ocupado, 185 aplazados por presupuesto, sin
  avisos.
- Enlaces: los 8 lotes con URL en el JSON; en la base, 613 observaciones con
  enlace y 0 con NULL. Los IGNORED y AMBIGUOUS no llevan campo de enlace en
  el JSON.
- Calibración conocida frente al bot: GTA V PS4 15,00 (calibración ~11,50) y
  DKC 30,00 (~27,50, apoyo bajo); SMO, SMM y Mirage no aparecieron.
- Hallazgos (sin arreglar):
  1. IMPORTANTE (3E): el presupuesto de IGDB (20) se gasta entero en la
     primera búsqueda; 185 títulos aplazados y los lotes de PS4 y PS3 se
     valoran solo con la semilla.
  2. IMPORTANTE (3A-3): las listas sin guion no se leen como títulos; en un
     lote de 24 juegos, 12 líneas con juegos quedan como contenido
     desconocido y no llegan a IGDB ("X y Y" en una línea, tampoco).
  3. IMPORTANTE (3D): un lote valorado con parte de sus juegos sale SKIP
     "overpriced_lot" o "low_aggregate_confidence" sin decir que faltan
     juegos (7 de 24, 13 de 20, 4 de 6); el margen real no se conoce.
  4. IMPORTANTE (ROB): código 1 en una ejecución COMPLETE sin bloqueo, por un
     aplazamiento de IGDB por presupuesto contado como fallo.
  5. MENOR (3A-3): la línea del título y la de presentación del anuncio
     cuentan como contenido desconocido.
  6. MENOR (5): AMBIGUOUS e IGNORED sin enlace en el JSON (la base sí lo
     guarda), y el JSON no dice en qué búsqueda salió cada anuncio cuando
     salió en una sola.
  7. MENOR (3E): 6 de 20 consultas sin resultado por nombres en español o
     abreviados; en la cola esperan fragmentos que no son juegos.
  8. MENOR (precio, 7-0): precios de PS4 por encima de la calibración
     (GTA V 15,00 frente a ~11,50) y juegos con apoyo bajo (6-9
     observaciones) con confianza 0,2-0,4.
  9. MENOR (ROB): la "pausa" del log mide desde la respuesta anterior hasta el
     inicio de la petición e incluye el trabajo entre peticiones (corregido:
     antes ponía "de inicio a inicio"; el código y el test de ROB-1 siempre
     midieron desde la respuesta).
- Asignación de los hallazgos (revisión de P-2, 2026-12-13): 1, 4, 6 y 9
  resueltos en ROB-3; 2 y 5 → 3A-3; 3 → 3D; 7 → 3E; 8 → 7-0 (auditoría de
  precios, ver sección 9).

### ROB-3: presupuesto de IGDB repartido, aviso en vez de fallo y procedencia en el JSON (2026-12-13, offline, commit `1d8973f`)
- **Presupuesto (a).** Títulos de lote: 150 por ejecución y 25 por anuncio
  (antes 20 y 15); mínimo 1, máximos 300 y 50, y por anuncio ≤ por ejecución.
  El repo no documenta el límite de 4 req/s de IGDB; el código espacia las
  peticiones 0,3 s (≤ 3,33 req/s). En P-2 cada consulta costó unos 0,6-0,75 s,
  así que 150 son unos 90-115 s y 300 unos 3-4 min. El tope del proveedor es
  ahora `max_queries_per_scan` + `lot_titles_per_run` (20 + 150): los títulos
  de lote ya no dejan sin consultas a los anuncios individuales.
- **Reparto (b), determinista.**
  1. Lo gratis no gasta cupo: sin plataforma, demasiado corto, conocido en el
     registro o en caché; un título repetido en dos lotes cuenta una vez.
  2. Orden: menos títulos pendientes primero; a igualdad, orden de llegada.
  3. Turnos: una consulta por lote y turno, sin pasar del máximo por anuncio,
     hasta repartir el presupuesto; cada lote pregunta en el orden del texto.
  4. Remanente común: el cupo que un lote no usa vuelve, igual que el de un
     lote planificado que nunca se pregunta; cualquier lote que agote su cupo
     puede tirar del remanente.
  La estimación no llama al detector: cada lote se sigue detectando en su
  turno y aprovecha lo aprendido por los anteriores (por eso el escenario
  "sufficient" de la simulación sale idéntico).
- **Por búsqueda (c).** JSON (`searches[*].igdb`) y terminal: consultas,
  aprendidos, enlazados, no encontrados y aplazados; un lote cuenta para la
  primera búsqueda que lo encontró.
- **Código de salida (d).** Agotar IGDB (por ejecución, por anuncio o el tope
  del proveedor, también en anuncios individuales) es un aviso: "N titulos
  aplazados por presupuesto de IGDB" en `warnings` del JSON y en el terminal,
  con código 0. Credenciales rechazadas y otros errores del proveedor siguen
  siendo fallo estructurado (1). Tabla final:
  | Código | Cuándo |
  |---|---|
  | 0 | completa sin fallos estructurados (aunque se agote IGDB: aviso) |
  | 1 | fallos estructurados (consulta, anuncio, enrutado, individual, lote, análisis) |
  | 2 | sin `--confirm-live` |
  | 3 | configuración |
  | 4 | objetivo desconocido |
  | 5 | límite del plan |
  | 6 | fallo del marketplace |
  | 7 | informe JSON |
  | 8 | almacenamiento de observaciones |
  | 9 / 10 / 11 | parada por bloqueo / por presupuesto / por error (prioridad) |
  | 70 | error interno |
  | 130 | interrumpido |
- **JSON (e).** `schema_version` 4: `url` (o null) y `searches` (lista,
  aunque sea una) en todos los anuncios (individuales, lotes, IGNORED y
  AMBIGUOUS), `igdb` por búsqueda y `warnings`. Dorado JSON actualizado solo en
  eso; el dorado del terminal no cambia ni un byte.
- **Log (f).** `slept=…`: lo que el pacer durmió de verdad; el resumen de
  pausas lo usa. Solo medida: la espera y la política de parada no cambian.
- **Replay offline de P-2** (60 candidatos de una copia de la base de P-2,
  IGDB falso que responde "no encontrado", sin red; solo reparto, sin
  valoraciones). Consultas / títulos aplazados / lotes con todos sus títulos
  preguntados:
  | Búsqueda (lotes con títulos) | Viejo 20/15 | Nuevo 20/15 | Nuevo 150/25 |
  |---|---|---|---|
  | Switch (15) | 20 / 25 / 8 | 9 / 39 / 4 | 42 / 2 / 14 |
  | PS4 (16) | 0 / 77 / 2 | 6 / 70 / 2 | 54 / 9 / 14 |
  | PS3 (16) | 0 / 84 / 3 | 5 / 78 / 5 | 54 / 23 / 12 |
  | Total (47) | 20 / 186 / 13 | 20 / 187 / 11 | 150 / 34 / 40 |
- **Simulación de títulos.** "off" y "sufficient" (1000/200) idénticos; "small"
  (20/15) cambia porque el reparto justo cambia qué títulos se preguntan con
  20 consultas (aplazados 221 → 240, aprendidos 10 → 8, enlazados 0 → 3, lotes
  elegibles 12 → 13, con tope MAYBE 10 → 11, limpios 2 = 2, ningún lote limpio
  con títulos sin resolver). Regenerado con `--write` solo ese fichero, con la
  aprobación del revisor; los otros tres benchmarks, idénticos sin `--write`.
- Tests: 22 nuevos (reparto en 3 búsquedas, máximo por anuncio, determinismo,
  prioridad, lo conocido y en caché a coste 0, cupo devuelto, tope del
  proveedor como aplazamiento, agotar → 0 + aviso también en individuales,
  credenciales rechazadas → 1, `url`/`searches` en AMBIGUOUS/IGNORED con null,
  `slept` en log y resumen, mínimos y máximos de configuración). Aserciones
  existentes reescritas una a una y justificadas (esquema 4, campos nuevos,
  `slept=`, valores por defecto 150/25); ninguna borrada ni saltada.

### 7-1: método "undercut_cheapest", la regla de precio del usuario (2026-12-13, offline, commits `56bb252` y `b8eb9db`)
- **Regla del usuario, literal** (hoja de revisión 7-1, 2026-12-13, viendo los
  anuncios): "miro el más barato; si está solo y por debajo del resto es una
  ganga puntual y no me fío, miro el siguiente; me pongo a ese precio, o 0,50
  por debajo si hay 3 o más a ese precio". (La versión anterior, "suelo buscar
  el más barato… si hay muchos le bajo 0,5", no bastaba: ningún K cumplía.)
- **Referencias de la hoja** (fuente en el fixture): GTA V PS4 11,50-12
  (medio 11,75; la de 9-9,50 era de memoria y queda `superseded`), Splatoon 3
  ~20, Pokémon Sword 22-23 (medio 22,50), FIFA 22 Legacy 4; los demás
  controles, el valor que el usuario dio por bueno en P-2 (SMBW 32, MK8D 30,
  Minecraft 15, EA FC 24 5, FIFA 20/21 3/5). DKC sin referencia (sus 24,50 eran
  solo cartucho).
- **Fixture** `tests/fixtures/real_listings/p2_price_audit.json`: los 182
  comparables aceptados en P-2 para los 12 juegos de 7-0, ids `p2-NNN`,
  descripciones tachadas, etiqueta r3 (sí / no / ?) con motivo; GTA V
  confirmado por el usuario; las 6 etiquetas de controles que faltaban, en 7-1.
  El método typical reproduce los 12 precios de P-2.
- **Variantes** (K = 3, tolerancia max(10 %, 1 €)):
  | Variante | Ancla | Fallos | Error total |
  |---|---|---|---|
  | V1 | el más barato | 2 (por debajo) | 11,77 |
  | V4 | V1 ignorando el más barato si está solo | 3 (por encima) | 11,16 |
  | **V5a** | V4 sin los anuncios que dicen "sin caja" | **0** | **6,26** |
  | V5b | V5a sin cartucho/tarjeta sin palabra de caja | 3 (por encima) | 11,16 |
  Empate 0,01 y 0,10 dan lo mismo; se elige 0,10 (29,99 y 30 son el mismo
  precio para una persona). Con menos de 2 en el conjunto del ancla, se usa el
  único con confianza baja (fallback).
- **Barrido de K con V5a** (benchmark `price_rule`, `p2_price_rule_metrics.json`):
  K 2 → 2 fallos (FIFA 21 y 22, por debajo), error 7,26; **K 3 → 0 fallos,
  6,26**; K 4 → 0 fallos, 4,26. K = 3 porque es la regla del usuario ("3 o
  más"); K = 4 daba menos error y se descarta por eso. Precios con K 3: GTA V
  12,00 · DKC 28,00 · Spider-Man 13,00 · SMBW 29,99 · MK8D 29,50 · Splatoon
  20,00 · Pokémon 22,50 · Minecraft 14,50 · EA FC 4,50 · FIFA 20/21/22
  2,50/4,00/3,00. Ninguno sube respecto al typical.
- **Diseño.** Dominio puro (`domain/value_objects/undercut_price.py`, Decimal):
  conjunto del ancla = comparables limpios (mismo corte de basura y valla de
  Tukey que typical) que no dicen un riesgo de estado (léxico `CONDITION_RISK`;
  "cartucho" o "formato tarjeta" solos no lo son); ancla = el segundo más
  barato; n_ancla = precios a ±0,10 del ancla; con n_ancla ≥ K se baja 0,50;
  suelo = corte de basura y 0,01. Propiedad (casos generados con semilla): el
  precio nunca supera el segundo precio más barato del conjunto del ancla.
  Confianza = la de siempre × (1 − distancia relativa ancla-mediana), con tope
  0,29 (VERY_LOW) si el conjunto tiene menos de 4 o hay fallback.
- **Sin doble descuento**: con este método `quick_sale_discount_per_item` debe
  ser "0.00" en todas las monedas (error de configuración si no); K y el paso
  hay que elegirlos explícitamente. "typical" intacto como opción; el valor
  por defecto del código sigue siendo la mediana.
- **Léxico**: `CONDITION_RISK` + "sin carcasa/estuche/funda" y "no
  tiene/tengo/lleva/trae (la|su) caja/carátula/carcasa" (no cuando se niega un
  daño: "no tiene la caja golpeada"). Decisión del revisor (opción A): el
  filtro de comparables también rechaza ya esos anuncios (regla 3A-2 c); en
  el fixture, p2-111 y p2-115 de Pokémon (test que lo fija); precios iguales
  (typical 24,90, undercut 22,50). `comparable_recall`, extracción, candidatos
  de título y simulación de títulos: idénticos.
- **Informe**: línea "Price method" en la cabecera y "Price rule" por juego de
  lote y por anuncio individual (ancla, el más barato ignorado, n_ancla, K,
  igualo/bajo, conjunto, excluidos, muestra pequeña, fallback, confianza); JSON
  `schema_version` 5 con `price_rule` (null con otros métodos). Dorado JSON:
  solo `schema_version` y `"price_rule": null` del anuncio individual; el de
  terminal, idéntico.
- **Impacto en los 8 lotes ELIGIBLE de P-2** (offline, comparables guardados;
  con la config anterior se reproducen los 8): valor 57,90→51,00,
  115,50→107,49, 42,00→37,48, 79,00→69,49, 21,75→18,80, 18,00→16,50,
  10,00→8,50, 113,15→84,99; los 8 SKIP antes y después (uno pasa de
  "sobreprecio" a "confianza baja"); ninguno BUY.
- **R1**: clasificación (repetición offline de IGDB del 3B-10) idéntica a
  `f8a09f3` en las dos pasadas, fila por fila: 4/26/70/9 y 4/25/72/8 (limpios /
  tope MAYBE / AMBIGUOUS / IGNORED); las frases nuevas no aparecen en ningún
  anuncio de R1. Ningún lote ELIGIBLE de R1 tiene todos sus juegos con
  comparables guardados (8 tienen alguno: GTA V, Spider-Man, Minecraft, DKC,
  EA FC 24, SMBW, FIFA 22, MK8D), así que no se puede revalorar un lote
  entero; por juego, los mismos cambios que en P-2. Ninguno puede salir BUY
  con contenido pendiente (invariante en `LotOpportunity`, sin cambios).
- **Revisión** (code-review): 1 importante (el cambio del filtro, resuelto con
  la opción A) y 7 menores arreglados con test (frase que niega un daño,
  resumen del estimador, mensaje de `low_junk_ratio`, sin EUR fijo en la
  cabecera, `price_rule` en anuncios individuales, plantillas que documentan
  typical, regla calculada una vez por estimación).
- **Limitación**: con las palabras de daño anteriores al 7-1 ("rota",
  "rayada"), "no tiene la caja rota" sigue marcando riesgo (comportamiento del
  léxico desde 3A-2, sin cambiar).

### 7-0: auditoría offline de precios con los comparables de P-2 (2026-12-13, sin cambios de código)
- Sobre una copia de la base de P-2 (la original intacta, mismo SHA-256);
  scripts, etiquetas y tablas con títulos solo en la carpeta de salidas a70,
  sin versionar. Ninguna llamada live.
- **Camino del precio.** Consulta de comparables = nombre canónico + plataforma
  (p. ej. "Grand Theft Auto V PS4"), sin categoría; el cliente no envía
  parámetro de orden (orden por defecto de Wallapop, por relevancia); 1 página
  (`max_pages = 1`, ~40 anuncios). La base guarda solo los comparables
  ACEPTADOS: los rechazados por el filtro y las respuestas en bruto no se
  guardaron, así que su motivo de rechazo no se puede reconstruir. Estimador:
  corte de basura < 0,5 × mediana, valla de Tukey superior (Q3 + 1,5·IQR,
  cuantiles de `statistics.quantiles` n=100), ventanas ±max(5 %, 0,50 €), el
  grupo más barato con apoyo ≥ 3 (`cheapest_supported`) y su mediana. La
  reconstrucción da exactamente el precio, las observaciones usadas y los
  atípicos del JSON de P-2 en los 12 juegos.
- **Juegos.** 3 auditados (GTA V PS4, DKC Tropical Freeze Switch, Spider-Man
  PS4) y 9 controles (SMB Wonder, MK8 Deluxe, Splatoon 3, Pokémon Sword,
  Minecraft Switch, EA FC 24 Switch, FIFA 20/21/22 Legacy). La lista del
  usuario tiene 9 controles, no 10.
- **Etiquetas de verdad** (criterio r3: válido, no válido sin caja, dudoso por
  formato ambiguo, región o edición) de los aceptados de los 3 auditados y de
  SMB Wonder, MK8 Deluxe y Pokémon Sword: GTA V 17 válidos y 2 dudosos; DKC 8 y
  2; Spider-Man 5 y 1; SMB Wonder 23 y 3; MK8 Deluxe 17 y 6; Pokémon Sword 6
  válidos, 2 dudosos y 2 no válidos (solo cartucho).
- **Diagnóstico.**
  - GTA V PS4 (bot 15,00; usuario 9,50-10,00): causa principal (D), distancia
    entre precio pedido y precio de venta: muestra limpia de 17 válidos con 10
    a 15 € y solo 1 a ≤ 10 €. Secundaria (B): el grupo barato de 12 € tiene 2
    anuncios y se queda a uno del apoyo 3; el 2026-12-05, con la misma consulta,
    tenía 4 y el típico salía 12,00. Contaminación (A) nula: los 2 dudosos no
    mueven el resultado. (E) no.
  - DKC Switch (bot 30,00; usuario ~25,00): (B) y (C): el grupo de 28 € tiene 2
    anuncios (el 2026-12-05 tenía 4 y salía 28,00) y la muestra es pequeña (10
    aceptados frente a 25 válidos el 2026-12-05 con la consulta sin dos puntos
    ni "Nintendo"; hipótesis no verificable sin los rechazados). (D): ningún
    válido a ≤ 25 € ni ahora ni el 2026-12-05 (los de 20-25 eran solo
    cartucho): queda por confirmar si la referencia del usuario es con caja.
  - Spider-Man PS4 (bot 15,00, sin referencia): (C), muestra de 6 con apoyo 3
    justo; ningún comparable de otra identidad aceptado.
  - Controles: el precio actual se apoya en grupos claros; quitar los dudosos
    SUBE MK8 Deluxe de 30,00 a 35,00 (los cartuchos sueltos baratos sostienen
    el 30,00) y Pokémon Sword de 24,90 a 26,45.
- **Contrafactuales** (i solo válidos; ii apoyo 2; iii Q1 de los válidos; iv
  ventana ±max(8 %, 1 €); v min(actual, Q1 de los limpios), que nunca sube). En
  los auditados, error frente a la referencia; en los controles, cambio frente
  al actual (sin etiquetar, i = actual e iii usa todos los aceptados):
  | Juego | Ref. | Actual | i | ii | iii | iv | v |
  |---|---|---|---|---|---|---|---|
  | GTA V PS4 | 9,75 | 15,00 (+54 %) | 15,00 (+54 %) | 12,00 (+23 %) | 13,50 (+38 %) | 12,00 (+23 %) | 13,25 (+36 %) |
  | DKC Switch | 25,00 | 30,00 (+20 %) | 30,00 (+20 %) | 28,00 (+12 %) | 28,50 (+14 %) | 30,00 (+20 %) | 28,00 (+12 %) |
  | Spider-Man PS4 | - | 15,00 | 15,00 | 15,00 | 11,50 | 15,00 | 12,25 |
  | SMB Wonder | 32,00 | 32,00 | 32,00 | 32,00 | 33,00 (+3 %) | 32,00 | 32,00 |
  | MK8 Deluxe | 30,00 | 30,00 | 35,00 (+17 %) | 30,00 | 34,97 (+17 %) | 30,00 | 30,00 |
  | Splatoon 3 | 23,50 | 23,50 | 23,50 | 22,50 (-4 %) | 24,50 (+4 %) | 23,50 | 23,50 |
  | Pokémon Sword | 24,90 | 24,90 | 26,45 (+6 %) | 20,00 (-20 %) | 23,68 (-5 %) | 24,45 (-2 %) | 21,88 (-12 %) |
  | Minecraft Switch | 15,00 | 15,00 | 15,00 | 15,00 | 15,00 | 15,00 | 15,00 |
  | EA FC 24 Switch | 5,00 | 5,00 | 5,00 | 5,00 | 5,25 (+5 %) | 5,00 | 5,00 |
  | FIFA 20 Legacy | 3,00 | 3,00 | 3,00 | 3,00 | 3,00 | 3,00 | 3,00 |
  | FIFA 21 Legacy | 5,00 | 5,00 | 5,00 | 4,00 (-20 %) | 4,99 | 4,00 (-20 %) | 4,99 |
  | FIFA 22 Legacy | 5,00 | 5,00 | 5,00 | 3,00 (-40 %) | 4,00 (-20 %) | 3,50 (-30 %) | 4,00 (-20 %) |
  Ninguna variante cumple el criterio (auditados a ±10 % de la referencia y
  controles a ±10 % de su valor); tampoco ventanas de 8-10 %, P10 ni
  combinaciones probadas. Lo más cerca: apoyo 2 (GTA V +23 %, DKC +12 %), que
  rompe Pokémon Sword y FIFA 21/22.
- **Recomendación para 7-1 (sin implementar).**
  1. No cambiar el estimador sobre precios pedidos por sí solo: ninguna regla
     arregla GTA V sin hundir los controles baratos, y filtrar más estricto
     puede SUBIR precios (MK8 Deluxe).
  2. Representar (D) con un descuento de liquidez configurable, a 0 por
     defecto, calibrado solo con ventas reales del usuario: para 20-30
     juegos, precio de venta real, fecha y días hasta vender, junto con lo que
     el bot veía ese día (típico, Q1, mínimo, apoyo, tamaño de la muestra).
     Con GTA V (-35 %), DKC (-17 %) y los controles (~0 %) un descuento
     uniforme no sirve: hace falta ver qué variable lo explica antes de
     fijarlo.
  3. Mientras tanto, como protección contra BUY falsos y sin que nada suba:
     precio de referencia del usuario por juego (dato del usuario, nunca
     inventado), usado como tope: min(típico, referencia).
  4. Para (B) y (C): guardar en la carpeta de salidas, sin datos de vendedores,
     los comparables rechazados con su motivo y el tamaño de la página, para
     poder auditar el filtro y la consulta; medir si la consulta sin dos
     puntos y con "Switch" en vez de "Nintendo Switch" amplía la muestra.
  5. Fixture para fijarlo con tests: comparables de P-2 de los 12 juegos con
     precio, título, descripción tachada y etiqueta de verdad, con ids
     sintéticos y sin URLs ni datos de vendedores, más las referencias del
     usuario.
  Riesgos: cualquier cambio de regla debe probarse con la condición de que
  ningún juego suba de precio; el apoyo cuenta anuncios, no vendedores (en
  Pokémon Sword hay 3 anuncios con la misma descripción a 24,90-26,90, quizá
  de un mismo vendedor, y la política de privacidad impide guardar el
  vendedor).

### 3A-3a: listas sin viñeta, varios juegos por línea y copias (2026-12-14, offline, commits `88d4b5e`, `167f2fd` y `e0c448f`)
- **Objetivo**: hallazgos 2 y 5 de P-2. Solo cambia el extractor de
  candidatos a título (`title_candidates.py`) y, en `sale_terms.py`, que
  "Juego repetido" deje la copia extra como contenido desconocido. Sin
  cambios en economía, precio, reglas de IGDB, alias, scraping ni tachado.
- **Fixture** `tests/fixtures/real_listings/p2_lot_texts.json`: R1 no tenía
  casos suficientes (3 bloques sin viñeta, 1 línea con varios juegos, 0
  copias). 54 lotes de P-2 (`p2l-NNN`), etiquetados línea a línea: 373
  líneas de juego (376 títulos), 186 "no es juego" con motivo y 19 dudas
  (fuera del cálculo). Tachado de contacto y "[UBICACION]"; 0 ids reales,
  URLs, teléfonos, correos o datos de vendedor.
- **Reglas** (el extractor solo produce candidatos; nunca decide):
  - Viñetas nuevas: "1-"/"1 -" (con espacio: "1-2-Switch" es un título),
    "–", "·", "|" y emojis de viñeta (✅ ✔ ☑ ▪ ► ➡ 👉 🔹 ⭐…); los pictogramas
    que abren frases (📦 📸 ⚡ 💬 🎮 💥 🏷 ✈) no lo son. En una línea: `, + ; | · •`
    y un guion con espacios antes de una nota; una nota bloqueante ("Village
    - NO INCLUIDO") anula su elemento.
  - Bloque sin viñeta: ≥ 3 líneas seguidas, ≤ 8 palabras (el 98 % de las
    líneas de juego del fixture), sin puntuación de frase y que el texto de
    venta lee como contenido (conocido, desconocido o conflicto de
    identidad). Lo rompen una línea vacía, una con viñeta, ruido, venta,
    recuento, contexto, riesgo y exclusión. Solo si el título del anuncio
    anuncia un lote; una palabra sola en la primera línea es un encabezado.
  - Varios juegos: prefijo + 2 o más numerales de UN tipo (árabes, años de 4
    cifras, romanos o 2Kxx) → un título por numeral. No se separan nombres
    ("Mario y Sonic", "Pokémon X y Y"), tipos mezclados ("Battlefield 1, 4 y
    V") ni numerales en palabras ("Toy Story 2 y tres").
  - Copias: "x 2", "x2", "2x", "(2 copias)", "2 unidades" → `copies` del
    candidato, fuera del título ("Mega Man X2" no es un multiplicador). El
    pipeline ya valora N unidades con esas formas. "repetido" sin número →
    2 copias en el candidato, pero la copia extra queda como contenido
    desconocido (tope MAYBE).
  - Precedencia: EXCLUSION, CONDITION_RISK, IDENTITY_CONFLICT y
    COUNT_CONFLICT van antes que la lectura de listas. Exclusión, riesgo y
    conflicto de conteo nunca se leen; un conflicto de identidad sigue
    bloqueando el lote y su texto puede dar candidato, como antes. La
    lectura nueva nunca cambia la clase de un fragmento.
- **Medidas** (fixture de P-2, antes → después):
  | Grupo | Precisión | Recall |
  |---|---|---|
  | Total | 0,925 → 0,934 | 0,841 → 0,970 |
  | Con viñeta | 0,925 → 0,930 | 0,945 → 0,966 |
  | Sin viñeta (26) | — → 1,0 | 0 → 1,0 |
  | Símbolo/emoji | — → 0,75 | 0 → 1,0 |
  | Varios juegos (6) | — → 1,0 | 0 → 1,0 |
  | Copias (1) | — → 1,0 | 0 → 1,0 |
  - Benchmark de R1 (`title_candidates`): 0 textos "no es juego" como
    título antes y después; recall de títulos reales 0,962 → 0,972 (278 →
    281); 358 → 361 candidatos.
  - R1, marcador de dos pasadas con las grabaciones de 3B-10: idéntico
    (4/26/70/9 y 4/25/72/8, 203 llamadas); los 3 títulos nuevos cuentan como
    "no consultados".
  - Replay de P-2 con IGDB falso: lotes con candidatos 40 → 43; p2l-019 (24
    juegos de PS4) 0 → 16 candidatos (14 correctos, 2 dudas); p2l-016 0 →
    2, p2l-052 1 → 3, p2l-053 0 → 4; "fifa 10 x 2" → "fifa 10" con 2 copias.
  - Coste en IGDB: sin tope 156 → 173 consultas; con 150/25, 146 → 148
    consultas y 13 → 30 títulos aplazados. Ninguna consulta nueva viene de
    una línea "no es juego"; 1 nota de embalaje ("carátula y folleto
    interior") y 2 dudas.
- **`title_resolution_simulation` regenerada, aprobada por el revisor**: su
  "IGDB perfecto" responde a los títulos clase a de R1, así que aprende los
  3 títulos nuevos. r1-075 pasa de 6 a 8 juegos y de 7 a 5 extras y sigue
  ELIGIBLE con tope MAYBE; lotes al resolvedor 79 → 80, aprendidos 136 →
  139, aplazados con el presupuesto por defecto 240 → 243. Nada más cambia.
  `comparable_recall`, `extraction` y `price_rule`, idénticos.
- **Test intermitente arreglado** (`88d4b5e`): el control de "sin texto del
  vendedor" buscaba "600" y un UUID aleatorio lo contenía a veces. Ahora los
  ids aprendidos son fijos (uno con "600" a propósito) y se busca el teléfono
  en cualquier grafía y las palabras del vendedor; con el control antiguo y
  ese UUID el test fallaba.
- Revisión (code-review): 4 menores, corregidos con tests ("x 0" pegado al
  título, copias tras un guion, coma con numerales de otro tipo, líneas
  largas).

## 5. Decisiones de producto
- **Precio de mercado (7-1, decisiones del usuario y del revisor del
  2026-12-13)**: la verdad la tienen los anuncios ancla y la decide el
  usuario; método de las plantillas "undercut_cheapest" con K = 3 (su regla,
  aunque K = 4 diera menos error), paso 0,50, empate 0,10 y rebaja de venta
  rápida 0 (sin doble descuento). Un anuncio que dice ir sin caja no es
  comparable ni cuenta para el ancla (opción A).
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
- **Catálogo que crece con IGDB (bloque 3B, decisiones del usuario del
  2026-12-06, tras el diagnóstico 3B-0)**:
  1. Enlace con la semilla: SÍ, solo si hay un único juego local con el mismo
     nombre exacto, sin referencia de IGDB y con plataformas que sean
     subconjunto de las del candidato.
  2. Alias de IGDB: SÍ, con filtro: fuera los de 3 caracteres o menos, los solo
     numéricos, los que coinciden con un nombre de plataforma o con una palabra
     genérica ("collection", "edition", "remastered", "deluxe"…) y los que chocan
     con otra identidad.
  3. Mismo nombre con varias versiones en la plataforma → sigue DESCONOCIDO.
  4. Presupuesto de búsquedas: 20 por ejecución y 15 por anuncio, configurables.
     En el 3B-4, una ejecución de "calentamiento" con más presupuesto.
  5. Respuestas reales de IGDB como fixtures: solo campos mínimos (id, name,
     alternative_names, platforms, game_type) y solo de los juegos que usan los
     tests (pendiente: el usuario confirma si el repositorio es público).
  6. Orden: 3B-1 → 3B-4, después 3A-3, 3E, 3D y 3C.
  7. r1-022 ("Call of Duty WWII -> ... no me funciona bien") → deuda del 3D.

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
- 3A-3a → ROB (sin fecha): un error de IGDB en una sola consulta (no de
  credenciales) hace que el planificador (`ScheduledMetadataProvider`) deje
  IGDB "no disponible" el resto de la ejecución. Distinguir el error
  transitorio (aplazar ese título) del de credenciales o de servicio (parar
  IGDB). Visto en el replay de 3A-3a.
- 3A-3a → 3A-3b: (i) una línea con varios juegos ("FIFA 20 y 23") sigue
  bloqueando el lote aunque IGDB aprenda sus títulos (el texto de venta lee
  el "23" sobrante como desconocido); (ii) la numeración "1-" en el texto de
  venta sigue siendo conflicto de identidad; (iii) notas de embalaje tras
  dos puntos ("carátula y folleto interior"); (iv) la línea de presentación
  ("Vendo lote de…") sigue como contenido desconocido.
- 3A-3a → 3D: "repetido" sin número deja la copia extra como contenido
  desconocido (tope MAYBE); su multiplicidad no se valora.
- 7-1, para P-3 (sin implementar ni llamar live): los comparables vienen
  ordenados por relevancia y de 1 página, así que el más barato real puede no
  aparecer; medir en P-3 si ordenar por precio ascendente mejora el ancla.
- 7-1 → 3D: "sin caja" en los propios lotes (un lote cuyos juegos van sin
  caja) con su propia ancla, en vez de quedar bloqueado; hoy esas frases lo
  dejan AMBIGUOUS.
- 7-1, revisión: "no tiene la caja rota" marca riesgo por la palabra "rota"
  (léxico desde 3A-2); una negación de daño general queda para el 3D.
- ROB-3, revisión (menores): (i) el aviso "Listing platform lookup failed"
  puede salir dos veces por lote (la estimación del reparto y el turno del
  lote consultan las plataformas del anuncio); (ii) la lógica de "títulos
  gratis" está duplicada entre `_free` y `_resolve` del resolvedor; (iii) una
  vez agotado el tope del proveedor, todo aplazamiento posterior de la
  ejecución se marca con motivo "budget" hasta el final.
- Para el 3E (de la revisión del 3B-10): (i) enlace con la semilla por numeral
  equivalente solo si IGDB tiene el nombre de la semilla como nombre
  alternativo; (ii) recall de la selección exacta de IGDB ("black ops 3" →
  `not_found`).
- ROB-1, revisión: el cliente legado httpx (`marketplaces/wallapop/client.py`)
  no pasa por el pacer (no se compone; un test lo impide); `debug_response_dir`
  del cliente Playwright puede guardar respuestas con datos de vendedores
  (la composición pasa siempre `None`). Las señales de desafío son genéricas:
  si P-1 para con BLOCKED_CHALLENGE, revisar el detalle (host y ruta o marcador
  del título) antes de tocar nada.
- Candidatos a título (3B-1), límites documentados en `docs/lexicon/README.md`:
  un título sin marcador de lista no sale (10 de los 289 títulos reales de R1:
  r1-001, r1-031 ×3, r1-075 ×2, r1-103 ×2, r1-106 ×2); un título que contiene
  una plataforma la pierde ("Wii Sports" → "sports"); uno con "juego" dentro no
  sale ("Juego de Tronos"); r1-070 "Grand Theft Auto V" en la línea de Xbox One
  no sale porque es un juego detectado (multiplataforma, 3C). Separador: una
  frase que acaba justo en "Bros.", "Dr.", "Vol."… o "fijo.Envío" (sin espacio
  y con mayúscula) no se parte.
- Migración 3B-2: los juegos que B09 aprendió de IGDB antes del 3B-2 quedan
  como `source='seed'` y sin `learned_at` (su referencia de IGDB sí está).
- 3B-5: el extractor sigue quitando la plataforma del título ("Monopoly para
  Nintendo Switch" → "monopoly"); el arreglo 1 hace seguro el caso Monopoly.
  Respuestas de IGDB cacheadas antes del 3B-5 no tienen fecha: un título de lote
  que las lea sale `unreleased` hasta que caduquen (lado seguro). B09 guarda los
  alias de IGDB sin filtrar (nombres en clave, `.exe`). La fusión de un port con
  su padre sube un solo nivel. La fecha es la de primer lanzamiento del juego,
  no la de esa plataforma.
- Truncado (3B-2): una consulta de IGDB con ≥50 filas queda AMBIGUOUS 7 días;
  B09 tampoco la reintenta hasta entonces.
- `known_releases` recorre todas las releases de la plataforma por título;
  suficiente con el catálogo actual.
- r1-022 ("Call of Duty WWII -> Este juego es el único que no me funciona
  bien…"): riesgo por juego, deuda del 3D (decisión del usuario).
- r1-030 (3B-3): "algo dañadas las carátulas y las cajas" y "(carátula falsa)"
  no son riesgo en el léxico; con IGDB el lote pasa a ELIGIBLE con tope MAYBE
  (nunca BUY). Deuda del 3D, igual que r1-022.
- 3B-3: `FuzzyGameDetector.refresh()` recompila todos los patrones (~1,4 s con
  la semilla) por cada lote que aprende algo; acotado por el presupuesto
  (≤ 20 por ejecución). El presupuesto del resumen es `lot_titles_per_run`, pero
  el proveedor programado compartido con B09 también corta en
  `max_queries_per_scan`.
- 3B-3: un anuncio de lote sin palabra de lote en el título ("Far Cry 6 (PS5)"
  con "lote" solo en la descripción) no pasa por el resolvedor (18 en R1).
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
**3B-0 hecho** (diagnóstico de IGDB y del catálogo; 7 decisiones del usuario
en la sección 5).
**3B-1 hecho** (separador de títulos y `extract_title_candidates`:
recall de títulos reales 0,962, ningún "no es juego" como título; R1 sin
cambios de disposición).
**3B-2 hecho** (resolvedor de títulos de lote offline con
proveedor falso, aprendizaje en el registro sin fusiones, migración de
`games`).
**3B-3 hecho** (resolvedor en el orquestador; R1 con IGDB perfecto
10 → 23 ELIGIBLE_LOT, 4 limpios; apagado idéntico).
**3B-commit hecho**: 3B-1, 3B-2 y 3B-3 commiteados por separado (`b0cad9d`,
`a8834fe`, `3c6b26e`) y subidos, con `/config.toml` en `.gitignore`.
**3B-4 PARADO** (un aprendizaje incorrecto: Monopoly). **3B-5 hecho** (seis
correcciones offline).
**3B-6 PARADO** (alias incorrectos). **3B-7 hecho** (regla `new_words`, 0 alias
falsos en la prueba real).
**3B-8 hecho** (alias de saga, plataforma del anuncio, colisión B09 filtrada).
**3B-9 hecho** (numerales con una sola equivalencia). **3B-10 hecho** (KNOWN
solo con nombre idéntico; la equivalencia bloquea, nunca confirma).
**Bloque 3B TERMINADO, commiteado y subido** (`abe4e41`, `2171524` y el commit
de docs). Marcadores:
- R1 (109 anuncios reales): de 10 elegibles con la semilla sola a 4 lotes
  limpios + 25-26 con tope MAYBE gracias a los títulos aprendidos de IGDB
  (pasada 1: 4/26/70/9; pasada 2: 4/25/72/8; limpios r1-004, r1-014, r1-017,
  r1-081). Ninguno sale BUY con contenido pendiente.
- Pruebas reales finales (3B-7 y 3B-8): 0 aprendizajes incorrectos y 0 alias
  falsos; repetición offline del 3B-10: 120 identidades iguales a las reales,
  ninguna con numeral distinto.
- Comparables sin cambios (recall 0,7985, precisión 1,0).
**ROB-1 TERMINADO, commiteado y subido** (pausa global con jitter, parada ante
403/429/desafío/respuesta ausente/error, presupuesto por ejecución, informe
parcial marcado y códigos de salida 9-11).
**P-1 hecho** (una ejecución live: 3 peticiones OK, sin bloqueo; código 70 por
la codificación del informe, reproducido offline; 6 hallazgos).
**ROB-2 TERMINADO, commiteado y subido** (JSON primero, terminal que no
tumba la ejecución, traza y JSON mínimo en el 70, enlaces solo desde
`web_slug`, datos de contacto tachados antes de persistir, log por petición).
**5-1 TERMINADO, commiteado y subido** (búsquedas de lotes por texto libre
en las 8 plataformas, deduplicadas, etiqueta medida y nunca usada, enlace en
`listing_observations.url`, JSON `schema_version` 3; 8 búsquedas ≈ 48
peticiones con comparables).
**P-2 hecho** (una ejecución live: 3 búsquedas, 45 peticiones, COMPLETE, sin
bloqueo; 8 lotes, todos SKIP; código 1 por un aplazamiento de IGDB; 9
hallazgos).
**ROB-3 TERMINADO, commiteado y subido** (150/25 repartidos de forma justa
y determinista, agotar IGDB es un aviso con código 0, `url` y `searches` en
todos los anuncios, `schema_version` 4, `slept` en el log; replay de P-2:
de 20 consultas solo en Switch a 150 repartidas, 40 de 47 lotes con todos sus
títulos preguntados).
Hallazgos de P-2: 2 y 5 → 3A-3; 3 → 3D ("incompleto" en vez de
"sobreprecio"/"confianza baja", con el precio mínimo de cada juego pendiente);
7 → 3E; 8 → 7-0.
**7-0: auditoría de precios (NUEVO, antes del 3A-3)**: sobrevalorar es el error
que puede llevar a una compra mala. Referencias del usuario (respuestas a
P-2):
- GTA V PS4 se vende hoy a 9-9,50 €; el bot da 15,00.
- DKC Tropical Freeze de Switch, 24,50 €; el bot da 30,00.
- Spider-Man PS4, 15,00 con solo 6 anuncios (sospechoso).
- Lotes 1 y 4 de P-2: juegos bien identificados y el resto de precios
  "cuadran bastante".
**7-0 hecho** (auditoría offline, sin cambios de código: GTA V y DKC salen
altos sobre todo por la distancia entre precio pedido y precio de venta (D) y
por un grupo barato que se queda a un anuncio del apoyo mínimo (B); ninguna
regla sobre precios pedidos cumple el criterio; recomendación en la entrada
7-0 de la sección 4).
**7-1 TERMINADO, commiteado y subido** (`56bb252`, `b8eb9db` y el commit
de docs): método "undercut_cheapest" con la regla del usuario (el más barato
solo se ignora; igualo o 0,50 por debajo con 3 o más a ese precio), K = 3,
empate 0,10, rebaja de venta rápida 0 en los ejemplos; 0 fallos frente a las
referencias del usuario en el fixture de P-2; ningún lote pasa a BUY.
**3A-3a TERMINADO, commiteado y subido** (`88d4b5e`, `167f2fd`, `e0c448f`
y el commit de docs): listas sin viñeta, varios juegos por línea y copias;
fixture de P-2 con precisión 0,925 → 0,934 y recall 0,841 → 0,970; R1 sin
cambios en el marcador; +17 consultas de IGDB sin tope en una ejecución como
P-2; test intermitente del "600" arreglado.
**Siguiente: 3A-3b, léxico de venta/ruido y filtro previo a IGDB.**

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
