"""E2E-2: ciclo de vida de una organización (registro → aprobación → operación)."""

from __future__ import annotations

import re
import uuid

import pytest
from playwright.sync_api import Page, expect
from pytest_bdd import parsers, scenarios, then, when

from helpers import ADMIN, bearer, login_token, unique_email

pytestmark = pytest.mark.e2e

scenarios("features/e2e_2_ciclo_organizacion.feature")


@when("una organización nueva solicita su registro")
def registro_org(api, ctx):
    """TC-CU01-01: queda pendiente, sin sesión (actor de apoyo vía API)."""
    ctx["nueva_org"] = {
        "email": unique_email("org.e2e"),
        "password": "secreta123",
        "nombre": f"Org E2E {uuid.uuid4().hex[:6]}",
    }
    res = api.post(
        "/auth/register/org",
        json={
            "nombre": ctx["nueva_org"]["nombre"],
            "tipoCentro": "ambos",
            "region": "Biobío",
            "direccion": "Calle E2E 123",
            "contactoNombre": "Contacto E2E",
            "email": ctx["nueva_org"]["email"],
            "telefono": "+56900000001",
            "password": ctx["nueva_org"]["password"],
            "confirmPassword": ctx["nueva_org"]["password"],
        },
    )
    assert res.status_code == 201, res.text


@when("el administrador aprueba la organización")
def admin_aprueba(api, ctx):
    """CU-02: pendiente → activa (actor de apoyo vía API)."""
    admin_token = login_token(api, ADMIN)
    orgs = api.get(
        "/admin/orgs",
        headers=bearer(admin_token),
        params={"estado": "pendiente", "limit": 100},
    ).json()["items"]
    mine = next(o for o in orgs if o["email"] == ctx["nueva_org"]["email"])
    res = api.post(f"/admin/orgs/{mine['id']}/approve", headers=bearer(admin_token))
    assert res.status_code == 200, res.text


@when("la organización registra su centro de acopio")
def org_crea_centro(api, ctx):
    """CU-08 (alta del centro). Con coordenadas explícitas para no depender de
    la geocodificación externa en el escenario."""
    token = login_token(api, ctx["nueva_org"])
    ctx["nueva_org_token"] = token
    res = api.post(
        "/org/center",
        headers=bearer(token),
        json={
            "nombre": f"Centro {ctx['nueva_org']['nombre']}",
            "direccion": "Calle E2E 123",
            "zona": "Concepción",
            "latitud": -36.8270,
            "longitud": -73.0503,
        },
    )
    assert res.status_code == 201, res.text


@when(parsers.parse("publica una necesidad de {cantidad:d} unidades del primer insumo del catálogo"))
def org_publica_necesidad(api, ctx, cantidad):
    """TC-CU03-01 sobre la organización recién aprobada."""
    token = ctx["nueva_org_token"]
    catalogo = api.get("/org/catalog/insumos", headers=bearer(token)).json()
    assert catalogo, "El catálogo de insumos está vacío"
    ctx["insumo"] = catalogo[0]["nombre"]
    res = api.post(
        "/org/needs",
        headers=bearer(token),
        json={
            "insumoId": catalogo[0]["id"],
            "cantidadRequerida": cantidad,
            "urgencia": "alta",
        },
    )
    assert res.status_code == 201, res.text


@then("la necesidad aparece en su lista de necesidades en el navegador")
def necesidad_visible_ui(page: Page, front_url, ctx):
    """CU-03 verificado en la vista real de la org."""
    page.goto(f"{front_url}/org/needs")
    expect(page.get_by_text(ctx["insumo"]).first).to_be_visible()


@then("su perfil institucional la muestra como organización activa")
def perfil_activa_ui(page: Page, front_url, ctx):
    """CU-14: el perfil refleja el estado post-aprobación."""
    page.goto(f"{front_url}/org/profile")
    expect(page.get_by_text(ctx["nueva_org"]["nombre"]).first).to_be_visible()
    expect(page.get_by_text(re.compile("activa", re.IGNORECASE)).first).to_be_visible()
