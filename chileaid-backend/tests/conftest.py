"""Fixtures de los tests de integración (TestClient + SQLite en memoria).

La app lee `DATABASE_URL`/`SECRET_KEY` del entorno al importarse, así que se
fijan ANTES de importar nada de `app`. Los requests usan un engine SQLite propio
(StaticPool → una sola conexión en memoria compartida) inyectado vía
`dependency_overrides[get_db]`; el engine real de la app no se toca.
"""

from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production-use-32chars")
os.environ.setdefault("ALGORITHM", "HS256")
os.environ.setdefault("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.limiter import limiter
from app.core.security import create_access_token
from app.db.database import get_db
from app.main import app
from app.models import (
    Base,
    DocumentType,
    Organization,
    OrganizationDocument,
    OrganizationStatus,
    TipoCentro,
    User,
    UserRole,
)

# Engine de test: SQLite en memoria, compartido entre conexiones (StaticPool).
engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# Email de otra cuenta ya existente, para el caso de colisión en el PUT.
EMAIL_OCUPADO = "ocupado@test.cl"


@pytest.fixture(autouse=True)
def _no_geocoding_network(monkeypatch):
    """Corta la red hacia Nominatim en toda la suite (RF-05).

    El alta/edición de un centro sin coordenadas geocodifica la dirección; sin
    esto, cada test que crea un centro sin coords pegaría a Nominatim por red
    real (lento, flaky, contra su política). Por defecto `httpx.get` devuelve
    "sin resultados" → `geocode` da `None` (coords null), preservando la lógica
    real del service. Los tests que quieran un punto concreto mockean
    `geocoding_service.geocode` (o `httpx.get`) en su propio cuerpo, lo que pisa
    este default.
    """
    import httpx

    class _NoNetworkResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> list:
            return []

    monkeypatch.setattr(httpx, "get", lambda *a, **k: _NoNetworkResponse())


@pytest.fixture()
def db():
    """Crea el esquema, entrega una sesión y limpia las tablas al terminar."""
    Base.metadata.create_all(bind=engine)
    session = TestSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def seed(db):
    """Puebla un set mínimo: admin, donante, org activa (+doc), org rechazada y
    una cuenta extra que ocupa un email. Devuelve ids y tokens listos para usar."""
    admin = User(email="admin@test.cl", password_hash="x", role=UserRole.ADMIN)
    donor = User(
        email="donor@test.cl", password_hash="x", role=UserRole.DONOR,
        nombre="Pedro", apellido="Soto",
    )
    org_user = User(email="org.activa@test.cl", password_hash="x", role=UserRole.ORG)
    rech_user = User(email="org.rechazada@test.cl", password_hash="x", role=UserRole.ORG)
    ocupado = User(
        email=EMAIL_OCUPADO, password_hash="x", role=UserRole.DONOR,
        nombre="Otra", apellido="Cuenta",
    )
    db.add_all([admin, donor, org_user, rech_user, ocupado])
    db.flush()

    org = Organization(
        user_id=org_user.id,
        nombre="Org Activa",
        rut="11.111.111-1",
        tipo_centro=TipoCentro.AMBOS,
        direccion="Calle Uno 100",
        region="Bío Bío",
        contacto_nombre="Juan Pérez",
        telefono="+56911111111",
        estado=OrganizationStatus.ACTIVA,
        motivo_rechazo=None,
    )
    db.add(org)
    db.flush()
    db.add(OrganizationDocument(
        organization_id=org.id,
        nombre_archivo="registro.pdf",
        ruta="/docs/registro.pdf",
        tipo=DocumentType.PDF,
    ))

    org_rech = Organization(
        user_id=rech_user.id,
        nombre="Org Rechazada",
        rut="22.222.222-2",
        tipo_centro=TipoCentro.CENTRO_ACOPIO,
        direccion="Calle Dos 200",
        region="Araucanía",
        contacto_nombre="Ana Rojas",
        telefono="+56922222222",
        estado=OrganizationStatus.RECHAZADA,
        motivo_rechazo="Documentación institucional incompleta",
    )
    db.add(org_rech)
    db.flush()
    db.commit()

    def token(user: User, organization: Organization | None = None) -> str:
        payload = {"sub": str(user.id), "role": user.role.value}
        if organization is not None:
            payload["organization_id"] = str(organization.id)
        return create_access_token(payload)

    return {
        "org_id": str(org.id),
        "org_user_email": org_user.email,
        "org_token": token(org_user, org),
        "rech_token": token(rech_user, org_rech),
        "donor_token": token(donor),
        "admin_token": token(admin),
    }


@pytest.fixture()
def client(db):
    """TestClient con `get_db` apuntando al engine SQLite de test.

    Resetea el rate limiter (§2.3) antes de cada test: su storage es un
    singleton en memoria compartido por todo el proceso de pytest, así que sin
    esto un test que agota el límite de `/auth/login` dejaría a los tests
    siguientes recibiendo 429 en vez de 200/401.
    """
    limiter.reset()

    def override_get_db():
        session = TestSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def auth(token: str) -> dict[str, str]:
    """Header de autorización Bearer para los requests."""
    return {"Authorization": f"Bearer {token}"}
