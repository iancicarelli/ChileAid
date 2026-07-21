"""Tests de integración de GET /admin/orgs y GET /admin/orgs/counts (§2.6).

Cubre la paginación (`limit`/`offset`, envelope `{items,total,limit,offset}`)
y el conteo por estado, independiente del filtro/paginación del listado.
"""

from __future__ import annotations

from app.models import Organization, OrganizationStatus, TipoCentro, User, UserRole
from tests.conftest import TestSession, auth


def _add_org(nombre: str, estado: OrganizationStatus) -> str:
    """Inserta una organización (+ su user) y devuelve el id (string)."""
    s = TestSession()
    user = User(email=f"{nombre.lower()}@test.cl", password_hash="x", role=UserRole.ORG)
    s.add(user)
    s.flush()
    org = Organization(
        user_id=user.id,
        nombre=nombre,
        tipo_centro=TipoCentro.AMBOS,
        direccion="Calle 1",
        region="Bío Bío",
        contacto_nombre="Contacto",
        telefono="+56911111111",
        estado=estado,
    )
    s.add(org)
    s.commit()
    org_id = str(org.id)
    s.close()
    return org_id


def test_orgs_paginadas_respeta_limit_y_total(client, seed):
    """El seed trae 2 orgs; con limit=1 la primera página trae 1 item y total=2."""
    res = client.get(
        "/admin/orgs?limit=1&offset=0", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["items"]) == 1
    assert body["total"] == 2
    assert body["limit"] == 1
    assert body["offset"] == 0


def test_orgs_paginadas_segunda_pagina(client, seed):
    """offset=1 trae el segundo item; offset=2 (fuera de rango) trae vacío."""
    pagina2 = client.get(
        "/admin/orgs?limit=1&offset=1", headers=auth(seed["admin_token"])
    ).json()
    assert len(pagina2["items"]) == 1

    pagina3 = client.get(
        "/admin/orgs?limit=1&offset=2", headers=auth(seed["admin_token"])
    ).json()
    assert pagina3["items"] == []
    assert pagina3["total"] == 2


def test_orgs_default_limit_20(client, seed):
    """Sin `limit`/`offset` explícitos, el default es limit=20, offset=0."""
    body = client.get("/admin/orgs", headers=auth(seed["admin_token"])).json()
    assert body["limit"] == 20
    assert body["offset"] == 0
    assert len(body["items"]) == body["total"] == 2


def test_orgs_limit_fuera_de_rango_422(client, seed):
    """`limit` fuera de [1,100] o `offset` negativo → 422."""
    assert client.get(
        "/admin/orgs?limit=0", headers=auth(seed["admin_token"])
    ).status_code == 422
    assert client.get(
        "/admin/orgs?limit=101", headers=auth(seed["admin_token"])
    ).status_code == 422
    assert client.get(
        "/admin/orgs?offset=-1", headers=auth(seed["admin_token"])
    ).status_code == 422


def test_orgs_filtro_estado_pagina_solo_ese_estado(client, seed):
    """`estado=` filtra antes de paginar: `total` refleja solo el subconjunto."""
    body = client.get(
        "/admin/orgs?estado=rechazada", headers=auth(seed["admin_token"])
    ).json()
    assert body["total"] == 1
    assert body["items"][0]["estado"] == "rechazada"


def test_orgs_counts_independiente_de_paginacion(client, seed):
    """`/admin/orgs/counts` cuenta TODAS las orgs por estado, sin importar
    `limit`/`offset` del listado paginado."""
    _add_org("Org Pendiente Extra", OrganizationStatus.PENDIENTE)

    counts = client.get(
        "/admin/orgs/counts", headers=auth(seed["admin_token"])
    ).json()
    assert counts == {
        "todas": 3,
        "pendiente": 1,
        "activa": 1,
        "rechazada": 1,
        "inactiva": 0,
    }


def test_orgs_requiere_admin(client, seed):
    """Un donante no puede listar organizaciones (401/403)."""
    res = client.get("/admin/orgs", headers=auth(seed["donor_token"]))
    assert res.status_code == 403
