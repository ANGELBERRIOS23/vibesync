"""
VibeSync × GitLab Orbit — add-on para el GitLab Transcend Hackathon.

Add-on ADITIVO: no modifica el core de VibeSync. Aporta una fuente de contexto
(el knowledge-graph de Orbit) que alimenta la coordinación para repartir trabajo
entre agentes sin colisiones.
"""
from .coordinator import Assignment, CoordinationPlan, OrbitCoordinator
from .orbit_client import (
    CodeUnit,
    OrbitClient,
    OrbitLocalTransport,
    OrbitRemoteTransport,
)

__all__ = [
    "OrbitClient",
    "OrbitLocalTransport",
    "OrbitRemoteTransport",
    "CodeUnit",
    "OrbitCoordinator",
    "CoordinationPlan",
    "Assignment",
]
