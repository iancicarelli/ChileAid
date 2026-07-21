# Análisis del Proyecto — Chile Aid

Análisis técnico de la plataforma Chile Aid: aspectos destacables, aspectos técnicos relevantes y limitaciones importantes. Elaborado a partir del código real del repositorio (backend FastAPI, frontend Nuxt 4, pipeline GitLab CI y configuración de despliegue).

---

## 1. Aspectos Destacables del Proyecto

### 1.1 Estilo arquitectónico elegido con justificación en atributos de calidad

El sistema adopta un **Monolito por Capas (Layered Monolith)**: una única unidad de despliegue con el backend FastAPI exponiendo la API REST y el frontend Nuxt co-ubicado en el mismo VPS. La decisión no es por omisión sino que responde a los atributos de calidad priorizados:

- **Disponibilidad**: ante una caída durante una campaña activa, el sistema debe recuperarse en menos de 30 segundos. Un monolito reduce las piezas móviles que el gestor de procesos debe vigilar — un único proceso a reiniciar, sin coordinación de estado entre servicios distribuidos ni problemas de reconexión tras el reinicio. Menos superficie de fallo distribuido implica una recuperación más simple y predecible, crítico sin infraestructura de orquestación (Kubernetes, balanceadores).
- **Comportamiento temporal**: el escenario de 5–10 donantes comprometiendo simultáneamente la misma necesidad exige actualizar la barra de progreso en menos de 3 segundos sin sobrestock. Al ser un único proceso, las validaciones de concurrencia se resuelven con transacciones directas contra la base de datos, sin latencia de llamadas de red entre servicios.
- **Restricciones del proyecto**: como MVP con tiempo y recursos acotados, el monolito reduce la complejidad operativa (un solo pipeline, una sola configuración de entorno) frente a microservicios, que exigirían descubrimiento de servicios, comunicación inter-servicio y observabilidad distribuida sin aportar valor a esta escala.

El costo asumido es el **acoplamiento de despliegue** (no se escala frontend y backend de forma independiente; una falla del backend puede requerir reiniciar el sistema completo). Este trade-off se acepta en el contexto de una sola instancia y se mitiga con separación estricta de responsabilidades en el código, de modo que una futura extracción a servicios no exija rediseñar la lógica interna.

### 1.2 Patrones de arquitectura interna aplicados con disciplina

- **Backend — Arquitectura en Capas estricta** (`routers → schemas → services → models`): los routers solo manejan HTTP y seguridad; los schemas Pydantic definen los contratos de entrada/salida; los services concentran las reglas de negocio (cobertura, sobrestock, transiciones de estado); los models ORM aíslan la persistencia. Un cambio en una tabla no se propaga a los contratos de la API — el impacto queda contenido en la capa inferior.
- **Frontend — MVVM** (View: `pages/`+`components/`; ViewModel: `composables/`; Model: `services/`): la lógica de interfaz vive en composables reactivos y las llamadas a la API en services tipados. Esto permite rediseñar la interfaz con rapidez (crítico bajo la presión de una emergencia activa) sin tocar la lógica de control ni el contrato con el backend. El patrón se respeta de forma consistente en las ~17 vistas y 18 composables del proyecto.
- **Contrato de datos espejo**: los schemas Pydantic del backend replican exactamente los DTO TypeScript del frontend (claves en español, camelCase, mismos enums). Conectar una pantalla al backend real consistió en cambiar el cuerpo de un service-mock por un `$fetch` — sin capa de adaptación intermedia.

### 1.3 Manejo riguroso de la concurrencia (regla de no-sobrestock)

El punto más delicado del dominio — varios donantes comprometiendo la misma necesidad a la vez — se resuelve con **defensa en tres niveles**: lock pesimista (`SELECT … FOR UPDATE`) al crear donaciones y confirmar recepciones, lock optimista (`version_id` con reintento sobre estado fresco) como respaldo, y un `CheckConstraint` en la base de datos como última red. La misma disciplina se aplica al registrar lotes de distribución (el despacho no puede superar el stock disponible).

### 1.4 Valores derivados, no persistidos

La cobertura de una necesidad, el estado de saturación de un centro, los agregados de una emergencia y el stock disponible (`recibido − distribuido`) se **calculan en el momento de la consulta** en lugar de almacenarse. Esto elimina toda una clase de bugs de desincronización: no existe un contador que pueda quedar desactualizado respecto a las transacciones reales.

### 1.5 Trazabilidad como principio de diseño

