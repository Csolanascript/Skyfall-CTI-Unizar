#!/usr/bin/env bash
# Script de inicialización para nuevo entorno Skyfall-CTI.
# Ejecutar UNA VEZ en el servidor destino ANTES de docker compose up.
#
# Uso:
#   ./init_new_server.sh --backup-dir /ruta/al/backup [--project deployment]
#
# Pasos que realiza:
#   1. Verifica dependencias (docker)
#   2. Verifica que existe el fichero .env
#   3. Restaura volúmenes con integridad SHA256
#   4. Imprime instrucciones finales

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
DEPLOYMENT_DIR="$REPO_ROOT/deployment"

PROJECT_NAME="${COMPOSE_PROJECT_NAME:-unizar}"
BACKUP_DIR=""

usage() {
  cat <<EOF
Uso:
  $(basename "$0") --backup-dir RUTA [--project NOMBRE]

Opciones:
  --backup-dir   Carpeta de backup generada por backup_volumes.sh (obligatorio)
  --project      Nombre del proyecto Compose. Default: ${PROJECT_NAME}
  -h, --help     Mostrar ayuda

Ejemplo:
  $(basename "$0") --backup-dir /opt/skyfall-backup/20260511_120000
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --backup-dir) BACKUP_DIR="$2"; shift 2 ;;
    --project)    PROJECT_NAME="$2"; shift 2 ;;
    -h|--help)    usage; exit 0 ;;
    *) echo "[ERROR] Opción no reconocida: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "$BACKUP_DIR" ]]; then
  echo "[ERROR] --backup-dir es obligatorio" >&2
  usage
  exit 1
fi

echo "============================================================"
echo "  Skyfall-CTI — Inicialización de nuevo servidor"
echo "============================================================"

# 1. Dependencias
if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] docker no está disponible en PATH" >&2
  exit 1
fi
echo "[OK] Docker disponible: $(docker --version)"

# 2. Verificar .env
if [[ ! -f "$DEPLOYMENT_DIR/.env" ]]; then
  echo ""
  echo "[ERROR] No existe deployment/.env"
  echo "  Copia deployment/.env.example a deployment/.env y rellena:"
  echo "    - N8N_ENCRYPTION_KEY  (CRÍTICO: debe ser idéntica al backup)"
  echo "    - N8N_DEFAULT_USER_PASSWORD"
  echo "    - INTELOWL_API_KEY"
  echo "    - INTELOWL_DB_PASSWORD"
  echo "    - INTELOWL_DJANGO_SECRET"
  echo "    - NEO4J_AUTH / NEO4J_PASSWORD"
  echo "    - GROK_API_KEY, GITHUB_TOKEN, OTX_API_KEY, etc."
  echo ""
  exit 1
fi
echo "[OK] deployment/.env encontrado."

# Advertencia sobre N8N_ENCRYPTION_KEY
N8N_KEY=$(grep -E '^N8N_ENCRYPTION_KEY=' "$DEPLOYMENT_DIR/.env" | cut -d= -f2 | tr -d ' ')
if [[ -z "$N8N_KEY" ]]; then
  echo ""
  echo "[WARN] N8N_ENCRYPTION_KEY está vacía en .env"
  echo "  Si restauras el volumen n8n_data, n8n no podrá descifrar las"
  echo "  credenciales guardadas. Usa la misma clave que tenías antes."
  echo ""
fi

# 3. Restaurar volúmenes
echo ""
echo "[INFO] Restaurando volúmenes desde: $BACKUP_DIR"
COMPOSE_PROJECT_NAME="$PROJECT_NAME" bash "$SCRIPT_DIR/restore_volumes.sh" \
  --backup-dir "$BACKUP_DIR" \
  --project "$PROJECT_NAME"

# 4. Instrucciones finales
echo ""
echo "============================================================"
echo "  SIGUIENTE PASO:"
echo "============================================================"
echo ""
echo "  cd $DEPLOYMENT_DIR"
echo "  docker compose up -d"
echo ""
echo "  URLs de acceso (cuando levante):"
echo "    UI principal:   http://localhost:3000"
echo "    Neo4j Browser:  http://localhost:7474"
echo "    n8n:            http://localhost:5679"
echo "    IntelOwl:       http://localhost:8002"
echo "    Kafka UI:       http://localhost:8080"
echo ""
echo "  Datos críticos restaurados:"
echo "    Neo4j    → grafo CTI (dump lógico + volumen binario)"
echo "    n8n      → workflows y credenciales cifradas"
echo "    IntelOwl → DB PostgreSQL + playbooks/shared files"
echo ""
