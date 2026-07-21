"""Tests de integración de POST /auth/register/donor (registro de donante)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.security import decode_access_token, verify_password
from app.models import User, UserRole
from tests.conftest import TestSession, auth


def _payload(**overrides) -> dict:
    base = {
        "nombre": "María",
        "apellido": "González",
        "email": "nuevo.donante@test.cl",
        "password": "secreta123",
        "confirmPassword": "secreta123",
    }
    base.update(overrides)
    return base


def test_register_donor_201_con_token(client):
    """Registro exitoso → 201 con JWT válido (role=donor, sub=user.id)."""
    res = client.post("/auth/register/donor", json=_payload())
    assert res.status_code == 201
    body = res.json()
    assert "access_token" in body

    claims = decode_access_token(body["access_token"])
    assert claims is not None
    assert claims["role"] == "donor"

    session = TestSession()
    try:
        user = session.scalar(select(User).where(User.email == "nuevo.donante@test.cl"))
        assert user is not None
        assert str(user.id) == claims["sub"]
        assert user.role == UserRole.DONOR
        assert user.nombre == "María"
        assert user.apellido == "González"
        assert verify_password("secreta123", user.password_hash)
    finally:
        session.close()


def test_register_donor_token_permite_acceso_inmediato(client):
    """El JWT emitido al registrarse permite llamar a un endpoint role=donor."""
    token = client.post("/auth/register/donor", json=_payload()).json()["access_token"]
    res = client.get("/donations", headers=auth(token))
    assert res.status_code != 401
    assert res.status_code != 403


def test_register_donor_email_duplicado_409(client, seed):
    """Email ya registrado en users → 409, sin importar el rol previo."""
    res = client.post("/auth/register/donor", json=_payload(email="donor@test.cl"))
    assert res.status_code == 409
    assert res.json()["detail"] == "El email ya está registrado"


def test_register_donor_passwords_no_coinciden_422(client):
    """password != confirmPassword → 422."""
    res = client.post(
        "/auth/register/donor", json=_payload(confirmPassword="diferente")
    )
    assert res.status_code == 422


def test_register_donor_password_corta_422(client):
    """Password con menos de 6 caracteres → 422."""
    res = client.post(
        "/auth/register/donor", json=_payload(password="abc", confirmPassword="abc")
    )
    assert res.status_code == 422


@pytest.mark.parametrize("field", ["nombre", "apellido", "email", "password", "confirmPassword"])
def test_register_donor_campo_faltante_422(client, field):
    """Omitir cualquier campo obligatorio → 422."""
    payload = _payload()
    del payload[field]
    res = client.post("/auth/register/donor", json=payload)
    assert res.status_code == 422


@pytest.mark.parametrize("field", ["nombre", "apellido"])
def test_register_donor_campo_vacio_422(client, field):
    """Nombre o apellido en blanco (solo espacios) → 422."""
    res = client.post("/auth/register/donor", json=_payload(**{field: "   "}))
    assert res.status_code == 422
