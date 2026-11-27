"""Tests del modo demo (versión portafolio): qué se deshabilita y el reset de datos.

- Registro de donante/org: 403 en demo (no se crean cuentas nuevas).
- Documentos: la subida da 403; el listado no toca S3 y apunta al PDF de ejemplo.
- `reset_demo.reset()`: se niega a correr sin DEMO_MODE y, con él, deja la BD
  exactamente como el seed (en una sola transacción).
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

import reset_demo
from app.core.config import settings
from app.models import Organization, OrganizationStatus, User, UserRole
from tests.conftest import TestSession, auth

DONOR = {
    "nombre": "Ana", "apellido": "Rojas", "email": "ana.demo@test.cl",
    "password": "secreta123", "confirmPassword": "secreta123",
}
ORG = {
    "nombre": "Fundación Demo", "tipoCentro": "centro_acopio", "region": "Araucanía",
    "direccion": "Calle 1", "contactoNombre": "Luis", "email": "org.demo@test.cl",
    "telefono": "+56900000000", "password": "secreta123", "confirmPassword": "secreta123",
}


@pytest.fixture()
def demo(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)


@pytest.mark.parametrize("path,body", [("/auth/register/donor", DONOR), ("/auth/register/org", ORG)])
def test_registro_deshabilitado_en_demo(client, db, demo, path, body):
    res = client.post(path, json=body)
    assert res.status_code == 403
    assert "demo" in res.json()["detail"]
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_registro_funciona_fuera_de_demo(client, db):
    assert client.post("/auth/register/donor", json=DONOR).status_code == 201


def test_listado_documentos_usa_pdf_de_ejemplo_sin_s3(client, seed, demo, monkeypatch):
    # Sin variables S3_* el listado real daría 503; en demo no debe tocar S3.
    monkeypatch.delenv("S3_ENDPOINT_URL", raising=False)
    res = client.get("/org/documents", headers=auth(seed["org_token"]))
    assert res.status_code == 200
    assert [d["url"] for d in res.json()] == [settings.DEMO_DOCUMENT_URL]

    res = client.get(
        f"/admin/orgs/{seed['org_id']}/documents", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 200
    assert res.json()[0]["url"] == settings.DEMO_DOCUMENT_URL


def test_subida_documentos_deshabilitada_en_demo(client, seed, demo):
    headers = auth(seed["org_token"])
    res = client.post(
        "/org/documents/upload-url",
        json={"nombreArchivo": "x.pdf", "tipo": "pdf"},
        headers=headers,
    )
    assert res.status_code == 403
    res = client.post(
        "/org/documents",
        json={"nombreArchivo": "x.pdf", "objectKey": "orgs/x.pdf", "tipo": "pdf"},
        headers=headers,
    )
    assert res.status_code == 403


def test_reset_se_niega_sin_demo_mode(db, seed, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setattr(reset_demo, "SessionLocal", TestSession)
    with pytest.raises(SystemExit):
        reset_demo.reset()
    # Nada se borró.
    assert db.scalar(select(func.count()).select_from(User)) == 5


def test_reset_restaura_el_seed(db, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setattr(reset_demo, "SessionLocal", TestSession)

    reset_demo.reset()
    counts = lambda: (  # noqa: E731
        db.scalar(select(func.count()).select_from(User)),
        db.scalar(
            select(func.count()).select_from(Organization)
            .where(Organization.estado == OrganizationStatus.PENDIENTE)
        ),
    )
    db.expire_all()
    inicial = counts()
    assert inicial[1] == 1  # el seed trae una org pendiente para el flujo del admin

    # Un "reclutador" aprueba la pendiente y se crea un usuario extra.
    org = db.scalar(select(Organization).where(Organization.estado == OrganizationStatus.PENDIENTE))
    org.estado = OrganizationStatus.ACTIVA
    db.add(User(email="extra@test.cl", password_hash="x", role=UserRole.DONOR))
    db.commit()
    assert counts() != inicial

    reset_demo.reset()
    db.expire_all()
    assert counts() == inicial
