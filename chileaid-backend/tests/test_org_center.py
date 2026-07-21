"""Tests de integración de POST /org/center (crear centro, CU-08).

Las orgs del seed de test NO tienen centro (GET /org/center → 404), así que
sirven directo para el alta.
"""

from __future__ import annotations

import pytest

from tests.conftest import auth

BASE = {
    "nombre": "Centro de Acopio Org Activa",
    "direccion": "Av. Siempre Viva 742",
    "zona": "Los Ángeles",
    "horarioAtencion": "Lunes a Viernes 09:00 - 18:00",
}


def test_org_starts_without_center(client, seed):
    """Precondición: la org del seed aún no tiene centro (404)."""
    res = client.get("/org/center", headers=auth(seed["org_token"]))
    assert res.status_code == 404


def test_post_creates_center(client, seed):
    """POST crea el centro: 201 con OrgCenterDTO; sin needs → totales 0, critico."""
    res = client.post("/org/center", json=BASE, headers=auth(seed["org_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["nombre"] == BASE["nombre"]
    assert body["direccion"] == BASE["direccion"]
    assert body["zona"] == BASE["zona"]
    assert body["horarioAtencion"] == BASE["horarioAtencion"]
    # Sin coordenadas → null; sin necesidades → totales en 0 y saturación crítica.
    assert body["latitud"] is None and body["longitud"] is None
    assert body["necesidades"] == []
    assert body["estado"] == "critico"
    assert body["totales"] == {
        "cantidadRequerida": 0,
        "cantidadComprometida": 0,
        "cantidadRecibida": 0,
        "coberturaGeneral": 0,
    }

    # El centro queda persistido: el GET que antes daba 404 ahora lo devuelve.
    again = client.get("/org/center", headers=auth(seed["org_token"]))
    assert again.status_code == 200
    assert again.json()["nombre"] == BASE["nombre"]


def test_post_with_valid_coords(client, seed):
    """POST con ambas coordenadas válidas las persiste y las refleja."""
    payload = {**BASE, "latitud": -37.4697, "longitud": -72.3522}
    res = client.post("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["latitud"] == -37.4697
    assert body["longitud"] == -72.3522


def test_created_center_appears_on_public_map_with_coords(client, seed):
    """El centro recién creado aparece en `GET /centers` (fuente del mapa) con
    sus coordenadas intactas, aunque todavía no tenga necesidades.

    Cierra el camino que alimenta el marcador del mapa: POST /org/center →
    GET /centers → CenterDTO.latitud/longitud (el orden [lat, lng] lo consume
    `MapView` al plotear).
    """
    lat, lng = -37.4697, -72.3522
    payload = {**BASE, "latitud": lat, "longitud": lng}
    created = client.post("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert created.status_code == 201
    created_id = created.json()["id"]

    # Público, sin token: es exactamente lo que pide el mapa (`getAllCenters`).
    listing = client.get("/centers")
    assert listing.status_code == 200
    centers = {c["id"]: c for c in listing.json()}

    assert created_id in centers, "el centro nuevo no aparece en GET /centers"
    on_map = centers[created_id]
    assert on_map["latitud"] == lat
    assert on_map["longitud"] == lng
    assert on_map["nombre"] == BASE["nombre"]


def test_post_twice_returns_409(client, seed):
    """Una org tiene máximo un centro: el segundo POST → 409."""
    first = client.post("/org/center", json=BASE, headers=auth(seed["org_token"]))
    assert first.status_code == 201
    second = client.post("/org/center", json=BASE, headers=auth(seed["org_token"]))
    assert second.status_code == 409
    assert second.json()["detail"] == "La organización ya tiene un centro registrado"


def test_post_only_one_coord_returns_422(client, seed):
    """Una coordenada suelta (sin la otra) → 422."""
    payload = {**BASE, "latitud": -37.4697}
    res = client.post("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 422


def test_post_coord_out_of_range_returns_422(client, seed):
    """Coordenada fuera de rango → 422."""
    payload = {**BASE, "latitud": -120.0, "longitud": -72.0}
    res = client.post("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 422


def test_post_blank_nombre_returns_422(client, seed):
    """nombre vacío/solo espacios → 422."""
    payload = {**BASE, "nombre": "   "}
    res = client.post("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 422


@pytest.mark.parametrize("role", ["donor_token", "admin_token"])
def test_post_forbidden_for_non_org(client, seed, role):
    """Solo role=org puede crear su centro; donante/admin → 403."""
    res = client.post("/org/center", json=BASE, headers=auth(seed[role]))
    assert res.status_code == 403


# ----------------------------------------------------------------------------
# PUT /org/center (editar centro)
# ----------------------------------------------------------------------------


def test_put_without_center_returns_404(client, seed):
    """Editar sin centro aún → 404 (corresponde POST)."""
    res = client.put("/org/center", json=BASE, headers=auth(seed["org_token"]))
    assert res.status_code == 404


def test_put_updates_fields(client, seed):
    """PUT edita los campos y un GET posterior lo refleja (sin tocar otra cosa)."""
    created = client.post("/org/center", json=BASE, headers=auth(seed["org_token"]))
    assert created.status_code == 201

    payload = {
        "nombre": "Centro Renombrado",
        "direccion": "Nueva Dirección 999",
        "zona": "Angol Centro",
        "horarioAtencion": "Solo fines de semana",
        "latitud": -37.7975,
        "longitud": -72.7164,
    }
    res = client.put("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["nombre"] == "Centro Renombrado"
    assert body["direccion"] == "Nueva Dirección 999"
    assert body["zona"] == "Angol Centro"
    assert body["horarioAtencion"] == "Solo fines de semana"
    assert body["latitud"] == -37.7975 and body["longitud"] == -72.7164

    again = client.get("/org/center", headers=auth(seed["org_token"])).json()
    assert again["nombre"] == "Centro Renombrado"
    assert again["latitud"] == -37.7975


def test_put_can_clear_coords(client, seed):
    """PUT con coords omitidas las deja en null (ambas o ninguna)."""
    client.post(
        "/org/center",
        json={**BASE, "latitud": -37.46, "longitud": -72.35},
        headers=auth(seed["org_token"]),
    )
    res = client.put("/org/center", json=BASE, headers=auth(seed["org_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["latitud"] is None and body["longitud"] is None


def test_put_only_one_coord_returns_422(client, seed):
    """Una coordenada suelta en el PUT → 422 (misma validación que el alta)."""
    client.post("/org/center", json=BASE, headers=auth(seed["org_token"]))
    res = client.put(
        "/org/center",
        json={**BASE, "longitud": -72.0},
        headers=auth(seed["org_token"]),
    )
    assert res.status_code == 422


def test_put_blank_nombre_returns_422(client, seed):
    """nombre vacío en el PUT → 422."""
    client.post("/org/center", json=BASE, headers=auth(seed["org_token"]))
    res = client.put(
        "/org/center", json={**BASE, "nombre": "  "}, headers=auth(seed["org_token"])
    )
    assert res.status_code == 422


@pytest.mark.parametrize("role", ["donor_token", "admin_token"])
def test_put_forbidden_for_non_org(client, seed, role):
    """Solo role=org puede editar su centro; donante/admin → 403."""
    res = client.put("/org/center", json=BASE, headers=auth(seed[role]))
    assert res.status_code == 403
