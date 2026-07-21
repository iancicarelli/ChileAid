# Suite de Pruebas — Chile Aid

Implementación de los casos de prueba de `documentación/TC.md` en tres niveles:

| Nivel | Dónde vive | Herramienta | Contra qué corre |
|---|---|---|---|
| **Humo (smoke)** | `tests/smoke/` | pytest + httpx | Un ambiente desplegado (compose local o producción) |
| **Integración** | `chileaid-backend/tests/` | pytest + TestClient + SQLite | En memoria, sin ambiente (ya corre en CI, etapa `test-backend`) |
| **E2E** | `tests/e2e/` | pytest-bdd (Gherkin en español) + Playwright | El stack completo de docker compose |

## Cómo correr

```bash
# Dependencias (una vez)
pip install -r tests/requirements.txt
playwright install chromium

# Levantar el ambiente objetivo (raíz del repo)
docker compose up -d --build

# Humo (todo, incluye los casos que crean datos)
cd tests && pytest smoke

# Humo de solo lectura (lo que corre el pipeline contra producción)
cd tests && pytest smoke -m "smoke and not mutating"

# E2E (Gherkin + navegador; headless por defecto, --headed para verlo)
cd tests && pytest e2e

# Integración (no necesita ambiente)
cd chileaid-backend && pytest
```

Variables de entorno (defaults = compose local con seed): `API_BASE_URL`,
`FRONT_BASE_URL`, `SMOKE_DONOR_EMAIL`/`SMOKE_DONOR_PASSWORD`,
`SMOKE_ORG_EMAIL`/`SMOKE_ORG_PASSWORD`, `SMOKE_ADMIN_EMAIL`/`SMOKE_ADMIN_PASSWORD`.

## Pruebas de humo (camino crítico)

| Test | TC | Por qué es smoke |
|---|---|---|
| `test_health_check` | — | Sin backend no hay nada más que probar |
| `test_stats_publicas` | — | Primer contacto de todo visitante (landing) |
| `test_tc_cu17_01_login_donante` | TC-CU17-01 | Sin login no hay nada más que probar |
| `test_tc_cu04_01_listado_y_necesidades` | TC-CU04-01 | Función pública más visitada |
| `test_tc_cu11_01_centros_georreferenciados` | TC-CU11-01 | Insumo de datos del mapa (geocodificación resuelta) |
| `test_tc_cu01_01_registro_organizacion` `mutating` | TC-CU01-01 | Alta de un actor clave |
| `test_tc_cu05_01_y_tc_cu07_01_ciclo_donacion` `mutating` | TC-CU05-01 + TC-CU07-01 | Corazón del negocio: comprometer y cerrar el ciclo |

Los marcados `mutating` crean datos reales; contra ambientes remotos se excluyen
(`-m "smoke and not mutating"`), que es lo que hacen las etapas `smoke-dev` y
`smoke-production` del pipeline tras cada deploy (URL vía las variables de CI
`DEV_SMOKE_API_BASE_URL` / `PROD_SMOKE_API_BASE_URL`).

## Pruebas de integración (trazabilidad TC → test)

Las reglas de negocio que cruzan módulos ya están cubiertas por la suite del
backend (`chileaid-backend/tests/`, 189 tests). Mapa de trazabilidad:

| Cadena | TC | Test que lo implementa |
|---|---|---|
| Necesidad ↔ Aporte | TC-CU03-01 | `test_org_needs.py::test_create_need_201_nace_activa_sin_compromisos` |
| | TC-CU03-02 | `test_org_needs.py::test_create_need_insumo_duplicado_activo_409` (+ `..._duplicado_cerrada_no_bloquea`) |
| | TC-CU03-03 | `test_org_needs.py::test_update_need_baja_exactamente_a_lo_comprometido_200` + `..._bajo_lo_comprometido_422` (+ precedencia del 409) |
| | TC-CU05-02 | `test_donation.py::test_oversell_returns_422_with_needid` |
| | TC-CU05-03 | `test_donation.py::test_need_reaches_meta_becomes_completada_then_422` + `test_non_positive_cantidad_returns_422` |
| Aporte ↔ Recepción ↔ Inventario | TC-CU07-01 | `test_reception.py::test_confirm_valid_updates_estado_and_recibida` |
| | TC-CU07-02 | `test_reception.py::test_confirm_unknown_code_returns_404` + `test_confirm_other_center_returns_403` |
| | TC-CU07-03 | `test_reception.py::test_confirm_twice_returns_409` |
| | TC-CU08-01 | `test_distribution.py::test_stock_derivado_solo_recibidos` + `test_create_lot_descuenta_stock` |
| | TC-CU08-03 | `test_distribution.py::test_create_lot_acumulado_no_sobregira` + `test_create_lot_insuficiente_422` |
| Emergencia ↔ Centro | TC-CU19-03 | `test_admin_emergencies.py::test_close_already_closed_409` + `test_org_center_emergency.py::test_edit_other_fields_keeps_historical_closed_link` |
| | TC-CU20-01 | `test_org_center_emergency.py::test_create_center_linked_to_active_emergency` |
| | TC-CU20-02 | `test_org_center_emergency.py::test_link_to_closed_emergency_422` |
| | TC-CU20-03 | `test_org_center_emergency.py::test_update_can_change_and_unlink` |
| Login ↔ Autorización por rol | TC-CU08-02 | `test_distribution.py::test_stock_requires_org_role` |
| Seguridad transversal | TC-CU17-03 | `test_auth_login.py::test_login_rate_limit_429_tras_5_intentos_por_minuto` |
| (complemento) | TC-CU17-01/02 | `test_auth_login.py::test_login_200_con_token`, `..._password_incorrecta_401`, `..._email_inexistente_401` |
| (complemento) | TC-CU01-01/02/03 | `test_auth_register.py::test_register_success_crea_user_org_y_hashea`, `..._email_duplicado_returns_409`, `..._rut_opcional` + `..._region_invalida_returns_422` |

