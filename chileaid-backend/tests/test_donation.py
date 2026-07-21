"""Tests de integración de POST /donations (aporte del donante, CU-05).

Cubre el camino feliz (1 ítem y multi-ítem), el cierre automático al alcanzar la
meta (RF-04), el sobrestock/necesidad no activa (422), el needId inexistente
(404), la autorización por rol, y la correctitud bajo concurrencia (RF-02) con
varios hilos comprometiendo sobre la misma necesidad.
"""

from __future__ import annotations

import threading
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token
from app.models import (
    Base,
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
from app.schemas.donation import CreateDonationRequest, DonationItemRequest
from app.services.donation_service import create_donation
from tests.conftest import TestSession, auth


@pytest.fixture()
def donation_seed(db):
    """Donante + org/centro y dos necesidades activas (req 100 y 50)."""
    s = TestSession()
    donor = User(
        email="donor.cu05@test.cl", password_hash="x", role=UserRole.DONOR,
        nombre="Ana", apellido="Díaz",
    )
    org_user = User(email="org.cu05@test.cl", password_hash="x", role=UserRole.ORG)
    insumo1 = Insumo(nombre="Agua embotellada", categoria=InsumoCategory.AGUA, unidad="litros")
    insumo2 = Insumo(nombre="Arroz", categoria=InsumoCategory.ALIMENTOS, unidad="kg")
    s.add_all([donor, org_user, insumo1, insumo2])
    s.flush()

    org = Organization(
        user_id=org_user.id, nombre="Org CU05", rut="33.333.333-3",
        tipo_centro=TipoCentro.CENTRO_ACOPIO, estado=OrganizationStatus.ACTIVA,
    )
    s.add(org)
    s.flush()
    center = Center(
        nombre="Centro CU05", organization_id=org.id, zona="Zona", direccion="Dir 1",
        estado=CenterStatus.ACTIVO,
    )
    s.add(center)
    s.flush()
    need1 = Need(
        center_id=center.id, insumo_id=insumo1.id, cantidad_requerida=100,
        urgencia=Urgencia.ALTA, estado=NeedStatus.ACTIVA,
    )
    need2 = Need(
        center_id=center.id, insumo_id=insumo2.id, cantidad_requerida=50,
        urgencia=Urgencia.MEDIA, estado=NeedStatus.ACTIVA,
    )
    s.add_all([need1, need2])
    s.flush()

    # Segundo centro de OTRA org con su propia necesidad, para el guard
    # "1 donación = 1 centro" (CU-05): un aporte que mezcle need1/need2 con need3
    # debe ser rechazado.
    org2_user = User(email="org2.cu05@test.cl", password_hash="x", role=UserRole.ORG)
    s.add(org2_user)
    s.flush()
    org2 = Organization(
        user_id=org2_user.id, nombre="Org CU05 B", rut="44.444.444-4",
        tipo_centro=TipoCentro.CENTRO_ACOPIO, estado=OrganizationStatus.ACTIVA,
    )
    s.add(org2)
    s.flush()
    center2 = Center(
        nombre="Centro CU05 B", organization_id=org2.id, zona="Zona B",
        direccion="Dir 2", estado=CenterStatus.ACTIVO,
    )
    s.add(center2)
    s.flush()
    need3 = Need(
        center_id=center2.id, insumo_id=insumo1.id, cantidad_requerida=80,
        urgencia=Urgencia.ALTA, estado=NeedStatus.ACTIVA,
    )
    s.add(need3)
    s.commit()
    donor2 = User(
        email="donor2.cu05@test.cl", password_hash="x", role=UserRole.DONOR,
        nombre="Beto", apellido="Lara",
    )
    s.add(donor2)
    s.commit()
    data = {
        "donor_token": create_access_token({"sub": str(donor.id), "role": "donor"}),
        "donor2_token": create_access_token({"sub": str(donor2.id), "role": "donor"}),
        "need1": str(need1.id),
        "need2": str(need2.id),
        "need3": str(need3.id),  # necesidad de OTRO centro
        "center1_id": str(center.id),
        "center2_id": str(center2.id),
    }
    s.close()
    return data


def _need_state(need_id: str) -> tuple[int, NeedStatus]:
    """(cantidad_comprometida, estado) frescos de una necesidad."""
    s = TestSession()
    try:
        n = s.get(Need, uuid.UUID(need_id))
        return n.cantidad_comprometida, n.estado
    finally:
        s.close()


def test_donation_single_item(client, donation_seed):
    """1 ítem: 201, estado pendiente, código CA-, y la necesidad sube su comprometido."""
    res = client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 30}]},
        headers=auth(donation_seed["donor_token"]),
    )
    assert res.status_code == 201
    body = res.json()
    assert body["estado"] == "pendiente"
    assert body["codigoSeguimiento"].startswith("CA-")
    assert "createdAt" in body and body["id"]
    assert body["confirmadoAt"] is None  # pendiente → sin confirmar
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["needId"] == donation_seed["need1"]
    assert item["cantidad"] == 30
    assert item["insumoNombre"] == "Agua embotellada"
    assert item["centroNombre"] == "Centro CU05"
    assert item["organizacionNombre"] == "Org CU05"

    comprometida, estado = _need_state(donation_seed["need1"])
    assert comprometida == 30
    assert estado == NeedStatus.ACTIVA  # 30 < 100, sigue activa


