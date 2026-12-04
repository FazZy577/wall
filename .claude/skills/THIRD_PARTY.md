# Skills de terceros

Copiadas sin modificar con `npx skills@1.10.1 add <repo> -s <skill> -a claude-code --copy -y`
(sub-bloque 0). Comprobado en 1D: los 68 ficheros del repo son idénticos byte a
byte a los de upstream en el commit fijado.

| Skill | Repo de origen | Ruta en upstream | Commit fijado | Licencia |
|---|---|---|---|---|
| `python-testing-patterns` | [wshobson/agents](https://github.com/wshobson/agents) | `plugins/python-development/skills/python-testing-patterns/` | `e66c24f24d475dff3d34cc3042038b4003ced44e` | MIT (`LICENSE` del repo, Copyright (c) 2024 Seth Hobson) |
| `software-architecture` | [sickn33/agentic-awesome-skills](https://github.com/sickn33/agentic-awesome-skills) | `skills/software-architecture/` | `9e05ce648f142a2231fa2f616bb0928f535e0fd7` | CC BY 4.0 para documentación y contenido no-código, MIT para código (`LICENSE-CONTENT` y `LICENSE` del repo). Posible aviso más específico en `docs/sources/sources.md` de upstream: SIN VERIFICAR |
| `edge-case-generator` | [ArabelaTso/Skills-4-SE](https://github.com/ArabelaTso/Skills-4-SE) | `skills/edge-case-generator/` | `4f38503747e0617504bce5329283ef837d375c09` | Apache License 2.0 (`LICENSE` del repo) |
| `playwright-best-practices` | [currents-dev/playwright-best-practices-skill](https://github.com/currents-dev/playwright-best-practices-skill) | `playwright-best-practices/` | `0b75b5835a87de1fdd202ba965f3bc5a27738fdf` | MIT (`LICENSE.md` del repo, Copyright 2026 Currents Software Inc.; `license: MIT` en `SKILL.md`) |

Nota para todas: guardada con finales de línea LF (.gitattributes); se compara
con upstream ignorando CR al final de línea.

`wallapop/` es la skill propia del proyecto, no de terceros.
