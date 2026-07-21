"""Tests de integración de GET/PUT /me/donor (perfil del donante particular)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import User
from tests.conftest import EMAIL_OCUPADO, TestSession, auth


def test_get_profile_reflects_seed(client, seed):
    """GET refleja los datos personales reales del donante sembrado."""
    res = client.get("/me/donor", headers=auth(seed["donor_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["nombre"] == "Pedro"
    assert body["apellido"] == "Soto"
    assert body["email"] == "donor@test.cl"
    # fechaRegistro es una fecha ISO YYYY-MM-DD (created_at truncado).
    assert len(body["fechaRegistro"]) == 10 and body["fechaRegistro"][4] == "-"


def test_put_updates_personal_fields(client, seed):
    """PUT actualiza nombre/apellido y un GET posterior lo refleja."""
    payload = {
        "nombre": "Pedro Pablo",
        "apellido": "Soto Vera",
        "email": "donor@test.cl",  # sin cambiar el email
    }
    res = client.put("/me/donor", json=payload, headers=auth(seed["donor_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["nombre"] == "Pedro Pablo"
    assert body["apellido"] == "Soto Vera"

    # Persistió: un GET nuevo trae los mismos valores.
    again = client.get("/me/donor", headers=auth(seed["donor_token"])).json()
    assert again["nombre"] == "Pedro Pablo"
    assert again["apellido"] == "Soto Vera"


def test_put_change_email_available(client, seed):
    """PUT con un email disponible → éxito y el nuevo email queda en users."""
    nuevo = "pedro.nuevo@test.cl"
    payload = {
        "nombre": "Pedro",
        "apellido": "Soto",
        "email": nuevo,
    }
    res = client.put("/me/donor", json=payload, headers=auth(seed["donor_token"]))
    assert res.status_code == 200
    assert res.json()["email"] == nuevo

    # El cambio se persistió en la tabla users.
    db = TestSession()
    try:
        assert db.scalar(select(User).where(User.email == nuevo)) is not None
    finally:
        db.close()


def test_put_change_email_taken_returns_409(client, seed):
    """PUT con un email ya usado por otra cuenta → 409 con el detail esperado."""
    payload = {
        "nombre": "Pedro",
        "apellido": "Soto",
        "email": EMAIL_OCUPADO,  # lo ocupa "Otra Cuenta" del seed
    }
    res = client.put("/me/donor", json=payload, headers=auth(seed["donor_token"]))
    assert res.status_code == 409
    assert res.json()["detail"] == "El email ya está en uso por otra cuenta"


def test_put_empty_nombre_returns_422(client, seed):
    """nombre vacío (o solo espacios) → 422 de validación."""
    payload = {
        "nombre": "   ",
        "apellido": "Soto",
        "email": "donor@test.cl",
    }
    res = client.put("/me/donor", json=payload, headers=auth(seed["donor_token"]))
    assert res.status_code == 422


def test_put_empty_apellido_returns_422(client, seed):
    """apellido vacío (o solo espacios) → 422 de validación."""
    payload = {
        "nombre": "Pedro",
        "apellido": "   ",
        "email": "donor@test.cl",
    }
    res = client.put("/me/donor", json=payload, headers=auth(seed["donor_token"]))
    assert res.status_code == 422


@pytest.mark.parametrize("role", ["org_token", "admin_token"])
def test_get_profile_forbidden_for_non_donor(client, seed, role):
    """Solo el donante vía su token; org/admin → 403."""
    res = client.get("/me/donor", headers=auth(seed[role]))
    assert res.status_code == 403


@pytest.mark.parametrize("role", ["org_token", "admin_token"])
def test_put_profile_forbidden_for_non_donor(client, seed, role):
    """PUT también está restringido a role=donor."""
    payload = {
        "nombre": "X",
        "apellido": "Y",
        "email": "x@test.cl",
    }
    res = client.put("/me/donor", json=payload, headers=auth(seed[role]))
    assert res.status_code == 403