def test_donation_multi_item(client, donation_seed):
    """≥2 necesidades distintas en un mismo aporte: ambas se incrementan."""
    res = client.post(
        "/donations",
        json={
            "items": [
                {"needId": donation_seed["need1"], "cantidad": 10},
                {"needId": donation_seed["need2"], "cantidad": 20},
            ]
        },
        headers=auth(donation_seed["donor_token"]),
    )
    assert res.status_code == 201
    body = res.json()
    assert len(body["items"]) == 2
    porque = {i["needId"]: i["cantidad"] for i in body["items"]}
    assert porque[donation_seed["need1"]] == 10
    assert porque[donation_seed["need2"]] == 20

    assert _need_state(donation_seed["need1"])[0] == 10
    assert _need_state(donation_seed["need2"])[0] == 20


def test_need_reaches_meta_becomes_completada_then_422(client, donation_seed):
    """Al cubrir la meta la necesidad pasa a completada (RF-04); el siguiente aporte → 422."""
    full = client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 100}]},
        headers=auth(donation_seed["donor_token"]),
    )
    assert full.status_code == 201

    comprometida, estado = _need_state(donation_seed["need1"])
    assert comprometida == 100
    assert estado == NeedStatus.COMPLETADA

    again = client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 1}]},
        headers=auth(donation_seed["donor_token"]),
    )
    assert again.status_code == 422
    assert donation_seed["need1"] in again.json()["detail"]


def test_oversell_returns_422_with_needid(client, donation_seed):
    """Un aporte que supera la meta → 422 mencionando el needId culpable, sin tocar la necesidad."""
    res = client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 101}]},
        headers=auth(donation_seed["donor_token"]),
    )
    assert res.status_code == 422
    assert donation_seed["need1"] in res.json()["detail"]
    # No se comprometió nada (transacción revertida).
    assert _need_state(donation_seed["need1"])[0] == 0


