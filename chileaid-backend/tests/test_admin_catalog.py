"""Tests de integración del catálogo de insumos del admin (§1.2).

GET /admin/catalog (solo activos), POST /admin/catalog (alta + reactivación de
soft-deleted + 409 duplicado case-insensitive), DELETE /admin/catalog/{id}
(soft-delete; 409 si hay needs ACTIVAS; 404 si no existe/ya inactivo). El seed no
trae insumos: cada test crea los que necesita vía `TestSession`.
"""

from __future__ import annotations

import uuid

import pytest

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


def _add_insumo(
    nombre: str,
    categoria: InsumoCategory = InsumoCategory.ALIMENTOS,
    unidad: str = "kg",
    activo: bool = True,
) -> str:
    """Inserta un insumo y devuelve su id (string)."""
    s = TestSession()
    insumo = Insumo(nombre=nombre, categoria=categoria, unidad=unidad, activo=activo)
    s.add(insumo)
    s.commit()
    insumo_id = str(insumo.id)
    s.close()
    return insumo_id


def _add_need_for_insumo(insumo_id: str, estado: NeedStatus) -> None:
    """Crea una org + centro + una need con el estado dado, ligada al insumo."""
    s = TestSession()
    org_user = User(
        email=f"org.cat.{insumo_id[:8]}@test.cl", password_hash="x", role=UserRole.ORG
    )
    s.add(org_user)
    s.flush()
    org = Organization(
        user_id=org_user.id, nombre="Org Catálogo", rut=None,
        tipo_centro=TipoCentro.CENTRO_ACOPIO, estado=OrganizationStatus.ACTIVA,
    )
    s.add(org)
    s.flush()
    center = Center(
        nombre="Centro Catálogo", organization_id=org.id, zona="Z", direccion="D",
        estado=CenterStatus.ACTIVO,
    )
    s.add(center)
    s.flush()
    s.add(Need(
        center_id=center.id, insumo_id=uuid.UUID(insumo_id), cantidad_requerida=100,
        cantidad_comprometida=0, urgencia=Urgencia.MEDIA, estado=estado,
    ))
    s.commit()
    s.close()


# --- GET ---------------------------------------------------------------------


def test_get_lists_only_active(client, seed):
    """GET solo trae insumos activos; los soft-deleted no aparecen."""
    activo_id = _add_insumo("Arroz", InsumoCategory.ALIMENTOS, "kg", activo=True)
    _add_insumo("Frazadas", InsumoCategory.ABRIGO, "unidades", activo=False)

    res = client.get("/admin/catalog", headers=auth(seed["admin_token"]))
    assert res.status_code == 200
    nombres = [i["nombre"] for i in res.json()]
    assert "Arroz" in nombres
    assert "Frazadas" not in nombres
    arroz = next(i for i in res.json() if i["id"] == activo_id)
    assert arroz["activo"] is True


# --- POST --------------------------------------------------------------------


def test_post_creates_new(client, seed):
    """POST crea un insumo nuevo → 201, activo=true."""
    payload = {"nombre": "Pañales", "categoria": "otros", "unidad": "paquetes"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed["admin_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["nombre"] == "Pañales"
    assert body["categoria"] == "otros"
    assert body["unidad"] == "paquetes"
    assert body["activo"] is True
    assert body["id"]


def test_post_duplicate_same_case_active_returns_409(client, seed):
    """Nombre duplicado (mismo case) de un insumo ACTIVO → 409."""
    _add_insumo("Arroz", InsumoCategory.ALIMENTOS, "kg", activo=True)
    payload = {"nombre": "Arroz", "categoria": "alimentos", "unidad": "kg"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed["admin_token"]))
    assert res.status_code == 409
    assert res.json()["detail"] == "Ya existe un insumo con ese nombre en el catálogo"


def test_post_duplicate_diff_case_active_returns_409(client, seed):
    """Nombre duplicado distinto case ('ARROZ' vs 'Arroz') de un ACTIVO → 409."""
    _add_insumo("Arroz", InsumoCategory.ALIMENTOS, "kg", activo=True)
    payload = {"nombre": "ARROZ", "categoria": "alimentos", "unidad": "kg"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed["admin_token"]))
    assert res.status_code == 409
    assert res.json()["detail"] == "Ya existe un insumo con ese nombre en el catálogo"


