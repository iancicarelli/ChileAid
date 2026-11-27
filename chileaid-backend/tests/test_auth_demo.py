"""Tests de integración de POST /auth/demo/{rol} (acceso sin contraseña, versión portafolio).

El endpoint solo existe con `DEMO_MODE=true`; emite el mismo JWT que el login
para una cuenta fija configurada por email. Aquí se apuntan los emails demo a
las cuentas del fixture `seed` de conftest.
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.core.security import decode_access_token
from tests.conftest import auth


@pytest.fixture()
def demo_on(monkeypatch, seed):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "DEMO_DONOR_EMAIL", "donor@test.cl")
    monkeypatch.setattr(settings, "DEMO_ORG_EMAIL", "org.activa@test.cl")
    monkeypatch.setattr(settings, "DEMO_ADMIN_EMAIL", "admin@test.cl")
    return seed


def test_demo_apagado_404(client, seed, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    res = client.post("/auth/demo/donor")
    assert res.status_code == 404


@pytest.mark.parametrize("role", ["donor", "org", "admin"])
def test_demo_emite_token_del_rol(client, demo_on, role):
    res = client.post(f"/auth/demo/{role}")
    assert res.status_code == 200, res.text
    payload = decode_access_token(res.json()["access_token"])
    assert payload["role"] == role

    me = client.get("/auth/me", headers=auth(res.json()["access_token"]))
    assert me.status_code == 200
    assert me.json()["role"] == role


def test_demo_org_trae_organization_id_y_opera(client, demo_on):
    token = client.post("/auth/demo/org").json()["access_token"]
    payload = decode_access_token(token)
    assert payload["organization_id"] == demo_on["org_id"]

    res = client.get("/org/profile", headers=auth(token))
    assert res.status_code == 200
    assert res.json()["email"] == "org.activa@test.cl"


def test_demo_rol_invalido_422(client, demo_on):
    assert client.post("/auth/demo/superuser").status_code == 422


def test_demo_cuenta_inexistente_503(client, demo_on, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_ADMIN_EMAIL", "no.existe@test.cl")
    assert client.post("/auth/demo/admin").status_code == 503


def test_demo_email_de_otro_rol_503(client, demo_on, monkeypatch):
    # Un email mal configurado que apunta a una cuenta de otro rol no debe
    # emitir un token con privilegios distintos a los pedidos.
    monkeypatch.setattr(settings, "DEMO_DONOR_EMAIL", "admin@test.cl")
    assert client.post("/auth/demo/donor").status_code == 503
