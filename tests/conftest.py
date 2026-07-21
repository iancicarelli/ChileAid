"""Fixtures compartidas por las pruebas de humo y E2E.

A diferencia de la suite de integración del backend (TestClient + SQLite en
memoria), estas pruebas corren contra un ambiente REAL ya desplegado (docker
compose local o producción), configurable por variables de entorno:

- ``API_BASE_URL``   (default ``http://localhost:8000``)
- ``FRONT_BASE_URL`` (default ``http://localhost:3000``)
- ``SMOKE_DONOR_EMAIL`` / ``SMOKE_DONOR_PASSWORD``  (default: donante del seed)
- ``SMOKE_ORG_EMAIL``   / ``SMOKE_ORG_PASSWORD``    (default: org del seed)
- ``SMOKE_ADMIN_EMAIL`` / ``SMOKE_ADMIN_PASSWORD``  (default: admin del seed)
"""

from __future__ import annotations

import os
import sys

import httpx
import pytest

# Hace importable `helpers.py` desde los tests (pytest agrega al sys.path el
# directorio del archivo de test, no el rootdir).
sys.path.insert(0, os.path.dirname(__file__))

from helpers import API_BASE_URL, FRONT_BASE_URL  # noqa: E402


@pytest.fixture(scope="session")
def api() -> httpx.Client:
    """Cliente HTTP contra la API del ambiente objetivo."""
    with httpx.Client(base_url=API_BASE_URL, timeout=15.0) as client:
        yield client


@pytest.fixture(scope="session")
def front_url() -> str:
    return FRONT_BASE_URL


@pytest.fixture()
def ctx() -> dict:
    """Estado compartido entre los pasos de un mismo escenario BDD."""
    return {}
