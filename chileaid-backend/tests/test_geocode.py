"""Tests de geocodificación (RF-05): el servicio Nominatim, el endpoint
`GET /geocode` y el fallback de coordenadas al crear un centro sin coords.

Nunca se toca la red real: se mockea `httpx.get` (parseo del servicio) o
directamente `geocoding_service.geocode` (endpoint y fallback).
"""

from __future__ import annotations

import httpx

from app.services import geocoding_service
from app.services.geocoding_service import GeocodeHit
from tests.conftest import auth


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):  # noqa: D401 - respuesta OK simulada
        return None

    def json(self):
        return self._payload


# --- servicio: parseo de la respuesta de Nominatim ---


def test_geocode_parses_first_hit(monkeypatch):
    payload = [{"lat": "-33.4489", "lon": "-70.6693", "display_name": "Santiago, Chile"}]
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _FakeResponse(payload))
    assert geocoding_service.geocode("Plaza de Armas, Santiago") == GeocodeHit(
        -33.4489, -70.6693, "Santiago, Chile"
    )


def test_geocode_empty_result_is_none(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _FakeResponse([]))
    assert geocoding_service.geocode("dirección inexistente zzz") is None


def test_geocode_malformed_hit_is_none(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _FakeResponse([{"display_name": "x"}]))
    assert geocoding_service.geocode("algo") is None


def test_geocode_blank_query_skips_network(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError("no debería tocar la red con query vacía")

    monkeypatch.setattr(httpx, "get", _boom)
    assert geocoding_service.geocode("   ") is None


def test_geocode_network_error_is_none(monkeypatch):
    def _raise(*a, **k):
        raise httpx.ConnectError("boom")

    monkeypatch.setattr(httpx, "get", _raise)
    assert geocoding_service.geocode("cualquier cosa") is None


# --- endpoint GET /geocode (gateado con auth de org) ---


def test_geocode_endpoint_requires_auth(client, seed):
    res = client.get("/geocode", params={"q": "Santiago"})
    assert res.status_code == 401


def test_geocode_endpoint_returns_point(client, seed, monkeypatch):
    monkeypatch.setattr(
        geocoding_service, "geocode", lambda q: GeocodeHit(-33.44, -70.66, "Santiago, Chile")
    )
    res = client.get("/geocode", params={"q": "Santiago"}, headers=auth(seed["org_token"]))
    assert res.status_code == 200
    assert res.json() == {
        "latitud": -33.44,
        "longitud": -70.66,
        "displayName": "Santiago, Chile",
    }


def test_geocode_endpoint_null_when_not_found(client, seed, monkeypatch):
    monkeypatch.setattr(geocoding_service, "geocode", lambda q: None)
    res = client.get("/geocode", params={"q": "zzz"}, headers=auth(seed["org_token"]))
    assert res.status_code == 200
    assert res.json() is None


# --- fallback de coordenadas al crear el centro (A) ---

_BASE = {"nombre": "Centro Geo", "direccion": "Barros Arana 100", "zona": "Concepción"}


def test_create_center_without_coords_geocodes(client, seed, monkeypatch):
    monkeypatch.setattr(
        geocoding_service, "geocode", lambda q: GeocodeHit(-36.82, -73.05, "Concepción")
    )
    res = client.post("/org/center", json=_BASE, headers=auth(seed["org_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["latitud"] == -36.82 and body["longitud"] == -73.05


def test_create_center_geocode_failure_saves_null(client, seed, monkeypatch):
    monkeypatch.setattr(geocoding_service, "geocode", lambda q: None)
    res = client.post("/org/center", json=_BASE, headers=auth(seed["org_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["latitud"] is None and body["longitud"] is None


def test_create_center_with_coords_skips_geocode(client, seed, monkeypatch):
    def _boom(q):
        raise AssertionError("no debe geocodificar si el usuario mandó coords exactas")

    monkeypatch.setattr(geocoding_service, "geocode", _boom)
    payload = {**_BASE, "latitud": -37.4697, "longitud": -72.3522}
    res = client.post("/org/center", json=payload, headers=auth(seed["org_token"]))
    assert res.status_code == 201
    body = res.json()
    assert body["latitud"] == -37.4697 and body["longitud"] == -72.3522
