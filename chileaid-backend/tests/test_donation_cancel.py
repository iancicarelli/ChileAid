"""Tests de integración de la cancelación de donaciones (soft-cancel).

Cubre las dos vías de cancelación acordadas:
- **Voluntaria del donante** (`POST /donations/{id}/cancel`): solo su propio
  aporte PENDIENTE; revierte lo comprometido y reabre la need si estaba al 100%;
  404 ajeno/inexistente, 409 recibido/ya cancelado, 403 si no es donante.
- **Automática al cerrar una need** (`PATCH /org/needs/{id}/cerrar`): cancela los
  ítems PENDIENTE que la referencian (`motivo=cierre_necesidad`); la donación
  padre pasa a CANCELADA solo si no le queda ningún ítem activo.

También verifica que la recepción (CU-07) ignore los ítems cancelados.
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
    MotivoCancelacion,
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
def cancel_seed(db):
    """Donante + org/centro y dos needs activas (req 100 y 50) en el MISMO centro.

    Devuelve tokens de donante, un segundo donante y la org (con organization_id),
    más los ids de needs y centro.
    """
    s = TestSession()
    donor = User(
        email="donor.cancel@test.cl", password_hash="x", role=UserRole.DONOR,
        nombre="Ana", apellido="Díaz",
    )
    donor2 = User(
        email="donor2.cancel@test.cl", password_hash="x", role=UserRole.DONOR,
        nombre="Beto", apellido="Lara",
    )
    org_user = User(email="org.cancel@test.cl", password_hash="x", role=UserRole.ORG)
    insumo1 = Insumo(nombre="Agua embotellada", categoria=InsumoCategory.AGUA, unidad="litros")
    insumo2 = Insumo(nombre="Arroz", categoria=InsumoCategory.ALIMENTOS, unidad="kg")
    s.add_all([donor, donor2, org_user, insumo1, insumo2])
    s.flush()

    org = Organization(
        user_id=org_user.id, nombre="Org Cancel", rut="55.555.555-5",
        tipo_centro=TipoCentro.CENTRO_ACOPIO, estado=OrganizationStatus.ACTIVA,
    )
    s.add(org)
    s.flush()
    center = Center(
        nombre="Centro Cancel", organization_id=org.id, zona="Zona",
        direccion="Dir 1", estado=CenterStatus.ACTIVO,
    )
    s.add(center)
    s.flush()
    need1 = Need(
        center_id=center.id, insumo_id=insumo1.id, cantidad_requerida=100,
        urgencia=Urgencia.ALTA, estado=NeedStatus.ACTIVA,
    )
    need2 = Need(
        center_id=center.id, insumo_id=insumo2.id, cantidad_requerida=50,
        urgencia=Urgencia.MEDIA, estado=NeedStatus.ACTIVA,
    )
    s.add_all([need1, need2])
    s.commit()
    data = {
        "donor_token": create_access_token({"sub": str(donor.id), "role": "donor"}),
        "donor2_token": create_access_token({"sub": str(donor2.id), "role": "donor"}),
        "org_token": create_access_token(
            {"sub": str(org_user.id), "role": "org", "organization_id": str(org.id)}
        ),
        "need1": str(need1.id),
        "need2": str(need2.id),
    }
    s.close()
    return data


def _create_donation(client, token: str, items: list[dict]) -> str:
    """Crea una donación vía API y devuelve su id."""
    res = client.post("/donations", json={"items": items}, headers=auth(token))
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _need_state(need_id: str) -> tuple[int, int, NeedStatus]:
    """(comprometida, recibida, estado) frescos de una necesidad."""
    s = TestSession()
    try:
        n = s.get(Need, uuid.UUID(need_id))
        return n.cantidad_comprometida, n.cantidad_recibida, n.estado
    finally:
        s.close()


def _donation_state(donation_id: str) -> tuple[DonationStatus, list[DonationItem]]:
    """(estado de la donación, ítems ordenados por need_id) frescos."""
    s = TestSession()
    try:
        d = s.get(Donation, uuid.UUID(donation_id))
        items = sorted(d.items, key=lambda it: str(it.need_id))
        return d.estado, items
    finally:
        s.close()


# --------------------------------------------------------------------------
# Cancelación voluntaria del donante
# --------------------------------------------------------------------------


def test_donor_cancels_own_pending(client, cancel_seed):
    """El donante cancela su pendiente: 200 cancelada, ítem inactivo (motivo
    donante) y se revierte lo comprometido."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 30}],
    )
    assert _need_state(cancel_seed["need1"])[0] == 30

    res = client.post(f"/donations/{did}/cancel", headers=auth(cancel_seed["donor_token"]))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["estado"] == "cancelada"
    assert body["items"][0]["activo"] is False
    assert body["items"][0]["motivoCancelacion"] == "donante"

    comprometida, _, estado = _need_state(cancel_seed["need1"])
    assert comprometida == 0
    assert estado == NeedStatus.ACTIVA


def test_cancel_reopens_completed_need(client, cancel_seed):
    """Cancelar un aporte que había completado la need la reabre a ACTIVA."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 100}],
    )
    # 100/100 → COMPLETADA (RF-04).
    assert _need_state(cancel_seed["need1"])[2] == NeedStatus.COMPLETADA

    res = client.post(f"/donations/{did}/cancel", headers=auth(cancel_seed["donor_token"]))
    assert res.status_code == 200
    comprometida, _, estado = _need_state(cancel_seed["need1"])
    assert comprometida == 0
    assert estado == NeedStatus.ACTIVA


def test_cannot_cancel_others_donation(client, cancel_seed):
    """Un donante no puede cancelar la donación de otro (404, no se revela)."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 30}],
    )
    res = client.post(f"/donations/{did}/cancel", headers=auth(cancel_seed["donor2_token"]))
    assert res.status_code == 404
    # No se tocó lo comprometido.
    assert _need_state(cancel_seed["need1"])[0] == 30