- Cada aporte genera un **código de seguimiento único** (`CA-` + 8 caracteres) que acompaña todo el ciclo: compromiso → entrega física → confirmación de recepción. El frontend genera el **código QR** del aporte (`qrcode.vue`) y la organización puede escanearlo (`@zxing`) para confirmar la recepción.
- Las cancelaciones son **lógicas, nunca destructivas**: los ítems se marcan inactivos con su motivo (cancelación del donante o cierre de necesidad), preservando el historial completo.
- El feed de actividad del administrador se alimenta de una tabla de **eventos inmutables** (`activity_log`) escritos al momento de ocurrir cada acción, en vez de reconstruir la historia derivándola de los datos actuales (lo que daría fechas incorrectas).
- Los lotes de distribución son registros planos inmutables: lo despachado no se edita ni se borra.

### 1.6 Integración de servicios externos con degradación elegante

- **Geocodificación (Nominatim/OpenStreetMap)**: si la organización no ingresa coordenadas, el backend geocodifica la dirección automáticamente; si el servicio externo falla, el centro se guarda sin coordenadas en lugar de bloquear el alta (falla en silencio, el flujo principal no depende del servicio externo). La organización además puede fijar el punto exacto en un mini-mapa interactivo (Leaflet).
- **Almacenamiento de documentos (S3 compatible)**: subida en dos pasos con URLs prefirmadas (el archivo va directo del navegador al storage, sin pasar por el backend) y descarga con URLs firmadas temporales. El cliente S3 se construye de forma diferida: si el storage no está configurado, solo fallan los endpoints de documentos (503 con mensaje claro), no el arranque del sistema.

### 1.7 Experiencia de usuario cuidada

- **Diseño responsivo mobile-first** (Tailwind CSS): la plataforma es usable desde un teléfono, que es el dispositivo realista de un donante durante una emergencia. Componentes como la leyenda del mapa son colapsables en móvil y fijos en escritorio.
- **Mapa público accesible desde la landing** sin necesidad de cuenta, con marcadores diferenciados por estado de saturación, leyenda de simbología y **login diferido**: el visitante anónimo que presiona "Donar" es enviado al login y retorna automáticamente al flujo donde estaba (con guarda anti open-redirect).
- **Tutorial de dos carriles** en la landing ("cómo donar" / "cómo solicitar") con contenido servido desde la API, coherente con la decisión de que todo el contenido del cliente salga del backend.
- **Nuxt como framework**: el enrutamiento por convención de archivos (`pages/`) eliminó la configuración manual de rutas, y el renderizado del lado del servidor mejora la primera carga de las vistas públicas.

---

## 2. Aspectos Técnicos Relevantes

### 2.1 Stack tecnológico

| Capa | Tecnología |
|---|---|
| Backend | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic |
| Base de datos | PostgreSQL 15 (producción/desarrollo), SQLite in-memory (tests) |
| Frontend | Nuxt 4 (Vue 3, composition API), Tailwind CSS, Leaflet (mapas), qrcode.vue + @zxing (QR) |
| Autenticación | JWT (Bearer), bcrypt para hashing de contraseñas, slowapi (rate limiting) |
| Infraestructura | Docker + Docker Compose, GitLab CI/CD, registro de contenedores de GitLab, VPS con reverse proxy TLS |
| Servicios externos | Nominatim/OSM (geocodificación), storage compatible S3 (documentos) |

Beneficio directo de FastAPI: la **documentación interactiva de la API (Swagger UI / OpenAPI)** se genera automáticamente desde los schemas Pydantic en `/docs`, siempre sincronizada con el código — sirvió como contrato vivo entre los equipos de frontend y backend.

### 2.2 Estructura del sistema e integración entre componentes

Repositorio único con dos aplicaciones (`chileaid-backend/`, `chileaid-frontend/`) más la configuración de orquestación en la raíz. La integración es exclusivamente por **HTTP/JSON sobre contratos tipados**: el frontend nunca accede a la base de datos y el backend no conoce las vistas. El rol del usuario viaja en el JWT (`role`: donor/org/admin) y determina la autorización de cada endpoint mediante dependencias reutilizables (`require_role`); la organización autenticada se resuelve siempre del token, nunca de un identificador en la URL (previene acceso a recursos ajenos).

### 2.3 Persistencia de datos

Once tablas gestionadas con **migraciones Alembic** (la migración inicial fue autogenerada contra un Postgres real y verificada contra el esquema del ORM). Decisiones de modelado relevantes:

