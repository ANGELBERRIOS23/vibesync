---
name: vibesync-orbit-coordinator
description: >-
  Coordina una flota de agentes de IA sobre un mismo repo SIN que se pisen, usando
  el knowledge-graph de GitLab Orbit para entender el código. Dada una tarea y los
  archivos candidatos, consulta Orbit (definiciones + referencias de import del
  grafo), detecta zonas de colisión por dependencias y devuelve un plan de
  asignación: qué agente toca qué archivos. Acción concreta (no chat) para la
  GitLab Duo Agent Platform.
license: MIT
---

# VibeSync × Orbit — Coordinator (add-on hackathon)

Skill para **GitLab Duo** que combina el **knowledge-graph de GitLab Orbit**
(contexto del codebase) con la coordinación de **VibeSync** para repartir trabajo
entre agentes sin colisiones. Es la tesis del hackathon hecha acción:
*"intelligent orchestration, now with context"*.

## Cómo usa Orbit (interfaces reales)
Orbit expone el grafo de 3 formas; el skill usa la que aplique:
- **Orbit Local** (DuckDB): `orbit index .` y luego `orbit sql '…'`.
- **Orbit Remote**: `glab orbit remote query -` (traversals JSON, auth GitLab).
- **MCP**: Orbit expone un servidor MCP a los agentes. **VibeSync es MCP-native**,
  así que en producción el grafo entra directo por MCP.

Instalar Orbit Local:
```bash
curl -fsSL https://gitlab.com/gitlab-org/orbit/knowledge-graph/-/raw/main/install.sh | bash
```

## Qué hace (acción, no chat)
1. El agente Duo interpreta la tarea e identifica los archivos candidatos.
2. **Orbit** devuelve sus definiciones + referencias de import (dependencias).
3. Detecta **zonas de colisión** (dependencias compartidas).
4. Devuelve un **plan de asignación** (qué agente toma qué rutas, sin solaparse).

## Uso

```python
from vibesync.integrations.gitlab_orbit import OrbitCoordinator

plan = OrbitCoordinator().plan_for_paths(
    task="refactorizar el módulo de pagos",
    paths=["src/payments/api.py", "src/payments/models.py", "src/billing/invoice.py"],
    agents=3,
)
print(plan.to_dict())
```

## Wiring pendiente para la entrega
- Confirmar columnas/tablas del grafo en vivo (`orbit sql 'SHOW TABLES'`, `DESCRIBE gl_definition`).
- Conectar con `vibesync.contextgraph` y `vibesync.conflict` (TODOs en `coordinator.py`).
- Publicar este skill en el **AI Catalog**: https://gitlab.com/explore/ai-catalog/agents/