def test_multi_center_donation_returns_422(client, donation_seed):
    """CU-05: un aporte que mezcla necesidades de dos centros → 422 estructurado.

    El centro del primer ítem (need1) fija la referencia; need3 es de otro centro,
    así que se rechaza nombrando ese needId y los centerIds en conflicto, sin
    comprometer NADA (la transacción se revierte: need1 sigue en 0).
    """
    res = client.post(
        "/donations",
        json={
            "items": [
                {"needId": donation_seed["need1"], "cantidad": 10},
                {"needId": donation_seed["need3"], "cantidad": 5},
            ]
        },
        headers=auth(donation_seed["donor_token"]),
    )
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["message"] == "Todos los items deben pertenecer al mismo centro"
    assert detail["needId"] == donation_seed["need3"]
    assert detail["centerIds"]["esperado"] == donation_seed["center1_id"]
    assert detail["centerIds"]["recibido"] == donation_seed["center2_id"]
    # Nada se comprometió: el guard corta antes y la transacción se revierte.
    assert _need_state(donation_seed["need1"])[0] == 0
    assert _need_state(donation_seed["need3"])[0] == 0


def test_unknown_need_returns_404(client, donation_seed):
    """Un needId inexistente → 404."""
    res = client.post(
        "/donations",
        json={"items": [{"needId": str(uuid.uuid4()), "cantidad": 5}]},
        headers=auth(donation_seed["donor_token"]),
    )
    assert res.status_code == 404


def test_empty_items_returns_422(client, donation_seed):
    """Lista de ítems vacía → 422 (Pydantic min_length=1)."""
    res = client.post(
        "/donations", json={"items": []}, headers=auth(donation_seed["donor_token"])
    )
    assert res.status_code == 422


def test_non_positive_cantidad_returns_422(client, donation_seed):
    """cantidad <= 0 → 422 (Pydantic gt=0)."""
    res = client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 0}]},
        headers=auth(donation_seed["donor_token"]),
    )
    assert res.status_code == 422


@pytest.mark.parametrize("role", ["org_token", "admin_token"])
def test_donation_forbidden_for_non_donor(client, seed, role):
    """Solo role=donor compromete aportes; org/admin → 403."""
    res = client.post(
        "/donations",
        json={"items": [{"needId": str(uuid.uuid4()), "cantidad": 5}]},
        headers=auth(seed[role]),
    )
    assert res.status_code == 403


# ----------------------------------------------------------------------------
# GET /donations (seguimiento, CU-06)
# ----------------------------------------------------------------------------


def test_get_donations_empty_when_none(client, donation_seed):
    """Un donante sin aportes → 200 con página vacía."""
    res = client.get("/donations", headers=auth(donation_seed["donor2_token"]))
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert body["total"] == 0


def test_get_donations_lists_own_with_expanded_items(client, donation_seed):
    """Lista los aportes propios con ítems expandidos (insumo + centro/org)."""
    client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 30}]},
        headers=auth(donation_seed["donor_token"]),
    )
    client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need2"], "cantidad": 10}]},
        headers=auth(donation_seed["donor_token"]),
    )

    res = client.get("/donations", headers=auth(donation_seed["donor_token"]))
    assert res.status_code == 200
    body = res.json()
    assert len(body["items"]) == 2
    assert body["total"] == 2

    d = body["items"][0]
    assert d["estado"] == "pendiente"
    assert d["codigoSeguimiento"].startswith("CA-")
    assert d["confirmadoAt"] is None
    assert d["id"] and d["createdAt"]
    item = d["items"][0]
    assert item["insumoNombre"] in ("Agua embotellada", "Arroz")
    assert item["centroNombre"] == "Centro CU05"
    assert item["organizacionNombre"] == "Org CU05"
    assert item["insumoUnidad"] in ("litros", "kg")


def test_get_donations_isolated_per_donor(client, donation_seed):
    """Un donante no ve los aportes de otro: donor2 no ve lo de donor1."""
    client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 30}]},
        headers=auth(donation_seed["donor_token"]),
    )
    # donor1 ve el suyo…
    mine = client.get("/donations", headers=auth(donation_seed["donor_token"]))
    assert len(mine.json()["items"]) == 1
    # …pero donor2 no ve nada.
    other = client.get("/donations", headers=auth(donation_seed["donor2_token"]))
    assert other.status_code == 200
    assert other.json()["items"] == []


