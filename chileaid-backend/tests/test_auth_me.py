"""Tests de integración de GET /auth/me (§1.7 / §2.2).

Valida el token server-side (firma + expiración) y devuelve la identidad
autenticada, en vez de que el frontend confíe en un decode client-side sin
verificar firma.
"""

from __future__ import annotations

from tests.conftest import auth


def test_me_donor(client, seed):
    res = client.get("/auth/me", headers=auth(seed["donor_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["role"] == "donor"
    assert body["organizationId"] is None
    assert body["id"]


def test_me_org_incluye_organization_id(client, seed):
    res = client.get("/auth/me", headers=auth(seed["org_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["role"] == "org"
    assert body["organizationId"] == seed["org_id"]


def test_me_admin(client, seed):
    res = client.get("/auth/me", headers=auth(seed["admin_token"]))
    assert res.status_code == 200
    assert res.json()["role"] == "admin"


def test_me_sin_token_401(client, seed):
    res = client.get("/auth/me")
    assert res.status_code == 401


def test_me_token_invalido_401(client, seed):
    res = client.get("/auth/me", headers=auth("token-invalido"))
    assert res.status_code == 401


def test_me_token_bien_formado_pero_firma_falsa_401(client, seed):
    """Un JWT con firma manipulada (el ataque que motiva §2.2) → 401."""
    valid = seed["donor_token"]
    header, payload, _signature = valid.split(".")
    tampered = f"{header}.{payload}.firmafalsa"
    res = client.get("/auth/me", headers=auth(tampered))
    assert res.status_code == 401
