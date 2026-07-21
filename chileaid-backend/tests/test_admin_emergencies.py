"""Tests de integración de la gestión de emergencias por el admin.

Cubre `POST /admin/emergencies` (alta, validación), `GET /admin/emergencies`
(lista activas + cerradas, filtro por estado) y `POST /admin/emergencies/{id}/close`
(cierre, 404/409), más la autorización por rol.
"""

from __future__ import annotations

import uuid

from tests.conftest import auth


def _crear(client, token, **over) -> dict:
    body = {
        "nombre": "Incendio Test Norte",
        "tipo": "incendio",
        "zona": "Bío Bío",
        "fechaInicio": "2026-07-01",
    }
    body.update(over)
    return client.post("/admin/emergencies", json=body, headers=auth(token))


def test_create_emergency_201(client, seed):
    res = _crear(client, seed["admin_token"])
    assert res.status_code == 201, res.text
    b = res.json()
    assert b["nombre"] == "Incendio Test Norte"
    assert b["tipo"] == "incendio"
    assert b["estado"] == "activa"
    assert b["totalCentros"] == 0  # sin centros vinculados aún
    assert b["cobertura"] == 0
    assert b["fechaInicio"] == "2026-07-01"


def test_create_emergency_invalid_tipo_422(client, seed):
    assert _crear(client, seed["admin_token"], tipo="tsunami").status_code == 422


def test_create_emergency_empty_nombre_422(client, seed):
    assert _crear(client, seed["admin_token"], nombre="   ").status_code == 422


def test_create_emergency_bad_date_422(client, seed):
    assert _crear(client, seed["admin_token"], fechaInicio="01-07-2026").status_code == 422


def test_list_includes_activas_y_cerradas(client, seed):
    """El listado admin trae también las cerradas (a diferencia del público)."""
    e1 = _crear(client, seed["admin_token"], nombre="E1").json()
    _crear(client, seed["admin_token"], nombre="E2")
    client.post(
        f"/admin/emergencies/{e1['id']}/close", headers=auth(seed["admin_token"])
    )

    todas = client.get("/admin/emergencies", headers=auth(seed["admin_token"])).json()
    estados = {e["nombre"]: e["estado"] for e in todas}
    assert estados == {"E1": "cerrada", "E2": "activa"}


def test_list_filter_estado(client, seed):
    e1 = _crear(client, seed["admin_token"], nombre="E1").json()
    _crear(client, seed["admin_token"], nombre="E2")
    client.post(
        f"/admin/emergencies/{e1['id']}/close", headers=auth(seed["admin_token"])
    )

    activas = client.get(
        "/admin/emergencies?estado=activa", headers=auth(seed["admin_token"])
    ).json()
    assert [e["nombre"] for e in activas] == ["E2"]
    cerradas = client.get(
        "/admin/emergencies?estado=cerrada", headers=auth(seed["admin_token"])
    ).json()
    assert [e["nombre"] for e in cerradas] == ["E1"]


def test_list_invalid_estado_422(client, seed):
    res = client.get(
        "/admin/emergencies?estado=pausada", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 422


def test_close_emergency_200(client, seed):
    e = _crear(client, seed["admin_token"]).json()
    res = client.post(
        f"/admin/emergencies/{e['id']}/close", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 200, res.text
    assert res.json()["estado"] == "cerrada"


def test_close_already_closed_409(client, seed):
    e = _crear(client, seed["admin_token"]).json()
    client.post(f"/admin/emergencies/{e['id']}/close", headers=auth(seed["admin_token"]))
    res = client.post(
        f"/admin/emergencies/{e['id']}/close", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 409


def test_close_nonexistent_404(client, seed):
    res = client.post(
        f"/admin/emergencies/{uuid.uuid4()}/close", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 404


def test_emergencies_require_admin_role(client, seed):
    """Una org/donante no puede gestionar emergencias (403)."""
    assert client.get(
        "/admin/emergencies", headers=auth(seed["org_token"])
    ).status_code == 403
    assert _crear(client, seed["donor_token"]).status_code == 403
