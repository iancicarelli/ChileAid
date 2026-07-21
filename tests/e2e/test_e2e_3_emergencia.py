"""E2E-3: ciclo completo de una emergencia (crear → vincular → donar → cerrar)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from playwright.sync_api import Page, expect
from pytest_bdd import scenarios, then, when

from helpers import ADMIN, bearer, login_token

pytestmark = pytest.mark.e2e

scenarios("features/e2e_3_emergencia.feature")


def _center_update_payload(center: dict, emergency_id: str | None) -> dict:
    """CenterUpdateDTO completo a partir del centro actual (el PUT reenvía los
    campos editables; solo cambia el vínculo de emergencia)."""
    payload = {
        "nombre": center["nombre"],
        "direccion": center["direccion"],
        "zona": center["zona"],
        "horarioAtencion": center.get("horarioAtencion"),
        "latitud": center.get("latitud"),
        "longitud": center.get("longitud"),
        "emergencyId": emergency_id,
    }
    return payload


@when("el administrador crea una emergencia de prueba")
def admin_crea_emergencia(api, ctx):
    """TC-CU19-01: nace activa, sin centros."""
    ctx["admin_token"] = login_token(api, ADMIN)
    nombre = f"Incendio E2E {uuid.uuid4().hex[:6]}"
    res = api.post(
        "/admin/emergencies",
        headers=bearer(ctx["admin_token"]),
        json={
            "nombre": nombre,
            "tipo": "incendio",
            "zona": "Biobío",
            "fechaInicio": date.today().isoformat(),
        },
    )
    assert res.status_code == 201, res.text
    ctx["emergencia"] = res.json()
    assert ctx["emergencia"]["estado"] == "activa"


@when("la organización vincula su centro a la emergencia")
def org_vincula_centro(api, ctx):
    """TC-CU20-01: vínculo del propio centro a una emergencia activa."""
    res = api.put(
        "/org/center",
        headers=bearer(ctx["org_token"]),
        json=_center_update_payload(ctx["center"], ctx["emergencia"]["id"]),
    )
    assert res.status_code == 200, res.text
    assert res.json()["emergencia"]["nombre"] == ctx["emergencia"]["nombre"]


@then("los centros de esa emergencia aparecen filtrados para el donante")
def filtro_por_emergencia(api, ctx):
    """CU-10: el filtro público por emergencia incluye el centro vinculado."""
    centros = api.get("/centers", params={"emergenciaId": ctx["emergencia"]["id"]}).json()
    assert any(c["id"] == ctx["center"]["id"] for c in centros), centros


@then("el detalle del centro muestra la emergencia vinculada")
def detalle_muestra_emergencia(page: Page, front_url, ctx):
    """CU-11: el badge "responde a {emergencia}" es visible en el navegador."""
    page.goto(f"{front_url}/donor/center/{ctx['center']['id']}")
    expect(page.get_by_text(ctx["emergencia"]["nombre"]).first).to_be_visible()


@when("el administrador cierra la emergencia")
def admin_cierra(api, ctx):
    """TC-CU19-03 (parte 1): activa → cerrada, sin cascada."""
    res = api.post(
        f"/admin/emergencies/{ctx['emergencia']['id']}/close",
        headers=bearer(ctx["admin_token"]),
    )
    assert res.status_code == 200, res.text
    assert res.json()["estado"] == "cerrada"


@then("el centro conserva el vínculo histórico con la emergencia")
def vinculo_historico(api, ctx):
    """TC-CU19-03 (parte 2): cerrar NO desvincula los centros."""
    detail = api.get(f"/centers/{ctx['center']['id']}").json()
    assert detail["emergencia"] is not None
    assert detail["emergencia"]["nombre"] == ctx["emergencia"]["nombre"]


@then("la organización puede desvincular su centro de la emergencia")
def org_desvincula(api, ctx):
    """TC-CU20-03 (valor límite: emergencia nula) — además deja el seed limpio
    para la siguiente corrida."""
    res = api.put(
        "/org/center",
        headers=bearer(ctx["org_token"]),
        json=_center_update_payload(ctx["center"], None),
    )
    assert res.status_code == 200, res.text
    assert res.json()["emergencia"] is None
