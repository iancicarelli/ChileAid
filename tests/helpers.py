"""Helpers compartidos por las pruebas de humo y E2E (ambiente real por HTTP)."""

from __future__ import annotations

import os
import time
import uuid

import httpx
import pytest

# `... or default`: si la variable está definida pero vacía (p.ej. una variable
# de CI sin valor), os.environ.get devuelve "" en vez del default y httpx
# fallaría con UnsupportedProtocol. Con `or` una URL vacía también cae al default.
API_BASE_URL = os.environ.get("API_BASE_URL") or "http://localhost:8000"
FRONT_BASE_URL = os.environ.get("FRONT_BASE_URL") or "http://localhost:3000"

# Credenciales del seed de desarrollo (sobreescribibles por entorno).
DONOR = {
    "email": os.environ.get("SMOKE_DONOR_EMAIL", "pedro.soto@gmail.com"),
    "password": os.environ.get("SMOKE_DONOR_PASSWORD", "donante1234"),
}
ORG = {
    "email": os.environ.get("SMOKE_ORG_EMAIL", "bomberos.losangeles@chileaid.cl"),
    "password": os.environ.get("SMOKE_ORG_PASSWORD", "org1234"),
}
ADMIN = {
    "email": os.environ.get("SMOKE_ADMIN_EMAIL", "admin@chileaid.cl"),
    "password": os.environ.get("SMOKE_ADMIN_PASSWORD", "admin1234"),
}


# Un login por usuario por corrida: /auth/login está limitado a 5 intentos por
# minuto por IP (TC-CU17-03), y una suite completa lo agotaría enseguida.
_TOKEN_CACHE: dict[str, str] = {}


def login_token(api: httpx.Client, creds: dict[str, str]) -> str:
    """Devuelve el JWT del usuario (cacheado por corrida); si el rate limit del
    login está agotado, espera la ventana y reintenta. Falla el test si las
    credenciales no sirven."""
    if creds["email"] in _TOKEN_CACHE:
        return _TOKEN_CACHE[creds["email"]]
    for _ in range(3):
        res = api.post("/auth/login", json=creds)
        if res.status_code != 429:
            break
        time.sleep(62)  # ventana del limitador: 5/minuto por IP
    assert res.status_code == 200, f"login {creds['email']} → {res.status_code}: {res.text}"
    token = res.json()["access_token"]
    _TOKEN_CACHE[creds["email"]] = token
    return token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def unique_email(prefix: str) -> str:
    """Email único por corrida, para registros idempotentes contra una BD viva."""
    return f"{prefix}.{uuid.uuid4().hex[:8]}@test.chileaid.cl"


def find_center_with_open_need(api: httpx.Client, org_token: str) -> tuple[dict, dict]:
    """(centro, necesidad) del centro de la org autenticada con cupo disponible.

    Busca vía el panel de la org (así la donación creada después puede ser
    confirmada por esa misma org). Falla el test si la org no tiene centro o
    ninguna necesidad activa con cupo — en el seed de desarrollo siempre hay.
    """
    center_res = api.get("/org/center", headers=bearer(org_token))
    assert center_res.status_code == 200, (
        f"La org de prueba no tiene centro registrado: {center_res.text}"
    )
    center = center_res.json()
    for need in center["necesidades"]:
        restante = need["cantidadRequerida"] - need["cantidadComprometida"]
        if need["estado"] == "activa" and restante > 0:
            return center, need
    pytest.fail("El centro de la org de prueba no tiene necesidades activas con cupo")


def create_donation(api: httpx.Client, donor_token: str, need_id: str, cantidad: int) -> dict:
    """Compromete un aporte (TC-CU05-01) y devuelve el DonationDTO."""
    res = api.post(
        "/donations",
        headers=bearer(donor_token),
        json={"items": [{"needId": need_id, "cantidad": cantidad}]},
    )
    assert res.status_code == 201, res.text
    return res.json()


def confirm_reception(api: httpx.Client, org_token: str, codigo: str) -> None:
    """Confirma la recepción de un aporte por su código (TC-CU07-01)."""
    res = api.post(
        "/org/receptions/confirm", headers=bearer(org_token), json={"codigo": codigo}
    )
    assert res.status_code == 200, res.text
