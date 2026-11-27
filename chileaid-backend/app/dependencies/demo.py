"""Dependency para deshabilitar endpoints en la versión portafolio (`DEMO_MODE`)."""

from __future__ import annotations

from fastapi import HTTPException, status

from app.core.config import settings


def forbid_in_demo(detail: str):
    """Factory de dependency: 403 con `detail` si `DEMO_MODE=true`.

    Uso:  @router.post(..., dependencies=[Depends(forbid_in_demo("..."))])
    Se evalúa por request (no al importar), así los tests pueden alternar el flag.
    """

    def checker() -> None:
        if settings.DEMO_MODE:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    return checker