def test_get_donations_paginacion(client, donation_seed):
    """`limit`/`offset` paginan; `total` refleja el conteo completo del donante."""
    client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need1"], "cantidad": 10}]},
        headers=auth(donation_seed["donor_token"]),
    )
    client.post(
        "/donations",
        json={"items": [{"needId": donation_seed["need2"], "cantidad": 5}]},
        headers=auth(donation_seed["donor_token"]),
    )

    pagina1 = client.get(
        "/donations?limit=1&offset=0", headers=auth(donation_seed["donor_token"])
    ).json()
    assert len(pagina1["items"]) == 1
    assert pagina1["total"] == 2
    assert pagina1["limit"] == 1
    assert pagina1["offset"] == 0

    pagina2 = client.get(
        "/donations?limit=1&offset=1", headers=auth(donation_seed["donor_token"])
    ).json()
    assert len(pagina2["items"]) == 1
    assert pagina2["items"][0]["id"] != pagina1["items"][0]["id"]


def test_concurrent_donations_never_oversell(tmp_path):
    """RF-02: 10 hilos comprometen 20 c/u sobre una necesidad de meta 100.

    Solo 5 deben entrar (5×20=100); los otros 5 reciben 422. La suma comprometida
    nunca supera la meta y la necesidad queda completada. Se usa SQLite en archivo
    (WAL + busy_timeout) con una conexión por hilo para que el bloqueo optimista
    de `Need` (version_id) ejerza el control real bajo concurrencia.
    """
    db_path = tmp_path / "conc.db"
    engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    s = Session()
    donor = User(email="d@conc.cl", password_hash="x", role=UserRole.DONOR)
    org_user = User(email="o@conc.cl", password_hash="x", role=UserRole.ORG)
    insumo = Insumo(nombre="Agua", categoria=InsumoCategory.AGUA, unidad="litros")
    s.add_all([donor, org_user, insumo])
    s.flush()
    org = Organization(
        user_id=org_user.id, nombre="Org", tipo_centro=TipoCentro.CENTRO_ACOPIO,
        estado=OrganizationStatus.ACTIVA,
    )
    s.add(org)
    s.flush()
    center = Center(
        nombre="C", organization_id=org.id, zona="Z", direccion="D",
        estado=CenterStatus.ACTIVO,
    )
    s.add(center)
    s.flush()
    need = Need(
        center_id=center.id, insumo_id=insumo.id, cantidad_requerida=100,
        urgencia=Urgencia.ALTA, estado=NeedStatus.ACTIVA,
    )
    s.add(need)
    s.commit()
    need_id = need.id
    donor_id = donor.id
    s.close()

    N = 10
    CANTIDAD = 20  # caben exactamente 5
    results: list[object] = []
    lock = threading.Lock()
    barrier = threading.Barrier(N)

    def worker() -> None:
        sess = Session()
        req = CreateDonationRequest(
            items=[DonationItemRequest(need_id=need_id, cantidad=CANTIDAD)]
        )
        barrier.wait()  # largar todos a la vez
        try:
            create_donation(sess, donor_id, req)
            outcome: object = 201
        except HTTPException as exc:
            outcome = exc.status_code
        except Exception as exc:  # noqa: BLE001 — cualquier otra cosa es un fallo del test
            outcome = repr(exc)
        finally:
            sess.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Estado final: nunca por encima de la meta; exactamente al tope y completada.
    s = Session()
    fresh = s.get(Need, need_id)
    assert fresh.cantidad_comprometida == 100
    assert fresh.cantidad_comprometida <= fresh.cantidad_requerida
    assert fresh.estado == NeedStatus.COMPLETADA
    s.close()

    assert results.count(201) == 5, f"esperaba 5 aceptados, fue {results}"
    assert results.count(422) == 5, f"esperaba 5 rechazados, fue {results}"
    assert all(r in (201, 422) for r in results), f"resultados inesperados: {results}"

    engine.dispose()
