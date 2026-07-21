"""Tests del vínculo centro↔emergencia gestionado por la organización.

La org vincula su propio centro a una emergencia ACTIVA vía el campo `emergencyId`
de `POST/PUT /org/center` (no un endpoint aparte): puede vincular, cambiar y
desvincular. Solo se permite una emergencia activa; un vínculo histórico a una
cerrada se conserva y no bloquea editar otros campos. También verifica que el
nombre de la emergencia viaje al `CenterDTO` público del donante.
"""

from __future__ import annotations

from tests.conftest import auth

CENTER_BODY = {"nombre": "Centro X", "direccion": "Dir 1", "zona": "Angol"}


def _crear_emergencia(client, admin_token, nombre="Incendio Victoria") -> dict:
    return client.post(
        "/admin/emergencies",
        json={"nombre": nombre, "tipo": "incendio", "zona": "Araucanía",
              "fechaInicio": "2026-07-01"},
        headers=auth(admin_token),
    ).json()


def test_create_center_linked_to_active_emergency(client, seed):
    em = _crear_emergencia(client, seed["admin_token"])
    res = client.post(
        "/org/center",
        json={**CENTER_BODY, "emergencyId": em["id"]},
        headers=auth(seed["org_token"]),
    )
    assert res.status_code == 201, res.text
    emergencia = res.json()["emergencia"]
    assert emergencia is not None
    assert emergencia["id"] == em["id"]
    assert emergencia["nombre"] == "Incendio Victoria"
    assert emergencia["estado"] == "activa"


def test_create_center_without_emergency_is_null(client, seed):
    res = client.post("/org/center", json=CENTER_BODY, headers=auth(seed["org_token"]))
    assert res.status_code == 201
    assert res.json()["emergencia"] is None


def test_link_to_closed_emergency_422(client, seed):
    em = _crear_emergencia(client, seed["admin_token"])
    client.post(f"/admin/emergencies/{em['id']}/close", headers=auth(seed["admin_token"]))
    res = client.post(
        "/org/center",
        json={**CENTER_BODY, "emergencyId": em["id"]},
        headers=auth(seed["org_token"]),
    )
    assert res.status_code == 422


def test_link_to_nonexistent_emergency_404(client, seed):
    import uuid
    res = client.post(
        "/org/center",
        json={**CENTER_BODY, "emergencyId": str(uuid.uuid4())},
        headers=auth(seed["org_token"]),
    )
    assert res.status_code == 404


def test_update_can_change_and_unlink(client, seed):
    em1 = _crear_emergencia(client, seed["admin_token"], "Incendio A")
    em2 = _crear_emergencia(client, seed["admin_token"], "Incendio B")
    client.post(
        "/org/center", json={**CENTER_BODY, "emergencyId": em1["id"]},
        headers=auth(seed["org_token"]),
    )
    # Cambiar a otra emergencia activa.
    r1 = client.put(
        "/org/center", json={**CENTER_BODY, "emergencyId": em2["id"]},
        headers=auth(seed["org_token"]),
    )
    assert r1.status_code == 200
    assert r1.json()["emergencia"]["id"] == em2["id"]
    # Desvincular (null).
    r2 = client.put("/org/center", json=CENTER_BODY, headers=auth(seed["org_token"]))
    assert r2.status_code == 200
    assert r2.json()["emergencia"] is None


def test_edit_other_fields_keeps_historical_closed_link(client, seed):
    """Editar otros campos de un centro atado a una emergencia YA cerrada no falla
    (el vínculo no cambia, así que no se re-valida 'solo activa')."""
    em = _crear_emergencia(client, seed["admin_token"])
    client.post(
        "/org/center", json={**CENTER_BODY, "emergencyId": em["id"]},
        headers=auth(seed["org_token"]),
    )
    client.post(f"/admin/emergencies/{em['id']}/close", headers=auth(seed["admin_token"]))

    # PUT reenviando el mismo emergencyId (ahora cerrado) + cambio de nombre.
    res = client.put(
        "/org/center",
        json={**CENTER_BODY, "nombre": "Centro X (editado)", "emergencyId": em["id"]},
        headers=auth(seed["org_token"]),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["nombre"] == "Centro X (editado)"
    assert body["emergencia"]["id"] == em["id"]
    assert body["emergencia"]["estado"] == "cerrada"  # histórico conservado


def test_public_centerdto_exposes_emergencia_nombre(client, seed):
    """El nombre de la emergencia viaja al CenterDTO público (para el badge)."""
    em = _crear_emergencia(client, seed["admin_token"], "Incendio Específico")
    client.post(
        "/org/center", json={**CENTER_BODY, "emergencyId": em["id"]},
        headers=auth(seed["org_token"]),
    )
    centros = client.get("/centers").json()  # público, sin token
    assert len(centros) == 1
    assert centros[0]["emergenciaNombre"] == "Incendio Específico"
    assert centros[0]["emergenciaId"] == em["id"]
    assert centros[0]["tipoEmergencia"] == "incendio"
