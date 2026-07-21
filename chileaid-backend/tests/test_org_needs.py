"""Tests de integración de la gestión de necesidades (CU-03).

Cubre `POST /org/needs` (alta, regla de unicidad por insumo ACTIVO),
`PUT /org/needs/{id}` (edición contra lo comprometido) y
`PATCH /org/needs/{id}/cerrar` (cierre manual). Trazabilidad con los casos de
prueba de `documentación/TC.md`: TC-CU03-01 (exitoso), TC-CU03-02 (negativo),
TC-CU03-03 (límite).
"""

from __future__ import annotations

import pytest

from app.core.security import create_access_token
from app.models import (
    Center,
    CenterStatus,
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
def needs_seed(db):
    """Org activa con centro, catálogo de 2 insumos y una need ACTIVA de agua
    con comprometido > 0 (para los casos de edición al límite)."""
    s = TestSession()
    agua = Insumo(nombre="Agua embotellada", categoria=InsumoCategory.AGUA, unidad="litros")
    panales = Insumo(nombre="Pañales", categoria=InsumoCategory.HIGIENE, unidad="unidades")
    s.add_all([agua, panales])
    s.flush()

    org_user = User(email="org.needs@test.cl", password_hash="x", role=UserRole.ORG)
    s.add(org_user)
    s.flush()
    org = Organization(
        user_id=org_user.id, nombre="Org Needs", tipo_centro=TipoCentro.AMBOS,
        estado=OrganizationStatus.ACTIVA,
    )
    s.add(org)
    s.flush()
    center = Center(
        nombre="Centro Needs", organization_id=org.id, zona="Z", direccion="D",
        estado=CenterStatus.ACTIVO,
    )
    s.add(center)
    s.flush()
    need_agua = Need(
        center_id=center.id, insumo_id=agua.id, cantidad_requerida=500,
        cantidad_comprometida=200, cantidad_recibida=0,
        urgencia=Urgencia.ALTA, estado=NeedStatus.ACTIVA,
    )
    s.add(need_agua)
    s.flush()
    token = create_access_token(
        {"sub": str(org_user.id), "role": "org", "organization_id": str(org.id)}
    )
    data = {
        "token": token,
        "agua_id": str(agua.id),
        "panales_id": str(panales.id),
        "need_agua_id": str(need_agua.id),
    }
    s.commit()
    s.close()
    return data


# --- TC-CU03-01: creación exitosa ---


def test_create_need_201_nace_activa_sin_compromisos(client, needs_seed):
    """TC-CU03-01: alta de una necesidad nueva → 201, activa, contadores en 0."""
    res = client.post(
        "/org/needs",
        headers=auth(needs_seed["token"]),
        json={"insumoId": needs_seed["panales_id"], "cantidadRequerida": 200, "urgencia": "alta"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["estado"] == "activa"
    assert body["cantidadComprometida"] == 0
    assert body["cantidadRecibida"] == 0
    assert body["cobertura"] == 0
    assert body["insumo"]["nombre"] == "Pañales"

    # Visible de inmediato en la consulta pública del centro (CU-04).
    needs = client.get("/org/needs", headers=auth(needs_seed["token"])).json()
    assert {n["insumo"]["nombre"] for n in needs} == {"Agua embotellada", "Pañales"}


# --- TC-CU03-02: duplicado de insumo activo ---


def test_create_need_insumo_duplicado_activo_409(client, needs_seed):
    """TC-CU03-02: ya hay una need ACTIVA de agua → 409, se sugiere editar."""
    res = client.post(
        "/org/needs",
        headers=auth(needs_seed["token"]),
        json={"insumoId": needs_seed["agua_id"], "cantidadRequerida": 100, "urgencia": "media"},
    )
    assert res.status_code == 409, res.text
    assert "necesidad activa" in res.json()["detail"]


def test_create_need_duplicado_cerrada_no_bloquea(client, needs_seed):
    """Complemento de TC-CU03-02: una need CERRADA del mismo insumo no bloquea
    volver a solicitarlo (la unicidad es solo entre ACTIVAS)."""
    cerrar = client.patch(
        f"/org/needs/{needs_seed['need_agua_id']}/cerrar",
        headers=auth(needs_seed["token"]),
    )
    assert cerrar.status_code == 200, cerrar.text

    res = client.post(
        "/org/needs",
        headers=auth(needs_seed["token"]),
        json={"insumoId": needs_seed["agua_id"], "cantidadRequerida": 50, "urgencia": "baja"},
    )
    assert res.status_code == 201, res.text


# --- TC-CU03-03: edición en el límite de lo comprometido ---


def test_update_need_baja_exactamente_a_lo_comprometido_200(client, needs_seed):
    """TC-CU03-03 (borde aceptado): requerida = comprometido (200) → 200.

    La cobertura queda en 100 pero la need sigue ACTIVA: el paso automático a
    COMPLETADA ocurre solo al comprometer aportes (RF-04), no al editar la meta.
    """
    res = client.put(
        f"/org/needs/{needs_seed['need_agua_id']}",
        headers=auth(needs_seed["token"]),
        json={"cantidadRequerida": 200, "urgencia": "alta"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["cobertura"] == 100
    assert body["estado"] == "activa"


def test_update_need_bajo_lo_comprometido_422(client, needs_seed):
    """TC-CU03-03 (borde rechazado): requerida 199 < comprometido 200 → 422
    con el mínimo permitido en el detalle."""
    res = client.put(
        f"/org/needs/{needs_seed['need_agua_id']}",
        headers=auth(needs_seed["token"]),
        json={"cantidadRequerida": 199, "urgencia": "alta"},
    )
    assert res.status_code == 422, res.text
    assert "(200)" in res.json()["detail"]


def test_update_need_cerrada_409_precede_al_422(client, needs_seed):
    """Regla de precedencia: sobre una need CERRADA gana el 409 de estado
    inmutable aunque la cantidad también viole el límite."""
    client.patch(
        f"/org/needs/{needs_seed['need_agua_id']}/cerrar",
        headers=auth(needs_seed["token"]),
    )
    res = client.put(
        f"/org/needs/{needs_seed['need_agua_id']}",
        headers=auth(needs_seed["token"]),
        json={"cantidadRequerida": 1, "urgencia": "alta"},
    )
    assert res.status_code == 409, res.text


# --- Cierre manual (flujo alternativo 3.b de CU-03) ---


def test_cerrar_need_activa_200_y_ya_cerrada_409(client, needs_seed):
    """El cierre manual solo aplica a una ACTIVA; el segundo intento da 409."""
    url = f"/org/needs/{needs_seed['need_agua_id']}/cerrar"
    first = client.patch(url, headers=auth(needs_seed["token"]))
    assert first.status_code == 200, first.text
    assert first.json()["estado"] == "cerrada"

    second = client.patch(url, headers=auth(needs_seed["token"]))
    assert second.status_code == 409, second.text
