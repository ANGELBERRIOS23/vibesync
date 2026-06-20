"""Cumplimiento de la AGPLv3 §13: oferta de código fuente a usuarios de red.

La AGPLv3 exige que los usuarios que interactúan con el programa a través de la
red puedan obtener su código fuente correspondiente. Este endpoint expone ese
enlace y reproduce el aviso de atribución obligatorio (§7(b)).
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from vibesync import ATTRIBUTION_NOTICE, __license__, __version__

router = APIRouter(tags=["meta"])

# Apunta este valor al espejo exacto del código en ejecución (commit/tag).
SOURCE_REPOSITORY = "https://github.com/ANGELBERRIOS23/vibesync"


@router.get("/source")
def source_offer(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    return JSONResponse(
        {
            "license": __license__,
            "version": __version__,
            "source_repository": SOURCE_REPOSITORY,
            "notice": (
                "Conforme a la AGPLv3 §13, el código fuente correspondiente a esta "
                "instancia en ejecución está disponible en `source_repository`. "
                "Las modificaciones desplegadas deben publicarse bajo la misma licencia."
            ),
            "attribution": ATTRIBUTION_NOTICE,
            "environment": settings.environment,
        }
    )