- Donación = header (código de seguimiento, estado) + ítems (uno por necesidad), lo que permite que un aporte cubra varias necesidades de un mismo centro con cancelación parcial por ítem.
- Integridad reforzada en la propia base: constraint de no-sobrestock, unicidad de email y de código de seguimiento, enums de dominio.
- Bajas lógicas (soft-delete) en catálogo de insumos e ítems de donación, preservando referencias históricas.
- El volumen de Postgres persiste en un volumen Docker (`pgdata`); un script de seed idempotente puebla datos de desarrollo (admin, catálogo, organizaciones, donantes, emergencias y centros georreferenciados).

### 2.4 Seguridad básica implementada

- Contraseñas hasheadas con **bcrypt**; nunca en texto plano en reposo.
- **JWT firmado y verificado server-side**: el endpoint `/auth/me` valida firma y expiración en cada rehidratación de sesión (un token con firma manipulada recibe 401); el decode en cliente se usa solo como valor optimista inmediatamente tras el login.
- **Rate limiting** en el login (5 intentos/minuto por IP) contra fuerza bruta, con mensaje de error genérico que no revela si el email existe (previene enumeración de cuentas).
- Autorización por rol en cada endpoint (401 sin token, 403 rol incorrecto); recursos de organización resueltos del token.
- Validación cruzada de contraseñas y de campos en el backend (no solo en el cliente); la clave secreta del JWT es validada al arranque (rechaza valores débiles de menos de 32 caracteres).
- Cookie de sesión con `secure` (fuera de desarrollo) y `sameSite=lax`; expiración del token alineada con la de la cookie (7 días).
- CORS parametrizado por variable de entorno (orígenes explícitos, no `*`).
- TLS terminado en el reverse proxy de producción (HTTPS + HSTS), configurado a nivel de infraestructura.

### 2.5 Variables de entorno y configuración

Toda la configuración sale del entorno mediante `pydantic-settings`: conexión a la base (`DATABASE_URL`), JWT (`SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`), CORS (`CORS_ORIGINS`), storage (`S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET_NAME`, `S3_REGION`), geocodificación (`NOMINATIM_URL`, `NOMINATIM_USER_AGENT`) y las URLs públicas del frontend (`NUXT_PUBLIC_API_BASE`, `NUXT_API_BASE_SERVER`). El repositorio incluye un `.env.ejemplo` documentado con los valores de desarrollo y producción; los secretos reales viven en las variables protegidas de GitLab CI y nunca se versionan.

### 2.6 Contenedores y despliegue

`docker-compose.yml` orquesta cuatro servicios con orden de arranque garantizado:

1. **db** (Postgres 15 alpine) con healthcheck (`pg_isready`);
2. **backend**, que espera a que la base esté sana y ejecuta `alembic upgrade head` antes de levantar uvicorn;
3. **seed**, un servicio efímero que aplica migraciones y puebla datos idempotentes;
4. **frontend** (Nuxt en modo servidor).

Las imágenes se consumen desde el registro de contenedores (`REGISTRY_IMAGE`), con `restart: unless-stopped` para recuperación automática ante caídas — coherente con el requisito de disponibilidad del estilo arquitectónico.

### 2.7 Pipeline CI/CD (GitLab) — operativo de punta a punta

Tres etapas encadenadas en `.gitlab-ci.yml`:

| Etapa | Qué hace |
|---|---|
| **test** | `test-backend`: instala dependencias y corre la suite completa de **pytest** (más de 150 pruebas de integración con TestClient, cubriendo autenticación, registro, necesidades, donaciones, cancelación, recepción, distribución, catálogo, emergencias, estadísticas y geocodificación). `test-frontend`: `npm ci` + `npm run build` (verifica compilación y tipado). |
| **build** | Construye las imágenes Docker de frontend y backend, las etiqueta con el SHA del commit y `latest`, y las publica en el registro (solo rama `develop`). |
| **deploy** | Por SSH al VPS: copia el `docker-compose.yml`, escribe el `.env` desde las variables protegidas de CI, hace `docker compose pull && up -d` y limpia imágenes antiguas. |

El pipeline está **funcionando correctamente**: cada push a `develop` que pasa las pruebas termina desplegado en producción sin intervención manual. Un test rojo detiene el despliegue.

### 2.8 Cobertura funcional

Los requisitos funcionales del MVP están implementados y conectados de punta a punta: los tres roles completos (donante, organización, administrador), el ciclo de vida completo de la donación (comprometer → seguimiento → confirmación de recepción → stock → distribución, con cancelación), la verificación de organizaciones con documentos, la gestión de emergencias con vinculación de centros, el catálogo global de insumos, el mapa georreferenciado público y las métricas de plataforma. No queda ninguna pantalla corriendo sobre datos simulados (mocks).

