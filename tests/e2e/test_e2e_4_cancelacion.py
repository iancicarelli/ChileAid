"""E2E-4: cancelación de un aporte pendiente que completó la necesidad."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect
from pytest_bdd import given, scenarios, then, when

from helpers import DONOR, bearer, create_donation, login_token

pytestmark = pytest.mark.e2e

scenarios("features/e2e_4_cancelacion.feature")


@given("el donante compromete el cupo restante completo de una necesidad")
def compromete_todo_el_cupo(api, ctx):
    """TC-CU05-03: cantidad exactamente igual al restante → la necesidad pasa
    automáticamente a "completada" (RF-04)."""
    need = ctx["need"]
    restante = need["cantidadRequerida"] - need["cantidadComprometida"]
    ctx["comprometida_antes"] = need["cantidadComprometida"]

    donor_token = login_token(api, DONOR)
    donation = create_donation(api, donor_token, need["id"], restante)
    ctx["codigo"] = donation["codigoSeguimiento"]

    needs = api.get("/org/needs", headers=bearer(ctx["org_token"])).json()
    mine = next(n for n in needs if n["id"] == need["id"])
    assert mine["estado"] == "completada"
    assert mine["cobertura"] == 100


@when("cancela ese aporte desde el seguimiento en el navegador")
def cancela_desde_tracking(page: Page, front_url, ctx):
    """CU-18 por la vista real: botón "Cancelar donación" + confirmación nativa
    (window.confirm)."""
    page.goto(f"{front_url}/donor/tracking")
    expect(page.get_by_text(ctx["codigo"]).first).to_be_visible()
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name=re.compile("Cancelar donación")).first.click()


@then("el aporte aparece cancelado en el navegador")
def aporte_cancelado_ui(page: Page, ctx):
    """CU-06: el tracking refleja el nuevo estado sin recargar a mano."""
    expect(page.get_by_text(re.compile("cancelad", re.IGNORECASE)).first).to_be_visible()


@then("la necesidad vuelve a estar activa con su cupo liberado")
def necesidad_reabierta(api, ctx):
    """CU-03/CU-18: se revierte lo comprometido y la necesidad se reabre."""
    needs = api.get("/org/needs", headers=bearer(ctx["org_token"])).json()
    mine = next(n for n in needs if n["id"] == ctx["need"]["id"])
    assert mine["estado"] == "activa"
    assert mine["cantidadComprometida"] == ctx["comprometida_antes"]
