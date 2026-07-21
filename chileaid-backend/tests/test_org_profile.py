"""Tests de integración de GET/PUT /org/profile (CU-09)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import User
from tests.conftest import EMAIL_OCUPADO, TestSession, auth


def test_get_profile_reflects_seed(client, seed):
    """GET refleja los campos reales del seed (org activa, motivoRechazo=null)."""
    res = client.get("/org/profile", headers=auth(seed["org_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == seed["org_id"]
    assert body["nombre"] == "Org Activa"
    assert body["tipo"] == "ambos"  # tipo_centro
    assert body["rut"] == "11.111.111-1"
    assert body["contactoNombre"] == "Juan Pérez"
    assert body["email"] == seed["org_user_email"]  # del User-representante
    assert body["telefono"] == "+56911111111"
    assert body["documentacion"] == "registro.pdf"  # primer documento
    assert body["estado"] == "activa"
    assert body["region"] == "Bío Bío"
    assert body["motivoRechazo"] is None
    # fechaRegistro es una fecha ISO YYYY-MM-DD (created_at truncado).
    assert len(body["fechaRegistro"]) == 10 and body["fechaRegistro"][4] == "-"


def test_get_profile_rechazada_incluye_motivo(client, seed):
    """Una org rechazada expone su motivo_rechazo real."""
    res = client.get("/org/profile", headers=auth(seed["rech_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["estado"] == "rechazada"
    assert body["motivoRechazo"] == "Documentación institucional incompleta"


def test_put_updates_contact_fields(client, seed):
    """PUT actualiza contactoNombre/telefono/region y un GET posterior lo refleja."""
    payload = {
        "contactoNombre": "María González",
        "email": seed["org_user_email"],  # sin cambiar el email
        "telefono": "+56999999999",
        "region": "Araucanía",
    }
    res = client.put("/org/profile", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["contactoNombre"] == "María González"
    assert body["telefono"] == "+56999999999"
    assert body["region"] == "Araucanía"

    # Persistió: un GET nuevo trae los mismos valores.
    again = client.get("/org/profile", headers=auth(seed["org_token"])).json()
    assert again["contactoNombre"] == "María González"
    assert again["telefono"] == "+56999999999"
    assert again["region"] == "Araucanía"


def test_put_change_email_available(client, seed):
    """PUT con un email disponible → éxito y el nuevo email queda en users."""
    nuevo = "nuevo.contacto@test.cl"
    payload = {
        "contactoNombre": "Juan Pérez",
        "email": nuevo,
        "telefono": "+56911111111",
        "region": "Bío Bío",
    }
    res = client.put("/org/profile", json=payload, headers=auth(seed["org_token"]))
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
        "contactoNombre": "Juan Pérez",
        "email": EMAIL_OCUPADO,
        "telefono": "+56911111111",
        "region": "Bío Bío",
    }
    res = client.put("/org/profile", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 409
    assert res.json()["detail"] == "El email ya está en uso por otra cuenta"


def test_put_empty_contacto_returns_422(client, seed):
    """contactoNombre vacío (o solo espacios) → 422 de validación."""
    payload = {
        "contactoNombre": "   ",
        "email": seed["org_user_email"],
        "telefono": "+56911111111",
        "region": "Bío Bío",
    }
    res = client.put("/org/profile", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 422


@pytest.mark.parametrize("role", ["donor_token", "admin_token"])
def test_get_profile_forbidden_for_non_org(client, seed, role):
    """Solo la org dueña vía su token; donante/admin → 403 (igual que /org/center)."""
    res = client.get("/org/profile", headers=auth(seed[role]))
    assert res.status_code == 403


@pytest.mark.parametrize("role", ["donor_token", "admin_token"])
def test_put_profile_forbidden_for_non_org(client, seed, role):
    """PUT también está restringido a role=org."""
    payload = {
        "contactoNombre": "X",
        "email": "x@test.cl",
        "telefono": "+560",
        "region": "Bío Bío",
    }
    res = client.put("/org/profile", json=payload, headers=auth(seed[role]))
    assert res.status_code == 403