---

## 3. Limitaciones Importantes

### 3.1 Restricciones derivadas del estilo arquitectónico

- **Escalamiento acoplado**: al ser un monolito de instancia única, no es posible escalar horizontalmente el backend ni separar la carga del frontend sin refactorizar el despliegue. Un pico de tráfico masivo (una emergencia de alcance nacional) superaría la capacidad de un solo VPS.
- **Sin alta disponibilidad real**: la recuperación depende del reinicio automático de contenedores (`restart: unless-stopped`); no hay réplicas, balanceo ni failover. Una falla del VPS o de la base de datos deja la plataforma completa fuera de línea.
- **Rate limiting en memoria de proceso**: el limitador del login guarda su estado en memoria; si en el futuro hubiese múltiples instancias del backend, el límite dejaría de ser global (habría que moverlo a un storage compartido como Redis).

### 3.2 Funcionalidades no implementadas

- **Recuperación de contraseña**: no existe flujo de "olvidé mi contraseña" ni verificación de email en el registro. Un usuario que pierde su clave requiere intervención manual en la base de datos.
- **Notificaciones**: la plataforma no envía correos ni avisos (por ejemplo, a una organización cuando es aprobada o rechazada, o a un donante cuando su aporte es confirmado); el usuario debe consultar su estado entrando a la plataforma.
- **Sin refresh token**: se optó por alinear la expiración del JWT con la de la cookie (7 días) en lugar de implementar renovación de tokens. Un token robado es válido hasta su expiración; no hay revocación server-side (el logout es solo client-side, borra la cookie).
- **Gestión de administradores**: la cuenta de administrador se crea por seed; no hay interfaz para crear, gestionar o auditar cuentas de administrador.
- **Un centro por organización**: el modelo restringe a cada organización a un único centro de acopio; una ONG con presencia en varias regiones necesitaría varias cuentas.
- **Métricas agregadas limitadas por unidades heterogéneas**: las "entregas realizadas" se cuentan por número de despachos y no por cantidad total, porque sumar kilos, litros y unidades en un solo número carecería de sentido físico. No hay reportes por categoría de insumo ni series de tiempo.

### 3.3 Deuda técnica y aspectos pendientes de mejora

- **Pruebas del frontend**: el pipeline solo verifica que el frontend compile (`npm run build`); no hay pruebas unitarias de composables ni pruebas end-to-end de flujos de interfaz (Cypress/Playwright). La lógica de los ViewModels queda sin red de seguridad automatizada.
- **Documentación de despliegue incompleta**: falta documentar en el README que el entorno de desarrollo corre sobre HTTP por simplicidad y que producción va detrás de TLS (único cabo suelto registrado en el plan de trabajo).
- **Listado de centros sin paginar**: `GET /centers` devuelve todos los centros porque el mapa necesita plotear todos los pines en una pasada (decisión explícita y documentada). Con cientos de centros habría que introducir clustering o carga por viewport.
- **Dependencia del Nominatim público**: la geocodificación usa la instancia pública de OpenStreetMap, que tiene límites de uso estrictos; para producción seria correspondería self-hostear Nominatim o contratar un servicio (la URL ya es parametrizable por variable de entorno).
- **Despliegue solo desde `develop`**: el pipeline construye y despliega únicamente desde esa rama; no hay entorno de staging separado ni estrategia de release por tags — cada merge a `develop` va directo a producción.
- **Observabilidad mínima**: no hay monitoreo, alertas, métricas de aplicación ni logging estructurado centralizado; el diagnóstico de un incidente en producción depende de los logs de los contenedores.
- **Sin auditoría de accesibilidad**: la interfaz es responsiva pero no fue auditada contra WCAG (contraste, navegación por teclado, lectores de pantalla) — relevante para una plataforma de ayuda humanitaria dirigida al público general.

### 3.4 Contexto de las limitaciones

Ninguna de estas limitaciones bloquea el objetivo del MVP: los flujos funcionales están completos, probados y desplegados. La deuda técnica de seguridad y de infraestructura identificada durante el desarrollo (migraciones, validación de JWT server-side, rate limiting, endurecimiento de configuración, paginación, cliente S3 diferido) fue **resuelta antes del cierre**, quedando documentada en el plan de trabajo del proyecto. Las limitaciones restantes son las esperables de un producto de una sola instancia en etapa de validación, y la separación estricta de capas deja preparada la extracción a servicios independientes si la escala lo exige.