> `test_org_needs.py` se escribió junto con esta suite (era el único hueco);
> el resto ya existía. Nota verificada al implementarlo: editar la cantidad
> requerida dejándola igual a lo comprometido **no** completa la necesidad
> (sigue activa con cobertura 100%); TC-CU03-03 quedó corregido acorde.

## Pruebas E2E (Gherkin + Playwright)

Cinco escenarios en `tests/e2e/features/*.feature` (español, `# language: es`),
uno por flujo de negocio:

| Escenario | Flujo |
|---|---|
| E2E-1 Ciclo completo de donación | registro donante (UI) → mapa (UI) → detalle (UI) → donar (UI, TC-CU05-01) → tracking (UI) → confirmación org (API, TC-CU07-01) → stock (API) → estado recibido (UI) |
| E2E-2 Ciclo de vida de una organización | registro org (API, TC-CU01-01) → aprobación admin (API) → login (UI) → centro + necesidad (API, TC-CU03-01) → lista de necesidades y perfil (UI) |
| E2E-3 Emergencia de principio a fin | crear (API, TC-CU19-01) → vincular centro (API, TC-CU20-01) → filtro y badge (API+UI) → donar → cerrar (API, TC-CU19-03) → vínculo histórico → desvincular (TC-CU20-03) |
| E2E-4 Cancelación | completar una necesidad (API, TC-CU05-03) → cancelar desde el tracking (UI, con `window.confirm`) → necesidad reabierta con cupo liberado (API) |
| E2E-5 Ciclo de distribución | donación recibida (API) → inventario (UI, TC-CU08-01) → despacho total (API) → stock en 0 y despacho extra rechazado (TC-CU08-03) |

**Convención**: el actor bajo prueba de cada escenario opera por el navegador;
los actores de apoyo (quien aprueba/confirma/administra al otro lado) actúan
por la API. Eso valida el recorrido de UI que importa sin volver frágil todo el
escenario. Cualquier paso de apoyo puede promoverse a UI más adelante.

Notas operativas:

- Los E2E **mutan la base local** (donaciones, orgs nuevas, emergencias); están
  pensados para el compose local con seed, no para producción. E2E-3 y E2E-4
  dejan el estado como lo encontraron (desvinculan / reabren).
- E2E-4 consume el cupo de una necesidad y lo libera al cancelar; si un
  escenario anterior agotó todas las necesidades del centro del seed, recrear
  el ambiente (`docker compose down -v && up --build`) restaura el seed.
- Los selectores usan los textos/placeholder reales de los formularios
  (`LoginForm.vue`, `DonorRegisterForm.vue`, `TrackingView.vue`); si la UI
  cambia esos textos, ajustar el paso correspondiente.
- **Rate limit del login (5/min por IP, TC-CU17-03):** los helpers cachean el
  token por corrida y reintentan tras la ventana si reciben 429, pero correr
  smoke y E2E varias veces seguidas puede agotar el cupo igual (los logins por
  UI no reintentan). Si un login falla con 429, esperar un minuto y relanzar.
- Tras la hidratación SSR de Nuxt, interactuar con formularios recién cargados
  requiere `wait_for_load_state("networkidle")` (un `fill` pre-hidratación no
  dispara la reactividad de Vue); ver el paso de donación de E2E-1.
