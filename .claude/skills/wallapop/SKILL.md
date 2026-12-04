---
name: wallapop
description: Método de trabajo por sub-bloques del motor wallapop-arbitrage (enrutado de skills, invariantes del proyecto y entorno). Solo se usa cuando el usuario escribe /wallapop seguido de una tarea.
disable-model-invocation: true
argument-hint: "<tarea o sub-bloque>"
---

# /wallapop: director de sub-bloques

Tarea recibida: $ARGUMENTS

## 0. Antes de empezar
1. La PRIMERA línea de tu entrega dice qué skills cargaste con la herramienta Skill y cuáles no estaban disponibles. Nunca lo omitas ni lo digas al final.
2. Si la tarea es grande, ambigua o tiene más de un objetivo, NO la ejecutes: propón cómo trocearla en sub-bloques y para.
3. Si la tarea contradice una invariante de la sección 3 o este fichero, para y pregunta.
4. Los prompts de sub-bloque YA son el plan aprobado por el usuario. No reabras brainstorming ni pidas aprobación de un plan nuevo salvo que algo no cuadre; en ese caso, para y explica qué.

## 1. Estructura obligatoria de todo sub-bloque
1. Objetivo único y lista de NO TOCAR.
2. Snapshot de seguridad fuera del repo (C:\Users\Vlad5\wall-backups\<sub-bloque>\: patch --binary, ficheros sin seguimiento, tree_raw, SHA256SUMS, prueba de restauración) cuando se va a modificar código.
3. Baseline: tests, mypy y ruff ANTES. Si no cuadra con lo esperado, PARA.
4. Diseño escrito antes de programar.
5. Tests primero (rojo, con evidencia), después implementación (verde).
6. Validación: los mismos comandos DESPUÉS, con números exactos.
7. Revisión crítica del diff con code-review.
8. Entrega con las confirmaciones explícitas que pida el prompt.
9. Al terminar un sub-bloque aprobado, actualizar docs/ESTADO_PROYECTO.md (estado, decisiones nuevas, pendientes) y decirlo en la entrega.

## 2. Enrutado de skills (carga solo las de la fase en curso)
| Fase | Skills |
|---|---|
| Trocear o planificar | superpowers:writing-plans |
| Bug, fallo o test en rojo | superpowers:systematic-debugging (causa raíz antes de tocar código) |
| Código nuevo o cambiado | superpowers:test-driven-development + python-testing-patterns |
| Dinero, precios, lotes, texto de anuncios | edge-case-generator (además de las anteriores) |
| Capas, contratos, dependencias | software-architecture (respetar la arquitectura hexagonal) |
| Scraping, Playwright, Wallapop | playwright-best-practices (solo principios: el bot es Python) + webapp-testing |
| Cierre | superpowers:verification-before-completion + code-review |

## 3. Invariantes del proyecto (no negociables)
- Núcleo DETERMINISTA: detección, valoración y rentabilidad con reglas y fórmulas. La IA solo como ayuda opcional, separada y apagada por defecto.
- Dinero siempre con Decimal, nunca float en importes.
- Ningún lote con contenido pendiente o desconocido puede salir BUY. El tope de MAYBE es fijo en código y NO configurable.
- Contenido bloqueante (exclusión, riesgo de estado, conflicto de identidad, conflicto de conteo) → AMBIGUOUS, sin valorar.
- No inventar datos (juegos, precios, plataformas, tarifas). Todo dato externo, con fuente verificada.
- Tests offline: sin red salvo los marcados live, y solo si se pide.
- Dominio puro: sin I/O ni dependencias de infraestructura.
- Nunca borrar ni saltar tests (ni skip ni xfail). Si una aserción cambia, se reescribe y se justifica una a una.
- Sin commit ni push salvo petición explícita.

## 4. Entorno (Windows, aprendido en 1A y 1B-1)
- Repo C:\Projects\wallapop-arbitrage, rama feat/multiplatform-support.
- pytest (sin cobertura ni caché para no ensuciar el repo):
  PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe -m pytest -o addopts="" --strict-markers --strict-config -p no:cacheprovider -m "not live" <tests>
- Itera con tests dirigidos. La suite completa (3-8 min) se ejecuta en baseline y en validación.
- El .venv tiene una instalación editable que apunta al repo principal. En worktrees, exporta PYTHONPATH=<worktree>\src y VERIFICA el origen del import.
- Finales de línea: resuelto en 1D con .gitattributes (text=auto eol=lf); todo checkout sale en LF. Crea los worktrees con git worktree add normal y elimínalos al final (worktree remove + prune).
- Comandos git de solo lectura con GIT_OPTIONAL_LOCKS=0.
- mypy src (strict): 0 errores. ruff check src tests: baseline de 7 UP017 en tests. No ejecutes ruff format global; formatea solo los ficheros nuevos.
- Commits, solo cuando se pidan: mensaje escrito en un fichero y git commit -F <fichero>, con comillas rectas. Las comillas tipográficas en la terminal ya generaron ficheros basura (timated_price, "covery)…").

## 5. Formato de entrega
Skills cargadas (primera línea) → baseline → diseño → rojo → diff → verde → validación (antes/después) → revisión → ficheros tocados → confirmaciones.
