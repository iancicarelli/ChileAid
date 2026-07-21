"""E2E-5: ciclo de distribución (recepción → inventario → despacho → stock 0)."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect
from pytest_bdd import given, parsers, scenarios, then, when

from helpers import DONOR, bearer, confirm_reception, create_donation, login_token

pytestmark = pytest.mark.e2e

scenarios("features/e2e_5_distribucion.feature")


def _stock_de(api, org_token: str, insumo_nombre: str) -> dict | None:
    stock = api.get("/org/stock", headers=bearer(org_token)).json()
    return next((s for s in stock if s["insumoNombre"] == insumo_nombre), None)


@given("existe una donación recibida en el centro")
def donacion_recibida(api, ctx):
    """CU-05 + CU-07 (vía API): deja stock disponible del insumo de la necesidad."""
    need = ctx["need"]
    restante = need["cantidadRequerida"] - need["cantidadComprometida"]
    cantidad = min(2, restante)
    donor_token = login_token(api, DONOR)
    donation = create_donation(api, donor_token, need["id"], cantidad)
    confirm_reception(api, ctx["org_token"], donation["codigoSeguimiento"])
    ctx["insumo"] = need["insumo"]["nombre"]

    item = _stock_de(api, ctx["org_token"], ctx["insumo"])
    assert item is not None and item["cantidadDisponible"] >= cantidad
    ctx["insumo_id"] = item["insumoId"]


@then("el inventario muestra el stock disponible del insumo")
def inventario_ui(page: Page, front_url, ctx):
    """TC-CU08-01 en la vista real de distribución."""
    page.goto(f"{front_url}/org/distribution")
    expect(page.get_by_text(ctx["insumo"]).first).to_be_visible()


@when("la organización registra un despacho por todo el stock disponible del insumo")
def despacho_total(api, ctx):
    """CU-15: salida por el total disponible (deja el stock exactamente en 0)."""
    item = _stock_de(api, ctx["org_token"], ctx["insumo"])
    res = api.post(
        "/org/lots",
        headers=bearer(ctx["org_token"]),
        json={
            "insumoId": ctx["insumo_id"],
            "cantidad": item["cantidadDisponible"],
            "tipo": "enviado_a_terreno",
            "destino": "Terreno E2E",
        },
    )
    assert res.status_code == 201, res.text


@then("el stock disponible del insumo queda en cero")
def stock_en_cero(api, ctx):
    """TC-CU08-03: el insumo sigue listado, con disponible 0."""
    item = _stock_de(api, ctx["org_token"], ctx["insumo"])
    assert item is not None, "El insumo desapareció del inventario"
    assert item["cantidadDisponible"] == 0


@then(parsers.parse("un despacho adicional de {cantidad:d} unidad es rechazado por stock insuficiente"))
def despacho_extra_rechazado(api, ctx, cantidad):
    """TC-CU08-03 (borde): sobre stock 0, cualquier salida es 422."""
    res = api.post(
        "/org/lots",
        headers=bearer(ctx["org_token"]),
        json={
            "insumoId": ctx["insumo_id"],
            "cantidad": cantidad,
            "tipo": "enviado_a_terreno",
            "destino": "Terreno E2E",
        },
    )
    assert res.status_code == 422, res.text
