"""Tests del contenido estático del landing (`/content/*`, público, sin token)."""

from __future__ import annotations


def test_hero_publico(client):
    res = client.get("/content/hero")
    assert res.status_code == 200
    body = res.json()
    assert body["badge"] and body["title"]
    assert body["primaryCta"] == "Donar Ahora"
    assert body["secondaryCta"] == "Registrar Centro de Acopio"


def test_how_it_works(client):
    res = client.get("/content/how-it-works")
    assert res.status_code == 200
    cards = res.json()
    assert len(cards) == 2
    assert {c["id"] for c in cards} == {"ciudadanos", "organizaciones"}
    assert all(c["steps"] and c["accent"] in ("navy", "alert") for c in cards)


def test_tutorial(client):
    res = client.get("/content/tutorial")
    assert res.status_code == 200
    tracks = res.json()
    assert len(tracks) == 2
    assert {t["id"] for t in tracks} == {"donante", "organizacion"}
    for track in tracks:
        assert track["accent"] in ("navy", "alert")
        assert track["steps"]
        assert all(s["icon"] and s["title"] and s["description"] for s in track["steps"])


def test_emergency_numbers(client):
    res = client.get("/content/emergency-numbers")
    assert res.status_code == 200
    nums = {n["number"] for n in res.json()}
    assert nums == {"131", "132", "133"}
