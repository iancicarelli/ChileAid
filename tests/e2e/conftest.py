"""Fixtures y pasos Gherkin compartidos por los escenarios E2E.

Convención de la suite: el actor bajo prueba de cada escenario opera por el
NAVEGADOR (Playwright); los actores de apoyo (la contraparte que aprueba,
confirma o administra) actúan por la API. Eso mantiene los escenarios rápidos
y estables sin perder el recorrido de UI que se está validando.
"""

from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, expect
from pytest_bdd import given, parsers, when

from helpers import DONOR, ORG, find_center_with_open_need, login_token

# Los selectores esperan render SSR + hidratación: margen generoso.
expect.set_options(timeout=15_000)


@pytest.fixture(autouse=True)
def _page_timeouts(page: Page) -> Page:
    page.set_default_timeout(15_000)
    return page


# --- Pasos compartidos ---


@given("que la plataforma está desplegada con los datos de ejemplo")
def plataforma_desplegada(api, ctx):
    """Precondición de todos los escenarios: backend arriba y seed cargado."""
    res = api.get("/")
    assert res.status_code == 200, (
        "El backend no responde; levanta el stack: docker compose up --build"
    )
    ctx["org_token"] = login_token(api, ORG)
    center, need = find_center_with_open_need(api, ctx["org_token"])
    ctx["center"] = center
    ctx["need"] = need


def ui_login(page: Page, front_url: str, email: str, password: str, destino: re.Pattern) -> None:
    """Formulario real de /login (LoginForm.vue): placeholders + botón Entrar.

    Si el rate limit del login (5/min por IP, TC-CU17-03) bloquea el intento,
    espera la ventana y reintenta una vez — una corrida completa de la suite
    hace más de 5 logins por minuto entre API y navegador.
    """
    for intento in range(2):
        page.goto(f"{front_url}/login")
        page.wait_for_load_state("networkidle")
        page.get_by_placeholder("tu@correo.cl").fill(email)
        page.get_by_placeholder("Mínimo 6 caracteres").fill(password)
        page.get_by_role("button", name="Entrar").click()
        try:
            page.wait_for_url(destino, timeout=15_000)
            return
        except PlaywrightTimeoutError:
            if intento == 0:
                time.sleep(62)  # ventana del limitador de /auth/login
    raise AssertionError(f"El login de {email} no navegó a {destino.pattern}")


@when("el donante inicia sesión desde el navegador")
def donante_inicia_sesion(page: Page, front_url, ctx):
    creds = ctx.get("donante") or DONOR
    ui_login(page, front_url, creds["email"], creds["password"], re.compile(r"/donor$"))


@when("la organización inicia sesión desde el navegador")
def org_inicia_sesion(page: Page, front_url, ctx):
    creds = ctx.get("nueva_org") or ORG
    ui_login(page, front_url, creds["email"], creds["password"], re.compile(r"/org$"))


@when(parsers.parse("el donante compromete un aporte de {cantidad:d} unidad a ese centro"))
def donante_aporta_api(api, ctx, cantidad):
    from helpers import create_donation

    donor_token = login_token(api, ctx.get("donante") or DONOR)
    donation = create_donation(api, donor_token, ctx["need"]["id"], cantidad)
    ctx["codigo"] = donation["codigoSeguimiento"]
