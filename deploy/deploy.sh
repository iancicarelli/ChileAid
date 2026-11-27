#!/usr/bin/env bash
# Actualiza el ambiente de esta carpeta con el código ya bajado (`git pull` antes):
#
#   cd /srv/chileaid && git pull && deploy/deploy.sh
#
# Construye las imágenes nuevas y levanta todo en orden (db → seed/migraciones →
# backend → frontend), esperando a que cada servicio quede sano. Si DEMO_MODE=true
# en .env, activa además el perfil "demo" (servicio demo-reset).
#
# Variable COMPOSE como en ActivaMente (default "docker compose -f docker-compose.yml";
# en local sin la red proxy: COMPOSE="docker compose").
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
log() { echo "[$(date '+%F %T')] $*"; }
read -r -a COMPOSE_CMD <<< "${COMPOSE:-docker compose -f docker-compose.yml}"

[[ -f .env ]] || { echo "falta .env (copiar .env.example y completar)" >&2; exit 1; }

# Servicios de larga vida a esperar sanos. `seed` no va en la lista: es de una sola
# corrida y lo arranca igual el depends_on del backend (service_completed_successfully).
PROFILE=()
SERVICES=(db backend frontend)
if grep -Eq '^DEMO_MODE=["'\'']?true' .env; then
  PROFILE=(--profile demo)
  SERVICES+=(demo-reset)
  log "modo demo: con servicio demo-reset"
fi

log "build"
"${COMPOSE_CMD[@]}" "${PROFILE[@]}" build

log "up"
"${COMPOSE_CMD[@]}" "${PROFILE[@]}" up -d --remove-orphans --wait --wait-timeout 300 "${SERVICES[@]}"

"${COMPOSE_CMD[@]}" "${PROFILE[@]}" ps
log "listo"
