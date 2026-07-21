"""Pruebas de humo (smoke) — camino crítico contra un ambiente desplegado.

Trazabilidad con `documentación/TC.md`:

- TC-CU17-01  login exitoso           → test_tc_cu17_01_login_donante
- TC-CU01-01  registro de org         → test_tc_cu01_01_registro_organizacion  (mutating)
- TC-CU04-01  consulta de necesidades → test_tc_cu04_01_listado_y_necesidades
- TC-CU11-01  centros en el mapa      → test_tc_cu11_01_centros_georreferenciados
                                        (a nivel de API; el marcador visual se
                                        verifica en E2E-1)
- TC-CU05-01 + TC-CU07-01             → test_tc_cu05_01_y_tc_cu07_01_ciclo_donacion (mutating)

Contra producción correr solo las de lectura: ``pytest smoke -m "smoke and not mutating"``.
"""

from __future__ import annotations

import re

import pytest

from helpers import (
    DONOR,
    ORG,
    bearer,
    find_center_with_open_need,
    login_token,
    unique_email,
)

pytestmark = pytest.mark.smoke


def test_health_check(api):
    """El backend responde: sin esto no hay nada más que probar."""
    res = api.get("/")
    assert res.status_code == 200
    assert res.json() == {"message": "Backend is running"}


def test_stats_publicas(api):
    """La landing pública recibe sus métricas (primer contacto de todo visitante)."""
    res = api.get("/stats")
    assert res.status_code == 200
    stats = res.json()
    assert len(stats) >= 1
    assert {"value", "label"} <= set(stats[0].keys())


def test_tc_cu17_01_login_donante(api):
    """TC-CU17-01: credenciales válidas → token de sesión. Sin login no hay nada
    más que probar."""
    token = login_token(api, DONOR)
    me = api.get("/auth/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.json()["role"] == "donor"


def test_tc_cu04_01_listado_y_necesidades(api):
    """TC-CU04-01: la función pública más visitada — listar centros y ver las
    necesidades activas de uno."""
    centers = api.get("/centers")
    assert centers.status_code == 200
    listado = centers.json()
    assert len(listado) >= 1, "El ambiente no tiene centros publicados"

    center_id = listado[0]["id"]
    detail = api.get(f"/centers/{center_id}")
    assert detail.status_code == 200
    assert detail.json()["nombre"]

    needs = api.get(f"/centers/{center_id}/needs")
    assert needs.status_code == 200
    for need in needs.json():
        assert need["estado"] == "activa"


def test_tc_cu11_01_centros_georreferenciados(api):
    """TC-CU11-01 (nivel API): el mapa depende de que existan centros con
    coordenadas; verifica el insumo de datos del mapa y la dependencia de
    geocodificación ya resuelta."""
    centers = api.get("/centers").json()
    con_coords = [
        c for c in centers if c.get("latitud") is not None and c.get("longitud") is not None
    ]
    assert con_coords, "Ningún centro tiene coordenadas: el mapa saldría vacío"
    for c in con_coords:
        assert -90 <= c["latitud"] <= 90
        assert -180 <= c["longitud"] <= 180


@pytest.mark.mutating
def test_tc_cu01_01_registro_organizacion(api):
    """TC-CU01-01: alta de un actor clave. La org queda pendiente y sin sesión."""
    res = api.post(
        "/auth/register/org",
        json={
            "nombre": "Org Smoke Test",
            "tipoCentro": "centro_acopio",
            "region": "Biobío",
            "direccion": "Calle Smoke 123",
            "contactoNombre": "Smoke Tester",
            "email": unique_email("org.smoke"),
            "telefono": "+56900000000",
            "password": "secreta123",
            "confirmPassword": "secreta123",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["success"] is True
    assert body["token"] is None  # pendiente de aprobación: no inicia sesión


@pytest.mark.mutating
def test_tc_cu05_01_y_tc_cu07_01_ciclo_donacion(api):
    """Corazón del negocio: comprometer un aporte (TC-CU05-01) y que la org
    cierre el ciclo confirmando la recepción (TC-CU07-01)."""
    donor_token = login_token(api, DONOR)
    org_token = login_token(api, ORG)
    _, need = find_center_with_open_need(api, org_token)

    # TC-CU05-01: compromiso de 1 unidad → 201 con código CA-XXXXXXXX.
    donation = api.post(
        "/donations",
        headers=bearer(donor_token),
        json={"items": [{"needId": need["id"], "cantidad": 1}]},
    )
    assert donation.status_code == 201, donation.text
    body = donation.json()
    codigo = body["codigoSeguimiento"]
    assert re.fullmatch(r"CA-[0-9A-Fa-f]{8}", codigo), codigo
    assert body["estado"] == "pendiente"

    # TC-CU07-01: la org valida el código y confirma la recepción física.
    confirm = api.post(
        "/org/receptions/confirm", headers=bearer(org_token), json={"codigo": codigo}
    )
    assert confirm.status_code == 200, confirm.text

    # El ciclo quedó cerrado: el donante ve su aporte "recibido" (CU-06) y el
    # insumo aparece en el stock del centro (CU-08).
    donations = api.get("/donations", headers=bearer(donor_token)).json()["items"]
    mine = next(d for d in donations if d["codigoSeguimiento"] == codigo)
    assert mine["estado"] == "recibido"

    stock = api.get("/org/stock", headers=bearer(org_token)).json()
    assert any(s["cantidadDisponible"] >= 0 for s in stock)
    assert any(s["insumoNombre"] == need["insumo"]["nombre"] for s in stock)
