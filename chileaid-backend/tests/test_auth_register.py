"""Tests de integración de POST /auth/register/org (registro de org, CU-01)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.security import verify_password
from app.models import Organization, OrganizationStatus, TipoCentro, User, UserRole
from tests.conftest import TestSession


def _payload(**overrides) -> dict:
    """Body válido de registro; `overrides` sustituye/borra campos por caso."""
    base = {
        "nombre": "Fundación Manos Unidas",
        "tipoCentro": "centro_acopio",
        "rut": "76.543.210-9",
        "direccion": "Av. Siempre Viva 742",
        "contactoNombre": "Laura Méndez",
        "email": "nueva.org@test.cl",
        "telefono": "+56987654321",
        "region": "Biobío",
        "password": "secreta123",
        "confirmPassword": "secreta123",
    }
    base.update(overrides)
    return base


def test_register_success_crea_user_org_y_hashea(client):
    """Registro exitoso → 201, sin token, y persiste User role=org + Org pendiente."""
    res = client.post("/auth/register/org", json=_payload())
    assert res.status_code == 201
    body = res.json()
    assert body["success"] is True
    assert body["token"] is None

    session = TestSession()
    try:
        user = session.scalar(select(User).where(User.email == "nueva.org@test.cl"))
        assert user is not None
        assert user.role == UserRole.ORG
        # La password se guarda hasheada, nunca en claro, y verifica.
        assert user.password_hash != "secreta123"
        assert verify_password("secreta123", user.password_hash)

        org = session.scalar(
            select(Organization).where(Organization.user_id == user.id)
        )
        assert org is not None
        assert org.estado == OrganizationStatus.PENDIENTE
        assert org.nombre == "Fundación Manos Unidas"
        assert org.tipo_centro == TipoCentro.CENTRO_ACOPIO
        assert org.rut == "76.543.210-9"
        assert org.region == "Biobío"
        assert org.contacto_nombre == "Laura Méndez"
        assert org.telefono == "+56987654321"
    finally:
        session.close()


def test_register_rut_opcional(client):
    """El rut es opcional: omitirlo registra igual (Org con rut nulo)."""
    payload = _payload(email="sin.rut@test.cl")
    del payload["rut"]
    res = client.post("/auth/register/org", json=payload)
    assert res.status_code == 201

    session = TestSession()
    try:
        user = session.scalar(select(User).where(User.email == "sin.rut@test.cl"))
        org = session.scalar(
            select(Organization).where(Organization.user_id == user.id)
        )
        assert org.rut is None
    finally:
        session.close()


def test_register_email_duplicado_returns_409(client, seed):
    """Un email ya registrado en users → 409 y no crea nada nuevo."""
    res = client.post(
        "/auth/register/org", json=_payload(email="org.activa@test.cl")
    )
    assert res.status_code == 409
    assert res.json()["detail"] == "El email ya está registrado"


def test_register_passwords_no_coinciden_returns_422(client):
    """password != confirmPassword → 422 de validación."""
    res = client.post(
        "/auth/register/org", json=_payload(confirmPassword="otra-distinta")
    )
    assert res.status_code == 422


def test_register_region_invalida_returns_422(client):
    """Una región fuera del catálogo nacional → 422."""
    res = client.post("/auth/register/org", json=_payload(region="Patagonia"))
    assert res.status_code == 422


def test_register_region_centinela_returns_422(client):
    """El valor centinela de UI 'Todas las regiones' no es una región válida."""
    res = client.post(
        "/auth/register/org", json=_payload(region="Todas las regiones")
    )
    assert res.status_code == 422


@pytest.mark.parametrize(
    "field",
    ["nombre", "tipoCentro", "direccion", "contactoNombre", "email", "telefono", "region"],
)
def test_register_campo_requerido_faltante_returns_422(client, field):
    """Omitir cualquier campo obligatorio → 422."""
    payload = _payload()
    del payload[field]
    res = client.post("/auth/register/org", json=payload)
    assert res.status_code == 422


@pytest.mark.parametrize("field", ["nombre", "direccion", "contactoNombre", "telefono"])
def test_register_campo_requerido_vacio_returns_422(client, field):
    """Un campo de texto obligatorio en blanco (solo espacios) → 422."""
    res = client.post("/auth/register/org", json=_payload(**{field: "   "}))
    assert res.status_code == 422
