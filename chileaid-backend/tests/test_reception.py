"""Tests de integración de las recepciones de la organización (CU-07).

Cubre: la lista de pendientes solo muestra donaciones del propio centro;
confirmar un código válido marca `recibido` e incrementa `cantidad_recibida`;
confirmar un código de otro centro → 403; inexistente → 404; dos veces → 409.
"""

from __future__ import annotations

import uuid

import pytest

from app.core.security import create_access_token
from app.models import (
    Center,
    CenterStatus,
    Donation,
    DonationItem,
    DonationStatus,
    Insumo,
    InsumoCategory,
    Need,
    NeedStatus,
    Organization,
    OrganizationStatus,
    TipoCentro,
    Urgencia,
    User,
    UserRole,
)
from tests.conftest import TestSession, auth


@pytest.fixture()
def reception_seed(db):
    """Dos orgs con centro propio + un donante con una donación pendiente en cada centro.

    Devuelve tokens de ambas orgs y los códigos de seguimiento de cada donación.
    """
    s = TestSession()
    donor = User(
        email="donor.cu07@test.cl", password_hash="x", role=UserRole.DONOR,
        nombre="Ana", apellido="Díaz",
    )
    org_a_user = User(email="orga.cu07@test.cl", password_hash="x", role=UserRole.ORG)
    org_b_user = User(email="orgb.cu07@test.cl", password_hash="x", role=UserRole.ORG)
    agua = Insumo(nombre="Agua embotellada", categoria=InsumoCategory.AGUA, unidad="litros")
    arroz = Insumo(nombre="Arroz", categoria=InsumoCategory.ALIMENTOS, unidad="kg")
    s.add_all([donor, org_a_user, org_b_user, agua, arroz])
    s.flush()

    org_a = Organization(
        user_id=org_a_user.id, nombre="Org A", rut="55.555.555-5",
        tipo_centro=TipoCentro.CENTRO_ACOPIO, estado=OrganizationStatus.ACTIVA,
    )
    org_b = Organization(
        user_id=org_b_user.id, nombre="Org B", rut="66.666.666-6",
        tipo_centro=TipoCentro.CENTRO_ACOPIO, estado=OrganizationStatus.ACTIVA,
    )
    s.add_all([org_a, org_b])
    s.flush()

    center_a = Center(
        nombre="Centro A", organization_id=org_a.id, zona="ZA", direccion="DA",
        estado=CenterStatus.ACTIVO,
    )
    center_b = Center(
        nombre="Centro B", organization_id=org_b.id, zona="ZB", direccion="DB",
        estado=CenterStatus.ACTIVO,
    )
    s.add_all([center_a, center_b])
    s.flush()

    need_a = Need(
        center_id=center_a.id, insumo_id=agua.id, cantidad_requerida=100,
        cantidad_comprometida=30, urgencia=Urgencia.ALTA, estado=NeedStatus.ACTIVA,
    )
    need_b = Need(
        center_id=center_b.id, insumo_id=arroz.id, cantidad_requerida=80,
        cantidad_comprometida=20, urgencia=Urgencia.MEDIA, estado=NeedStatus.ACTIVA,
    )
    s.add_all([need_a, need_b])
    s.flush()

    don_a = Donation(
        donor_id=donor.id, codigo_seguimiento="CA-AAAA1111",
        estado=DonationStatus.PENDIENTE,
    )
    don_a.items = [DonationItem(need_id=need_a.id, cantidad=30)]
    don_b = Donation(
        donor_id=donor.id, codigo_seguimiento="CA-BBBB2222",
        estado=DonationStatus.PENDIENTE,
    )
    don_b.items = [DonationItem(need_id=need_b.id, cantidad=20)]
    s.add_all([don_a, don_b])
    s.commit()

    data = {
        "orga_token": create_access_token(
            {"sub": str(org_a_user.id), "role": "org", "organization_id": str(org_a.id)}
        ),
        "orgb_token": create_access_token(
            {"sub": str(org_b_user.id), "role": "org", "organization_id": str(org_b.id)}
        ),
        "codigo_a": "CA-AAAA1111",
        "codigo_b": "CA-BBBB2222",
        "need_a": str(need_a.id),
        "need_b": str(need_b.id),
    }
    s.close()
    return data


def _need_recibida(need_id: str) -> int:
    s = TestSession()
    try:
        return s.get(Need, uuid.UUID(need_id)).cantidad_recibida
    finally:
        s.close()


