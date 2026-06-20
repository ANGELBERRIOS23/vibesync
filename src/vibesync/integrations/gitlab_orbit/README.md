# VibeSync × GitLab Orbit — add-on

Add-on para el **GitLab Transcend Hackathon** (Showcase Track). Es **aditivo**: no
modifica el core de VibeSync, solo agrega `vibesync.integrations.gitlab_orbit`.

## Idea
El tema del hackathon es *"intelligent orchestration, now with context"*. VibeSync ya
hace la orquestación (evitar que los agentes se pisen); **Orbit aporta el contexto**:
es un *knowledge-graph del codebase* ("software lifecycle context graph for AI agents").
Este add-on los une:

```
tarea + archivos ─▶ OrbitClient (grafo: definiciones + imports) ─▶ OrbitCoordinator
                                                                       │
                                              detecta colisiones + reparte zonas
                                                                       ▼
                                            plan de asignación (acción, no chat)
```

## Interfaces reales de Orbit usadas
Doc: https://gitlab.com/gitlab-org/orbit/knowledge-graph

| Interfaz | Cómo se usa aquí |
|---|---|
| **Orbit Local** (DuckDB) | `orbit index .` + `orbit sql '…'` → `OrbitLocalTransport` |
| **Orbit Remote** (`glab`) | `glab orbit remote query -` (traversals JSON) → `OrbitRemoteTransport` |
| **MCP** | Orbit expone un MCP server a los agentes. **VibeSync es MCP-native** → camino natural en producción |

Instalar Orbit Local:
```bash
curl -fsSL https://gitlab.com/gitlab-org/orbit/knowledge-graph/-/raw/main/install.sh | bash
```

## Componentes
- `orbit_client.py` — `OrbitClient` + transports reales (`OrbitLocalTransport` con
  `orbit sql`, `OrbitRemoteTransport` con `glab orbit remote query`). `units_for_paths()`
  trae definiciones + referencias de import del grafo.
- `coordinator.py` — `OrbitCoordinator.plan_for_paths()`: produce el `CoordinationPlan`
  (qué agente toca qué archivos, sin solaparse) con Union-Find por dependencias.
- `../../../skills/vibesync-orbit/SKILL.md` — manifiesto del skill para Duo.

## Mapeo a requisitos del Showcase
- [x] Usa GitLab Orbit por sus interfaces reales (CLI local / `glab` remoto / MCP)
- [x] Acción concreta (plan de asignación), no chat
- [ ] Correr en GitLab Duo Agent Platform (instalar el skill)
- [ ] Publicar ≥1 artefacto en el AI Catalog: https://gitlab.com/explore/ai-catalog/agents/
- [ ] Licencia MIT (ver abajo)
- [ ] Video demo ≤ 3 min + writeup

## Wiring pendiente
1. Confirmar el schema en vivo: `orbit sql 'SELECT table_name FROM information_schema.tables'`
   y `DESCRIBE gl_definition` (ajustar columnas/tabla de imports en `orbit_client.py`).
2. Conectar con `vibesync.contextgraph` y `vibesync.conflict` (TODOs en `coordinator.py`).
3. (Producción) consumir el grafo por **MCP** aprovechando el conector MCP de VibeSync.

## Licencia
Este add-on (`integrations/gitlab_orbit/` + `skills/vibesync-orbit/`) se entrega bajo
**MIT** para cumplir el requisito del hackathon. El core de VibeSync sigue **AGPL v3**.
