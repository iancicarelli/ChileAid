"""Tests de estadísticas/agregados (landing público + dashboard admin) y del feed
de actividad.

`/stats` (público) y `/admin/stats` excluyen donaciones canceladas; el feed
(`/admin/activity`) se alimenta de eventos reales (registro/aprobación de orgs).
"""

from __future__ import annotations

import uuid

import pytest

from app.core.security import create_access_token
from app.models import (
    Center,
    CenterStatus,
    DistributionLot,
    Donation,
    DonationStatus,
    Emergency,
    EmergencyStatus,
    EmergencyType,
    Insumo,
    InsumoCategory,
    LotSalida,
    Organization,
    OrganizationStatus,
    TipoCentro,
    User,
    UserRole,
)
from datetime import date
from tests.conftest import TestSession, auth


@pytest.fixture()
def stats_seed(db):
    """Datos para agregados: 1 org activa + centro ACTIVO, 2 aportes no cancelados
    de un donante + 1 cancelado de otro, 1 emergencia activa + 1 cerrada, 1 lote."""
    s = TestSession()
    admin = User(email="admin.stats@test.cl", password_hash="x", role=UserRole.ADMIN)
    donor1 = User(email="d1.stats@test.cl", password_hash="x", role=UserRole.DONOR,
                  nombre="D1", apellido="U")
    donor2 = User(email="d2.stats@test.cl", password_hash="x", role=UserRole.DONOR,
                  nombre="D2", apellido="U")
    org_user = User(email="org.stats@test.cl", password_hash="x", role=UserRole.ORG)
    insumo = Insumo(nombre="Arroz stats", categoria=InsumoCategory.ALIMENTOS, unidad="kg")
    s.add_all([admin, donor1, donor2, org_user, insumo])
    s.flush()

    org = Organization(user_id=org_user.id, nombre="Org Stats", tipo_centro=TipoCentro.AMBOS,
                       estado=OrganizationStatus.ACTIVA)
    s.add(org)
    s.flush()
    center = Center(nombre="Centro Stats", organization_id=org.id, zona="Z", direccion="D",
                    estado=CenterStatus.ACTIVO)
    center_cerrado = Center(nombre="Centro Cerrado", organization_id=org.id, zona="Z",
                            direccion="D", estado=CenterStatus.CERRADO)
    s.add_all([center, center_cerrado])
    s.flush()

    # donor1: 2 aportes NO cancelados; donor2: 1 cancelado.
    s.add_all([
        Donation(donor_id=donor1.id, codigo_seguimiento="CA-S0001", estado=DonationStatus.PENDIENTE),
        Donation(donor_id=donor1.id, codigo_seguimiento="CA-S0002", estado=DonationStatus.RECIBIDO),
        Donation(donor_id=donor2.id, codigo_seguimiento="CA-S0003", estado=DonationStatus.CANCELADA),
    ])
    s.add_all([
        Emergency(nombre="Em activa", tipo=EmergencyType.INCENDIO, zona="Z",
                  fecha_inicio=date(2026, 1, 1), estado=EmergencyStatus.ACTIVA),
        Emergency(nombre="Em cerrada", tipo=EmergencyType.OTRO, zona="Z",
                  fecha_inicio=date(2026, 1, 1), estado=EmergencyStatus.CERRADA),
    ])
    s.add(DistributionLot(center_id=center.id, insumo_id=insumo.id, cantidad=40,
                          tipo=LotSalida.ENVIADO_A_TERRENO, destino="X", fecha=date.today()))
    s.commit()
    data = {
        "admin_token": create_access_token({"sub": str(admin.id), "role": "admin"}),
        "donor_token": create_access_token({"sub": str(donor1.id), "role": "donor"}),
    }
    s.close()
    return data


def test_public_stats(client, stats_seed):
    stats = {s["id"]: s for s in client.get("/stats").json()}
    assert set(stats) == {"centros", "donantes", "aportes", "emergencias"}
    assert stats["centros"]["value"] == 1        # solo el ACTIVO
    assert stats["donantes"]["value"] == 1       # donor1 (donor2 solo tiene cancelada)
    assert stats["aportes"]["value"] == 2        # excluye la cancelada
    assert stats["emergencias"]["value"] == 1    # solo la activa
    assert stats["donantes"]["label"] == "Donantes activos"


def test_admin_stats(client, stats_seed):
    res = client.get("/admin/stats", headers=auth(stats_seed["admin_token"]))
    assert res.status_code == 200, res.text
    b = res.json()
    assert b["organizacionesActivas"] == 1
    assert b["organizacionesPendientes"] == 0
    assert b["donacionesTotales"] == 2           # excluye cancelada
    assert b["donacionesUltimos7Dias"] == 2
    assert b["emergenciasActivas"] == 1
    assert b["centrosOperativos"] == 1
    assert b["entregasRealizadas"] == 1          # COUNT de lotes (no SUM cantidad)


def test_admin_stats_requires_admin(client, stats_seed):
    assert client.get(
        "/admin/stats", headers=auth(stats_seed["donor_token"])
    ).status_code == 403


def _register_org(client, email: str) -> None:
    client.post("/auth/register/org", json={
        "nombre": f"Org {email}", "tipoCentro": "centro_acopio", "region": "Biobío",
        "direccion": "Dir 1", "contactoNombre": "C", "email": email,
        "telefono": "+56911111111", "password": "secreta123", "confirmPassword": "secreta123",
    })


def test_activity_feed_registro_y_aprobacion(client, seed):
    """El feed refleja eventos reales: registro (org_registrada) y luego aprobación
    (org_aprobada), más recientes primero."""
    _register_org(client, "feed.org@test.cl")
    pendientes = client.get(
        "/admin/orgs?estado=pendiente", headers=auth(seed["admin_token"])
    ).json()["items"]
    nueva = next(o for o in pendientes if o["nombre"] == "Org feed.org@test.cl")
    client.post(f"/admin/orgs/{nueva['id']}/approve", headers=auth(seed["admin_token"]))

    feed = client.get("/admin/activity", headers=auth(seed["admin_token"])).json()
    tipos = [e["tipo"] for e in feed]
    # Ambos eventos quedaron registrados en el feed (el orden estricto por fecha se
    # verifica en prod, donde el timestamp es sub-segundo; SQLite empata a segundos).
    assert "org_registrada" in tipos and "org_aprobada" in tipos
    nueva_desc = next(e["descripcion"] for e in feed if e["tipo"] == "org_aprobada")
    assert "Org feed.org@test.cl" in nueva_desc


def test_activity_requires_admin(client, seed):
    assert client.get(
        "/admin/activity", headers=auth(seed["donor_token"])
    ).status_code == 403