def test_cancel_nonexistent_donation_404(client, cancel_seed):
    res = client.post(
        f"/donations/{uuid.uuid4()}/cancel", headers=auth(cancel_seed["donor_token"])
    )
    assert res.status_code == 404


def test_cannot_cancel_received(client, cancel_seed):
    """Una donación ya recibida no se puede cancelar (409)."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 30}],
    )
    codigo = client.get("/donations", headers=auth(cancel_seed["donor_token"])).json()["items"][0][
        "codigoSeguimiento"
    ]
    conf = client.post(
        "/org/receptions/confirm", json={"codigo": codigo},
        headers=auth(cancel_seed["org_token"]),
    )
    assert conf.status_code == 200, conf.text

    res = client.post(f"/donations/{did}/cancel", headers=auth(cancel_seed["donor_token"]))
    assert res.status_code == 409
    # Lo recibido permanece.
    assert _need_state(cancel_seed["need1"])[1] == 30


def test_cannot_cancel_twice(client, cancel_seed):
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 30}],
    )
    assert client.post(
        f"/donations/{did}/cancel", headers=auth(cancel_seed["donor_token"])
    ).status_code == 200
    res = client.post(f"/donations/{did}/cancel", headers=auth(cancel_seed["donor_token"]))
    assert res.status_code == 409


def test_cancel_requires_donor_role(client, cancel_seed):
    """Una org (no donante) no puede usar el endpoint de cancelación (403)."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 30}],
    )
    res = client.post(f"/donations/{did}/cancel", headers=auth(cancel_seed["org_token"]))
    assert res.status_code == 403


# --------------------------------------------------------------------------
# Auto-cancelación al cerrar una necesidad
# --------------------------------------------------------------------------


def test_close_need_cancels_pending_donation(client, cancel_seed):
    """Cerrar una need cancela el aporte pendiente que solo la referenciaba, con
    motivo cierre_necesidad, y revierte lo comprometido."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [{"needId": cancel_seed["need1"], "cantidad": 30}],
    )
    res = client.patch(
        f"/org/needs/{cancel_seed['need1']}/cerrar", headers=auth(cancel_seed["org_token"])
    )
    assert res.status_code == 200, res.text

    comprometida, _, estado = _need_state(cancel_seed["need1"])
    assert comprometida == 0
    assert estado == NeedStatus.CERRADA

    d_estado, items = _donation_state(did)
    assert d_estado == DonationStatus.CANCELADA
    assert items[0].activo is False
    assert items[0].motivo_cancelacion == MotivoCancelacion.CIERRE_NECESIDAD


def test_close_need_partial_keeps_donation_pending(client, cancel_seed):
    """Si la donación cubre dos needs y se cierra una, solo se cancela ese ítem;
    la donación sigue PENDIENTE."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [
            {"needId": cancel_seed["need1"], "cantidad": 10},
            {"needId": cancel_seed["need2"], "cantidad": 20},
        ],
    )
    client.patch(
        f"/org/needs/{cancel_seed['need1']}/cerrar", headers=auth(cancel_seed["org_token"])
    )

    assert _need_state(cancel_seed["need1"])[0] == 0   # revertido
    assert _need_state(cancel_seed["need2"])[0] == 20  # intacto

    d_estado, items = _donation_state(did)
    assert d_estado == DonationStatus.PENDIENTE
    by_need = {str(it.need_id): it for it in items}
    assert by_need[cancel_seed["need1"]].activo is False
    assert by_need[cancel_seed["need2"]].activo is True


def test_confirm_reception_skips_cancelled_items(client, cancel_seed):
    """Tras cerrar una need, confirmar la recepción recibe solo los ítems activos."""
    did = _create_donation(
        client, cancel_seed["donor_token"],
        [
            {"needId": cancel_seed["need1"], "cantidad": 10},
            {"needId": cancel_seed["need2"], "cantidad": 20},
        ],
    )
    client.patch(
        f"/org/needs/{cancel_seed['need1']}/cerrar", headers=auth(cancel_seed["org_token"])
    )
    codigo = client.get("/donations", headers=auth(cancel_seed["donor_token"])).json()["items"][0][
        "codigoSeguimiento"
    ]
    conf = client.post(
        "/org/receptions/confirm", json={"codigo": codigo},
        headers=auth(cancel_seed["org_token"]),
    )
    assert conf.status_code == 200, conf.text

    assert _need_state(cancel_seed["need1"])[1] == 0   # need cerrada: nada recibido
    assert _need_state(cancel_seed["need2"])[1] == 20  # ítem activo recibido
    assert _donation_state(did)[0] == DonationStatus.RECIBIDO


def test_pending_reception_omits_cancelled_items(client, cancel_seed):
    """El listado de recepciones pendientes no muestra los ítems cancelados."""
    _create_donation(
        client, cancel_seed["donor_token"],
        [
            {"needId": cancel_seed["need1"], "cantidad": 10},
            {"needId": cancel_seed["need2"], "cantidad": 20},
        ],
    )
    client.patch(
        f"/org/needs/{cancel_seed['need1']}/cerrar", headers=auth(cancel_seed["org_token"])
    )
    pend = client.get("/org/receptions/pending", headers=auth(cancel_seed["org_token"])).json()
    assert len(pend) == 1
    need_ids = {it["needId"] for it in pend[0]["items"]}
    assert need_ids == {cancel_seed["need2"]}
