#!/usr/bin/env bash
# =============================================================================
#  Skyfall CTI — Setup Script
#  Ejecuta desde la raíz del repositorio: ./setup.sh
# =============================================================================

set -euo pipefail

# ── Colores ──────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; RESET='\033[0m'

info()    { echo -e "${CYAN}[·]${RESET} $*"; }
success() { echo -e "${GREEN}[✓]${RESET} $*"; }
warn()    { echo -e "${YELLOW}[!]${RESET} $*"; }
die()     { echo -e "${RED}[✗] $*${RESET}" >&2; exit 1; }
section() { echo -e "\n${BOLD}${CYAN}══ $* ══${RESET}"; }

COMPOSE="docker compose -f deployment/docker-compose.yml"

# ── Banner ────────────────────────────────────────────────────────────────────
echo -e "${BOLD}${RED}"
cat << 'EOF'
  ███████╗██╗  ██╗██╗   ██╗███████╗ █████╗ ██╗     ██╗
  ██╔════╝██║ ██╔╝╚██╗ ██╔╝██╔════╝██╔══██╗██║     ██║
  ███████╗█████╔╝  ╚████╔╝ █████╗  ███████║██║     ██║
  ╚════██║██╔═██╗   ╚██╔╝  ██╔══╝  ██╔══██║██║     ██║
  ███████║██║  ██╗   ██║   ██║     ██║  ██║███████╗███████╗
  ╚══════╝╚═╝  ╚═╝   ╚═╝   ╚═╝     ╚═╝  ╚═╝╚══════╝╚══════╝
  CTI — Plataforma de Inteligencia de Amenazas
EOF
echo -e "${RESET}"

# ── 0. Verificar que estamos en la raíz del repo ──────────────────────────────
section "Verificando entorno"
[[ -f "deployment/docker-compose.yml" ]] || die "Ejecuta este script desde la raíz del repositorio Skyfall-CTI."

# ── 1. Verificar dependencias ─────────────────────────────────────────────────
check_dep() {
  command -v "$1" &>/dev/null || die "Dependencia no encontrada: $1. Instálala primero."
  success "$1 disponible"
}

check_dep docker
check_dep openssl
docker compose version &>/dev/null || die "Docker Compose v2 (plugin) no encontrado."
success "docker compose v2 disponible"

# ── 2. Preparar .env ──────────────────────────────────────────────────────────
section "Configurando .env"
ENV_FILE="deployment/.env"

if [[ ! -f "$ENV_FILE" ]]; then
  cp deployment/.env.example "$ENV_FILE"
  success "Creado $ENV_FILE desde .env.example"
else
  warn ".env ya existe — se conserva sin modificar"
fi

# Autocompletar claves vacías con valores generados
autofill_key() {
  local key="$1" value="$2"
  if grep -qE "^${key}=\s*$" "$ENV_FILE"; then
    # Usar | como separador para evitar conflictos con / en los valores
    sed -i.bak "s|^${key}=.*|${key}=${value}|" "$ENV_FILE" && rm -f "${ENV_FILE}.bak"
    success "Generado ${key}"
  else
    info "${key} ya configurado"
  fi
}

autofill_key "N8N_ENCRYPTION_KEY"  "$(openssl rand -hex 32)"
autofill_key "KAFKA_CLUSTER_ID"    "$(openssl rand -base64 16 | tr -d '=+/' | head -c 22)"
autofill_key "INTELOWL_DJANGO_SECRET" "$(openssl rand -hex 32)"

# Advertir variables que el usuario debe rellenar manualmente
warn_if_empty() {
  local key="$1"
  if grep -qE "^${key}=\s*$" "$ENV_FILE"; then
    warn "${key} está vacío — algunas funcionalidades pueden no operar"
  fi
}

warn_if_empty "N8N_DEFAULT_USER_PASSWORD"
warn_if_empty "GITHUB_TOKEN"
warn_if_empty "OTX_API_KEY"
warn_if_empty "GROK_API_KEY"
warn_if_empty "NVD_API_KEY"

# ── 3. Crear volúmenes Docker externos ───────────────────────────────────────
section "Creando volúmenes Docker"

VOLUMES=(
  deployment_neo4j_data
  deployment_n8n_data
  deployment_telegram_sessions
  deployment_intelowl_pg_data
  deployment_intelowl_generic_logs
  deployment_intelowl_static_content
  deployment_intelowl_shared_files
  deployment_kevin_mongo_data
  deployment_mitre_staging
  deployment_kafka_data
  deployment_feeds2stix_repo_cache
  deployment_feeds2stix_outputs
)