def test_post_reactivates_soft_deleted(client, seed):
    """POST con nombre de un insumo soft-deleted → 201 y lo reactiva (mismo id)."""
    inactivo_id = _add_insumo("Frazadas", InsumoCategory.ABRIGO, "unidades", activo=False)
    payload = {"nombre": "Frazadas", "categoria": "abrigo", "unidad": "unidades"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed["admin_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["id"] == inactivo_id  # reusa la fila, no inserta una nueva
    assert body["activo"] is True

    # Ahora aparece en el GET (estaba oculto por inactivo).
    listado = client.get("/admin/catalog", headers=auth(seed["admin_token"])).json()
    assert any(i["id"] == inactivo_id for i in listado)


def test_post_invalid_categoria_returns_422(client, seed):
    """Categoría fuera del enum InsumoCategory → 422 de validación."""
    payload = {"nombre": "Cosa", "categoria": "equipamiento", "unidad": "unidades"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed["admin_token"]))
    assert res.status_code == 422


def test_post_empty_nombre_returns_422(client, seed):
    """Nombre vacío (solo espacios) → 422."""
    payload = {"nombre": "   ", "categoria": "otros", "unidad": "unidades"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed["admin_token"]))
    assert res.status_code == 422


# --- DELETE ------------------------------------------------------------------


def test_delete_without_needs(client, seed):
    """DELETE sin needs asociadas → success:true y desaparece del GET."""
    insumo_id = _add_insumo("Conservas", InsumoCategory.ALIMENTOS, "unidades")
    res = client.delete(f"/admin/catalog/{insumo_id}", headers=auth(seed["admin_token"]))
    assert res.status_code == 200
    assert res.json()["success"] is True

    listado = client.get("/admin/catalog", headers=auth(seed["admin_token"])).json()
    assert all(i["id"] != insumo_id for i in listado)


def test_delete_with_active_need_returns_409(client, seed):
    """DELETE con una need ACTIVA asociada → 409 y sigue listado."""
    insumo_id = _add_insumo("Agua embotellada", InsumoCategory.AGUA, "litros")
    _add_need_for_insumo(insumo_id, NeedStatus.ACTIVA)

    res = client.delete(f"/admin/catalog/{insumo_id}", headers=auth(seed["admin_token"]))
    assert res.status_code == 409
    assert res.json()["detail"] == "El insumo está en uso por una o más necesidades activas"

    listado = client.get("/admin/catalog", headers=auth(seed["admin_token"])).json()
    assert any(i["id"] == insumo_id for i in listado)


@pytest.mark.parametrize("estado", [NeedStatus.CERRADA, NeedStatus.COMPLETADA])
def test_delete_with_only_inactive_needs(client, seed, estado):
    """DELETE con needs solo CERRADA/COMPLETADA (ninguna ACTIVA) → success:true."""
    insumo_id = _add_insumo(f"Insumo {estado.value}", InsumoCategory.OTROS, "unidades")
    _add_need_for_insumo(insumo_id, estado)

    res = client.delete(f"/admin/catalog/{insumo_id}", headers=auth(seed["admin_token"]))
    assert res.status_code == 200
    assert res.json()["success"] is True


def test_delete_inexistent_returns_404(client, seed):
    """DELETE de un id inexistente → 404."""
    res = client.delete(
        f"/admin/catalog/{uuid.uuid4()}", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 404


def test_delete_already_inactive_returns_404(client, seed):
    """DELETE de un insumo ya dado de baja → 404."""
    inactivo_id = _add_insumo("Calzado", InsumoCategory.ROPA, "pares", activo=False)
    res = client.delete(
        f"/admin/catalog/{inactivo_id}", headers=auth(seed["admin_token"])
    )
    assert res.status_code == 404


# --- Autorización ------------------------------------------------------------


@pytest.mark.parametrize("role", ["org_token", "donor_token"])
def test_get_forbidden_for_non_admin(client, seed, role):
    """GET del catálogo admin restringido a role=admin."""
    res = client.get("/admin/catalog", headers=auth(seed[role]))
    assert res.status_code == 403


@pytest.mark.parametrize("role", ["org_token", "donor_token"])
def test_post_forbidden_for_non_admin(client, seed, role):
    """POST restringido a role=admin."""
    payload = {"nombre": "Algo", "categoria": "otros", "unidad": "unidades"}
    res = client.post("/admin/catalog", json=payload, headers=auth(seed[role]))
    assert res.status_code == 403


@pytest.mark.parametrize("role", ["org_token", "donor_token"])
def test_delete_forbidden_for_non_admin(client, seed, role):
    """DELETE restringido a role=admin."""
    insumo_id = _add_insumo("Bidones", InsumoCategory.AGUA, "unidades")
    res = client.delete(f"/admin/catalog/{insumo_id}", headers=auth(seed[role]))
    assert res.status_code == 403
