# wallapop-arbitrage: instrucciones del proyecto

Estas instrucciones tienen prioridad sobre las de cualquier plugin o skill, incluido superpowers:using-superpowers.

## Método
- Al empezar cualquier sesión, lee docs/ESTADO_PROYECTO.md antes de hacer nada. Es la fuente de verdad del estado actual.
- Se trabaja por sub-bloques pequeños. El método completo, el enrutado de skills y los detalles del entorno están en .claude/skills/wallapop/SKILL.md (comando /wallapop).
- Un prompt de sub-bloque del usuario ES el plan aprobado: no reabras brainstorming ni pidas aprobar otro plan. Si algo no cuadra, para y explica qué.
- Usa las skills como guía de cada fase. No hace falta invocar skills para preguntas o consultas de estado.
- No uses superpowers:subagent-driven-development, superpowers:executing-plans ni superpowers:dispatching-parallel-agents, y no crees la carpeta .superpowers/, salvo que el usuario lo pida explícitamente.
- La primera línea de cada entrega dice qué skills se cargaron de verdad y cuáles no estaban disponibles.

## Invariantes (no negociables)
- Núcleo determinista (detección, valoración, rentabilidad) con reglas y fórmulas. La IA solo como ayuda opcional, separada y apagada por defecto.
- Dinero siempre con Decimal.
- Ningún lote con contenido pendiente o desconocido puede salir BUY: el tope de MAYBE es fijo en código y no configurable.
- Contenido bloqueante (exclusión, riesgo de estado, conflicto de identidad, conflicto de conteo) → AMBIGUOUS, sin valorar.
- No inventar datos (juegos, precios, plataformas, tarifas).
- Tests offline. Nunca borrar ni saltar tests.
- Sin commit ni push salvo petición explícita. Mensajes de commit con git commit -F y comillas rectas.
