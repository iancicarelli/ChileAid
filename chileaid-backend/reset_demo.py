"""Reinicia la base de la demo (versión portafolio) a su estado del seed.

Los reclutadores comparten las mismas cuentas demo: aprueban la org pendiente,
cierran emergencias, completan necesidades... Este script vacía todas las
tablas de datos y vuelve a correr el seed, en UNA transacción (si el seed falla
se revierte también el borrado: la demo nunca queda vacía).

Solo corre con `DEMO_MODE=true`: es la protección para no borrar nunca una base
de desarrollo o producción por error. La tabla `alembic_version` no se toca (no
es parte de los modelos).

Uso:  DEMO_MODE=true python reset_demo.py
En docker compose lo ejecuta periódicamente el servicio `demo-reset`.

Las sesiones abiertas quedan inválidas tras el reset (los usuarios se recrean
con ids nuevos): el frontend recibe 401, cierra la sesión y vuelve al selector
de rol, que es lo que avisa la franja "Modo demo".
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

from app.db.database import SessionLocal
from app.models import Base
from seed import seed


def reset() -> None:
    # Se lee del entorno y no de `settings`: igual que `seed.py`, este script
    # no necesita SECRET_KEY ni el resto de la config de la API.
    if os.environ.get("DEMO_MODE", "").strip().lower() != "true":
        print("✗ reset_demo.py solo corre con DEMO_MODE=true. No se borró nada.", file=sys.stderr)
        sys.exit(1)

    db = SessionLocal()
    try:
        # Hijos antes que padres (orden inverso de dependencias de FK).
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        seed(db)  # hace el commit (borrado + datos nuevos juntos) o rollback
    finally:
        db.close()
    print(f"✓ Demo reiniciada ({datetime.now().isoformat(timespec='seconds')})")


if __name__ == "__main__":
    reset()