def _donation_estado(codigo: str) -> DonationStatus:
    s = TestSession()
    try:
        from sqlalchemy import select
        d = s.scalar(select(Donation).where(Donation.codigo_seguimiento == codigo))
        return d.estado
    finally:
        s.close()


# ---------------------------------------------------------------------------
# GET /org/receptions/pending
# ---------------------------------------------------------------------------


def test_pending_lists_only_own_center(client, reception_seed):
    """Cada org solo ve la donación pendiente de SU centro."""
    res_a = client.get(
        "/org/receptions/pending", headers=auth(reception_seed["orga_token"])
    )
    assert res_a.status_code == 200
    body_a = res_a.json()
    assert len(body_a) == 1
    rec = body_a[0]
    assert rec["codigoSeguimiento"] == reception_seed["codigo_a"]
    assert rec["donationId"] and rec["createdAt"]
    assert rec["items"] == [
        {"needId": reception_seed["need_a"], "insumoNombre": "Agua embotellada", "cantidad": 30}
    ]

    res_b = client.get(
        "/org/receptions/pending", headers=auth(reception_seed["orgb_token"])
    )
    assert res_b.status_code == 200
    body_b = res_b.json()
    assert len(body_b) == 1
    assert body_b[0]["codigoSeguimiento"] == reception_seed["codigo_b"]


def test_pending_excludes_confirmed(client, reception_seed):
    """Una donación ya confirmada deja de aparecer en pendientes."""
    client.post(
        "/org/receptions/confirm",
        json={"codigo": reception_seed["codigo_a"]},
        headers=auth(reception_seed["orga_token"]),
    )
    res = client.get(
        "/org/receptions/pending", headers=auth(reception_seed["orga_token"])
    )
    assert res.json() == []


def test_pending_forbidden_for_non_org(client, seed):
    """role=donor/admin → 403."""
    for tok in ("donor_token", "admin_token"):
        res = client.get("/org/receptions/pending", headers=auth(seed[tok]))
        assert res.status_code == 403


# ---------------------------------------------------------------------------
# POST /org/receptions/confirm
# ---------------------------------------------------------------------------


def test_confirm_valid_updates_estado_and_recibida(client, reception_seed):
    """Confirmar un código propio → recibido + incrementa cantidad_recibida."""
    res = client.post(
        "/org/receptions/confirm",
        json={"codigo": reception_seed["codigo_a"]},
        headers=auth(reception_seed["orga_token"]),
    )
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["codigoSeguimiento"] == reception_seed["codigo_a"]
    assert body["estado"] == "recibido"

    assert _donation_estado(reception_seed["codigo_a"]) == DonationStatus.RECIBIDO
    assert _need_recibida(reception_seed["need_a"]) == 30  # 0 → 30


def test_confirm_other_center_returns_403(client, reception_seed):
    """Org B intenta confirmar el código de Org A → 403, sin tocar nada."""
    res = client.post(
        "/org/receptions/confirm",
        json={"codigo": reception_seed["codigo_a"]},
        headers=auth(reception_seed["orgb_token"]),
    )
    assert res.status_code == 403
    # No se confirmó ni se incrementó nada.
    assert _donation_estado(reception_seed["codigo_a"]) == DonationStatus.PENDIENTE
    assert _need_recibida(reception_seed["need_a"]) == 0


def test_confirm_unknown_code_returns_404(client, reception_seed):
    """Código inexistente → 404."""
    res = client.post(
        "/org/receptions/confirm",
        json={"codigo": "CA-NOEXISTE"},
        headers=auth(reception_seed["orga_token"]),
    )
    assert res.status_code == 404


def test_confirm_twice_returns_409(client, reception_seed):
    """Confirmar dos veces el mismo código → 409 la segunda vez."""
    ok = client.post(
        "/org/receptions/confirm",
        json={"codigo": reception_seed["codigo_a"]},
        headers=auth(reception_seed["orga_token"]),
    )
    assert ok.status_code == 200

    again = client.post(
        "/org/receptions/confirm",
        json={"codigo": reception_seed["codigo_a"]},
        headers=auth(reception_seed["orga_token"]),
    )
    assert again.status_code == 409
    # La cantidad recibida no se duplica.
    assert _need_recibida(reception_seed["need_a"]) == 30


def test_confirm_forbidden_for_non_org(client, seed):
    """role=donor/admin → 403."""
    for tok in ("donor_token", "admin_token"):
        res = client.post(
            "/org/receptions/confirm",
            json={"codigo": "CA-AAAA1111"},
            headers=auth(seed[tok]),
        )
        assert res.status_code == 403
