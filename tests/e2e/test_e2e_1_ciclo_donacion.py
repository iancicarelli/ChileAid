"""E2E-1: ciclo completo de donación (navegador para el donante, API para la org)."""

from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import Page, expect
from pytest_bdd import scenarios, then, when

from helpers import ORG, bearer, confirm_reception, login_token, unique_email

pytestmark = pytest.mark.e2e

scenarios("features/e2e_1_ciclo_donacion.feature")


@when("el visitante se registra como donante desde el navegador")
def registro_donante_ui(page: Page, front_url, ctx):
    """CU-16 por el formulario real (DonorRegisterForm.vue); queda logueado."""
    ctx["donante"] = {"email": unique_email("donante.e2e"), "password": "secreta123"}
    page.goto(f"{front_url}/register/donor")
    page.get_by_placeholder("Tu nombre").fill("Elena")
    page.get_by_placeholder("Tu apellido").fill("Prueba")
    page.get_by_placeholder("tu@correo.cl").fill(ctx["donante"]["email"])
    page.get_by_placeholder("Mínimo 6 caracteres").fill(ctx["donante"]["password"])
    page.get_by_placeholder("Repite tu contraseña").fill(ctx["donante"]["password"])
    page.locator("button[type=submit]").click()
    # URL exacta: /register/donor también termina en "/donor" y una regex
    # daría un match trivial sin esperar la navegación real.
    page.wait_for_url(f"{front_url}/donor")


@when("ubica los centros de acopio en el mapa")
def mapa_con_marcadores(page: Page, front_url):
    """CU-10/CU-11: el mapa Leaflet renderiza al menos un marcador."""
    page.goto(f"{front_url}/donor/map")
    expect(page.locator(".leaflet-marker-icon").first).to_be_visible()


@when("revisa las necesidades del centro con cupo disponible")
def detalle_del_centro(page: Page, front_url, ctx):
    """CU-04: el detalle público muestra la necesidad activa del seed."""
    page.goto(f"{front_url}/donor/center/{ctx['center']['id']}")
    expect(page.get_by_text(ctx["need"]["insumo"]["nombre"]).first).to_be_visible()


@when("compromete un aporte de 1 unidad desde el formulario de donación")
def compromete_aporte_ui(page: Page, front_url, ctx, api):
    """TC-CU05-01 por el navegador: 1 unidad en la primera necesidad con cupo."""
    page.goto(f"{front_url}/donor/donate/{ctx['center']['id']}")
    # Esperar la hidratación de Vue: un fill pre-hidratación no dispara la
    # reactividad y el botón de confirmar quedaría deshabilitado.
    page.wait_for_load_state("networkidle")
    boton = page.get_by_role("button", name=re.compile("confirmar", re.IGNORECASE)).last
    inputs = page.locator("input[type=number]")
    # Llena de a 1 unidad hasta dar con una necesidad con cupo que habilite el envío.
    for i in range(inputs.count()):
        if inputs.nth(i).is_disabled():
            continue
        inputs.nth(i).fill("1")
        if boton.is_enabled():
            break
    expect(boton).to_be_enabled()
    boton.click()

    # El código de seguimiento se lee del backend (fuente de verdad), esperando
    # a que la donación creada por la UI exista.
    donor_token = login_token(api, ctx["donante"])
    for _ in range(20):
        items = api.get("/donations", headers=bearer(donor_token)).json()["items"]
        if items:
            break
        time.sleep(0.5)
    assert items, "La donación no se registró tras enviar el formulario"
    donation = items[0]
    assert donation["estado"] == "pendiente"
    assert re.fullmatch(r"CA-[0-9A-Fa-f]{8}", donation["codigoSeguimiento"])
    ctx["codigo"] = donation["codigoSeguimiento"]
    ctx["insumo"] = donation["items"][0]["insumoNombre"]


@then("su aporte aparece pendiente en el seguimiento")
def seguimiento_pendiente(page: Page, front_url, ctx):
    """CU-06: el tracking muestra el código y el estado pendiente."""
    page.goto(f"{front_url}/donor/tracking")
    expect(page.get_by_text(ctx["codigo"]).first).to_be_visible()
    expect(page.get_by_text(re.compile("pendiente", re.IGNORECASE)).first).to_be_visible()


@when("la organización confirma la recepción del aporte")
def org_confirma_api(api, ctx):
    """TC-CU07-01 (actor de apoyo, vía API)."""
    confirm_reception(api, ctx["org_token"], ctx["codigo"])


@then("el stock del centro incorpora el insumo recibido")
def stock_incorporado(api, ctx):
    """CU-08: el insumo confirmado aparece en el inventario del centro."""
    stock = api.get("/org/stock", headers=bearer(ctx["org_token"])).json()
    assert any(s["insumoNombre"] == ctx["insumo"] for s in stock), stock


@then("el donante ve su aporte en estado recibido")
def seguimiento_recibido(page: Page, front_url, ctx):
    """CU-06 tras el cierre del ciclo."""
    page.goto(f"{front_url}/donor/tracking")
    expect(page.get_by_text(ctx["codigo"]).first).to_be_visible()
    expect(page.get_by_text(re.compile("recibid", re.IGNORECASE)).first).to_be_visible()
