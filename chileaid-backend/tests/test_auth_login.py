"""Tests de integración de POST /auth/login, incluido el rate limit (§2.3).

El seed no sirve para login real (`password_hash="x"` no es un hash bcrypt
válido); cada test registra su propio usuario vía `/auth/register/donor` para
tener una password conocida.
"""

from __future__ import annotations


def _payload(**overrides) -> dict:
    base = {
        "nombre": "María",
        "apellido": "González",
        "email": "login.test@test.cl",
        "password": "secreta123",
        "confirmPassword": "secreta123",
    }
    base.update(overrides)
    return base


def _register(client, **overrides) -> dict:
    payload = _payload(**overrides)
    res = client.post("/auth/register/donor", json=payload)
    assert res.status_code == 201, res.text
    return payload


def test_login_200_con_token(client):
    payload = _register(client)
    res = client.post(
        "/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert res.status_code == 200
    assert "access_token" in res.json()


def test_login_password_incorrecta_401(client):
    payload = _register(client)
    res = client.post(
        "/auth/login",
        json={"email": payload["email"], "password": "incorrecta"},
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "Email o contraseña incorrectos"


def test_login_email_inexistente_401(client):
    """Mismo mensaje genérico que password incorrecta: no revela si el email existe."""
    res = client.post(
        "/auth/login",
        json={"email": "no.existe@test.cl", "password": "cualquiera"},
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "Email o contraseña incorrectos"


def test_login_rate_limit_429_tras_5_intentos_por_minuto(client):
    """El 6to intento de login en el mismo minuto, desde la misma IP, → 429."""
    payload = _register(client)
    body = {"email": payload["email"], "password": "incorrecta"}

    for _ in range(5):
        res = client.post("/auth/login", json=body)
        assert res.status_code == 401

    res = client.post("/auth/login", json=body)
    assert res.status_code == 429


def test_login_rate_limit_cuenta_intentos_exitosos_tambien(client):
    """El límite es por IP, no solo por fallos: intentos exitosos también cuentan."""
    payload = _register(client)
    body = {"email": payload["email"], "password": payload["password"]}

    for _ in range(5):
        res = client.post("/auth/login", json=body)
        assert res.status_code == 200

    res = client.post("/auth/login", json=body)
    assert res.status_code == 429