for vol in "${VOLUMES[@]}"; do
  if docker volume inspect "$vol" &>/dev/null; then
    info "Volumen $vol ya existe"
  else
    docker volume create "$vol" > /dev/null
    success "Creado volumen $vol"
  fi
done

# ── 4. Construir imágenes locales ─────────────────────────────────────────────
section "Construyendo imágenes"
info "Esto puede tardar varios minutos en el primer arranque..."
$COMPOSE build --parallel
success "Imágenes construidas"

# ── 5. Arrancar servicios ─────────────────────────────────────────────────────
section "Arrancando servicios"
$COMPOSE up -d
success "Todos los contenedores iniciados"

# ── 6. Esperar a que Intel-Owl esté listo ─────────────────────────────────────
section "Esperando a Intel-Owl"
info "Esto puede tardar hasta 3 minutos (primera migración de base de datos)..."

MAX_WAIT=180
ELAPSED=0
INTERVAL=5

while true; do
  STATUS=$(docker inspect --format='{{.State.Health.Status}}' intelowl 2>/dev/null || echo "starting")
  if [[ "$STATUS" == "healthy" ]]; then
    success "Intel-Owl está listo"
    break
  fi
  if [[ $ELAPSED -ge $MAX_WAIT ]]; then
    warn "Intel-Owl tardó más de ${MAX_WAIT}s — continuando de todas formas"
    warn "Puedes obtener la API key más tarde con:"
    warn "  docker exec intelowl python3 manage.py drf_create_token admin"
    break
  fi
  printf "\r${CYAN}[·]${RESET} Estado: %-12s — %ds/%ds " "$STATUS" "$ELAPSED" "$MAX_WAIT"
  sleep $INTERVAL
  ELAPSED=$((ELAPSED + INTERVAL))
done
echo ""

# ── 7. Obtener y guardar la API key de Intel-Owl ──────────────────────────────
section "Configurando Intel-Owl API Key"

INTELOWL_TOKEN=$(docker exec intelowl python3 manage.py drf_create_token admin 2>/dev/null \
  | grep -oE '[0-9a-f]{40}' | head -1 || true)

if [[ -n "$INTELOWL_TOKEN" ]]; then
  sed -i.bak "s|^INTELOWL_API_KEY=.*|INTELOWL_API_KEY=${INTELOWL_TOKEN}|" "$ENV_FILE" \
    && rm -f "${ENV_FILE}.bak"
  success "INTELOWL_API_KEY guardada en .env"

  # Reiniciar servicios que dependen de la API key
  info "Reiniciando servicios que usan la API key..."
  $COMPOSE up -d --no-deps intelowl-client dumps-crawler n8n skyfall-api
  success "Servicios reiniciados con la nueva key"
else
  warn "No se pudo obtener la API key automáticamente"
  warn "Obtenla manualmente:"
  warn "  docker exec intelowl python3 manage.py drf_create_token admin"
  warn "  → Pega el resultado en INTELOWL_API_KEY en deployment/.env"
fi

# ── 8. Resumen final ──────────────────────────────────────────────────────────
section "Setup completado"

echo -e ""
echo -e "  ${BOLD}Servicios disponibles:${RESET}"
echo -e "  ${GREEN}●${RESET}  Skyfall UI      →  http://localhost"
echo -e "  ${GREEN}●${RESET}  Skyfall API     →  http://localhost/api/docs"
echo -e "  ${GREEN}●${RESET}  Neo4j Browser   →  http://localhost/neo4j-browser/"
echo -e "  ${GREEN}●${RESET}  Intel-Owl       →  http://localhost:8002  (admin / admin)"
echo -e "  ${GREEN}●${RESET}  n8n             →  http://localhost:5679"
echo -e "  ${GREEN}●${RESET}  Kafka UI        →  http://localhost:8080"
echo -e "  ${GREEN}●${RESET}  KEVin API       →  http://localhost:8001"
echo -e ""
echo -e "  ${BOLD}Comandos útiles:${RESET}"
echo -e "  Ver logs:    ${CYAN}docker compose -f deployment/docker-compose.yml logs -f <servicio>${RESET}"
echo -e "  Estado:      ${CYAN}docker compose -f deployment/docker-compose.yml ps${RESET}"
echo -e "  Parar todo:  ${CYAN}docker compose -f deployment/docker-compose.yml down${RESET}"
echo -e ""
echo -e "  ${YELLOW}Consulta SETUP.md para más detalles y solución de problemas.${RESET}"
echo -e ""
