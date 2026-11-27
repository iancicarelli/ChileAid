# Despliegue en la VPS

ChileAid corre detrás del Caddy compartido del repo **vps-proxy** (ver su
`documentacion/guia-agregar-proyecto.md`). Este documento es esa guía con los
valores de ChileAid ya puestos.

| Dato | Valor |
|---|---|
| Subdominio | `chileaid.testarossa.cl` |
| Carpeta en la VPS | `/srv/chileaid` |
| Alias en la red `proxy` | `chileaid-web` (Nuxt, :3000) · `chileaid-api` (FastAPI, :8000) |
| Rutas | `/` → web · `/api/*` → API (Caddy quita `/api`) · Swagger en `/api/docs` |

```
Internet ──► Caddy (vps-proxy) ──► red "proxy" ──► chileaid-web:3000  (Nuxt SSR)
                    │                          └─► chileaid-api:8000  (FastAPI)
                    │                                   └─► db (red privada del proyecto)
                    └─ /api/* se reenvía sin el prefijo
```

Un solo origen para la web y la API: el navegador no hace peticiones cross-origin.
El SSR de Nuxt llega al backend por la red interna (`http://backend:8000`).

## Primera vez

1. **DNS** (Cloudflare, dominio `testarossa.cl`): registro **A** `chileaid` → IP de la
   VPS, **nube gris**, sin AAAA. Esperar a que `dig +short chileaid.testarossa.cl`
   muestre la IP antes de seguir (Let's Encrypt limita los intentos fallidos).

2. **Código y configuración**:
   ```bash
   sudo mkdir -p /srv/chileaid && sudo chown "$USER": /srv/chileaid
   git clone <url-del-repo> /srv/chileaid
   cd /srv/chileaid
   cp .env.example .env
   nano .env        # DB_PASSWORD y SECRET_KEY reales (openssl rand -hex 32); DEMO_MODE=true
   ```

3. **Levantar** (construye, migra, carga el seed y espera a que todo quede sano):
   ```bash
   deploy/deploy.sh
   docker network inspect proxy | grep -E 'chileaid-(web|api)'   # deben aparecer los dos alias
   ```

4. **Registrar el sitio en Caddy** (copiar, no symlink):
   ```bash
   cp /srv/chileaid/deploy/chileaid.caddy /srv/proxy/sites/
   cd /srv/proxy
   docker compose exec -w /etc/caddy caddy caddy validate   # solo si dice "Valid configuration":
   docker compose exec -w /etc/caddy caddy caddy reload
   ```

5. **Probar** (desde tu PC; la VPS solo tiene Docker):
   ```bash
   curl -I https://chileaid.testarossa.cl            # HTTP/2 200
   curl https://chileaid.testarossa.cl/api/           # {"message":"Backend is running"}
   cd tests && API_BASE_URL=https://chileaid.testarossa.cl/api \
     FRONT_BASE_URL=https://chileaid.testarossa.cl pytest smoke -m "smoke and not mutating"
   ```

## Actualizar

```bash
cd /srv/chileaid && git pull && deploy/deploy.sh
```

Caddy solo se toca si cambia `deploy/chileaid.caddy` (volver a copiarlo, validar y recargar).

## Modo demo

Con `DEMO_MODE=true` en `.env`, `deploy.sh` levanta también `demo-reset`, que deja la
base como el seed cada `DEMO_RESET_INTERVAL_SECONDS` (6 h por defecto). Para forzar un
reset a mano:

```bash
docker compose -f docker-compose.yml --profile demo exec demo-reset python reset_demo.py
```

## Cuidado

- **Nunca** `docker compose down -v`: borra el volumen de la base.
- La base no tiene backups. En modo demo no hacen falta (el seed la reconstruye); si
  algún día se publica la versión completa con datos reales, copiar el esquema de
  backups de ActivaMente.
