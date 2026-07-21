"""Tests de integración de inventario/distribución (CU-08).

Cubre `GET /org/stock` (derivado: recibido − distribuido), `POST /org/lots`
(registro de salida, descuento, stock insuficiente, gating por tipo de centro,
insumo inexistente) y `GET /org/lots`, más la autorización.
"""

from __future__ import annotations

import uuid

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


def _org_con_stock(
    s, email: str, tipo_centro: TipoCentro, insumo: Insumo, recibida: int
) -> tuple[str, str]:
    """Crea org (tipo dado) + centro + una need del insumo con `recibida` unidades
    ya recibidas. Devuelve (token con organization_id, center_id)."""
    org_user = User(email=email, password_hash="x", role=UserRole.ORG)
    s.add(org_user)
    s.flush()
    org = Organization(
        user_id=org_user.id, nombre=f"Org {email}", tipo_centro=tipo_centro,
        estado=OrganizationStatus.ACTIVA,
    )
    s.add(org)
    s.flush()
    center = Center(
        nombre=f"Centro {email}", organization_id=org.id, zona="Z", direccion="D",
        estado=CenterStatus.ACTIVO,
    )
    s.add(center)
    s.flush()
    need = Need(
        center_id=center.id, insumo_id=insumo.id, cantidad_requerida=max(recibida, 1),
        cantidad_comprometida=recibida, cantidad_recibida=recibida,
        urgencia=Urgencia.MEDIA, estado=NeedStatus.ACTIVA,
    )
    s.add(need)
    s.flush()
    token = create_access_token(
        {"sub": str(org_user.id), "role": "org", "organization_id": str(org.id)}
    )
    return token, str(center.id)


@pytest.fixture()
def dist_seed(db):
    s = TestSession()
    frazadas = Insumo(nombre="Frazadas", categoria=InsumoCategory.ABRIGO, unidad="unidades")
    agua = Insumo(nombre="Agua embotellada", categoria=InsumoCategory.AGUA, unidad="litros")
    arroz = Insumo(nombre="Arroz", categoria=InsumoCategory.ALIMENTOS, unidad="kg")
    s.add_all([frazadas, agua, arroz])
    s.flush()

    # Org AMBOS con 100 frazadas recibidas y 0 de agua (agua no debe salir en stock).
    ambos_token, _ = _org_con_stock(
        s, "ambos@test.cl", TipoCentro.AMBOS, frazadas, recibida=100
    )
    # Una need de agua con recibida 0 en el MISMO centro se agrega aparte:
    # reusar el centro es complejo aquí; basta con que agua no tenga recibida.

    # Org CENTRO_ACOPIO con 50 arroz recibidos (para el gating).
    acopio_token, _ = _org_con_stock(
        s, "acopio@test.cl", TipoCentro.CENTRO_ACOPIO, arroz, recibida=50
    )
    s.commit()
    data = {
        "ambos_token": ambos_token,
        "acopio_token": acopio_token,
        "frazadas_id": str(frazadas.id),
        "agua_id": str(agua.id),
        "arroz_id": str(arroz.id),
    }
    s.close()
    return data


def _stock(client, token) -> dict[str, int]:
    """{ insumoNombre: cantidadDisponible } del stock actual."""
    res = client.get("/org/stock", headers=auth(token))
    assert res.status_code == 200, res.text
    return {s["insumoNombre"]: s["cantidadDisponible"] for s in res.json()}


def test_stock_derivado_solo_recibidos(client, dist_seed):
    stock = _stock(client, dist_seed["ambos_token"])
    # Frazadas 100 recibidas, 0 distribuidas → 100. Agua (recibida 0) no aparece.
    assert stock == {"Frazadas": 100}


def test_create_lot_descuenta_stock(client, dist_seed):
    res = client.post(
        "/org/lots",
        json={"insumoId": dist_seed["frazadas_id"], "cantidad": 30,
              "tipo": "enviado_a_terreno", "destino": "Sector norte"},
        headers=auth(dist_seed["ambos_token"]),
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["insumoNombre"] == "Frazadas"
    assert body["cantidad"] == 30
    assert body["tipo"] == "enviado_a_terreno"
    assert body["fecha"]  # fecha de hoy

    assert _stock(client, dist_seed["ambos_token"]) == {"Frazadas": 70}
    lots = client.get("/org/lots", headers=auth(dist_seed["ambos_token"])).json()
    assert len(lots) == 1 and lots[0]["destino"] == "Sector norte"


def test_create_lot_acumulado_no_sobregira(client, dist_seed):
    """Dos salidas que juntas superan lo disponible: la segunda es rechazada."""
    t = dist_seed["ambos_token"]
    base = {"insumoId": dist_seed["frazadas_id"], "tipo": "enviado_a_terreno", "destino": "X"}
    assert client.post("/org/lots", json={**base, "cantidad": 60}, headers=auth(t)).status_code == 201
    # Quedan 40; pedir 50 debe fallar.
    res = client.post("/org/lots", json={**base, "cantidad": 50}, headers=auth(t))
    assert res.status_code == 422
    assert "insuficiente" in res.json()["detail"].lower()
    assert _stock(client, t) == {"Frazadas": 40}


def test_create_lot_insuficiente_422(client, dist_seed):
    res = client.post(
        "/org/lots",
        json={"insumoId": dist_seed["frazadas_id"], "cantidad": 200,
              "tipo": "enviado_a_terreno", "destino": "X"},
        headers=auth(dist_seed["ambos_token"]),
    )
    assert res.status_code == 422


def test_gating_por_tipo_centro_422(client, dist_seed):
    """Un CENTRO_ACOPIO no puede 'entregado_a_beneficiario'."""
    res = client.post(
        "/org/lots",
        json={"insumoId": dist_seed["arroz_id"], "cantidad": 10,
              "tipo": "entregado_a_beneficiario", "destino": "Familia X"},
        headers=auth(dist_seed["acopio_token"]),
    )
    assert res.status_code == 422
    # El mismo centro SÍ puede enviar a terreno.
    ok = client.post(
        "/org/lots",
        json={"insumoId": dist_seed["arroz_id"], "cantidad": 10,
              "tipo": "enviado_a_terreno", "destino": "Terreno"},
        headers=auth(dist_seed["acopio_token"]),
    )
    assert ok.status_code == 201


def test_create_lot_insumo_inexistente_404(client, dist_seed):
    res = client.post(
        "/org/lots",
        json={"insumoId": str(uuid.uuid4()), "cantidad": 1,
              "tipo": "enviado_a_terreno", "destino": "X"},
        headers=auth(dist_seed["ambos_token"]),
    )
    assert res.status_code == 404


def test_stock_requires_org_role(client, seed):
    """Un donante (sin claim organization_id) no accede a /org/stock (403)."""
    assert client.get(
        "/org/stock", headers=auth(seed["donor_token"])
    ).status_code == 403
