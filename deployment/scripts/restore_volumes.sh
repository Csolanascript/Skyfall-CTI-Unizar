#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

PROJECT_NAME="${COMPOSE_PROJECT_NAME:-unizar}"
NEO4J_CONTAINER="${NEO4J_CONTAINER:-deployment-neo4j-1}"
NEO4J_IMAGE="${NEO4J_IMAGE:-neo4j:enterprise}"
BACKUP_DIR=""
LOAD_NEO4J_DUMP="true"

VOLUMES=(
  neo4j_data
  n8n_data
  telegram_sessions
  intelowl_pg_data
  intelowl_generic_logs
  intelowl_static_content
  intelowl_shared_files
  kevin_mongo_data
  mitre_staging
  kafka_data
  feeds2stix_repo_cache
  feeds2stix_outputs
)

usage() {
  cat <<EOF
Uso:
  $(basename "$0") --backup-dir RUTA [--project NOMBRE] [--skip-neo4j-load]

Opciones:
  --backup-dir       Carpeta de backup generada por backup_volumes.sh (obligatorio)
  --project          Nombre del proyecto Compose (prefijo de volúmenes). Default: ${PROJECT_NAME}
  --skip-neo4j-load  No ejecutar neo4j-admin load (solo restaura tar del volumen)
  -h, --help         Mostrar ayuda

Ejemplo (OrbStack en Mac):
  docker context use orbstack
  COMPOSE_PROJECT_NAME=unizar $(basename "$0") --backup-dir "$REPO_ROOT/migration_backups/20260414_120000"
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --backup-dir)
      BACKUP_DIR="$2"
      shift 2
      ;;
    --project)
      PROJECT_NAME="$2"
      shift 2
      ;;
    --skip-neo4j-load)
      LOAD_NEO4J_DUMP="false"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Opción no reconocida: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ -z "$BACKUP_DIR" ]]; then
  echo "[ERROR] --backup-dir es obligatorio" >&2
  usage
  exit 1
fi

if [[ ! -d "$BACKUP_DIR/volumes" ]]; then
  echo "[ERROR] No existe $BACKUP_DIR/volumes" >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] docker no está disponible en PATH" >&2
  exit 1
fi

if docker ps --format '{{.Names}}' | grep -qx "$NEO4J_CONTAINER"; then
  echo "[ERROR] Neo4j (${NEO4J_CONTAINER}) está en ejecución. Para restaurar, para el stack primero." >&2
  echo "        Ejemplo: docker compose -f deployment/docker-compose.yml down" >&2
  exit 1
fi

echo "[INFO] Proyecto Compose: $PROJECT_NAME"
echo "[INFO] Backup dir: $BACKUP_DIR"
echo "[INFO] Contexto Docker: $(docker context show)"

# 0) Verificar integridad SHA256 si existe el fichero
if [[ -f "$BACKUP_DIR/SHA256SUMS.txt" ]]; then
  echo "[INFO] Verificando integridad SHA256..."
  (cd "$BACKUP_DIR" && sha256sum -c SHA256SUMS.txt --quiet) || {
    echo "[ERROR] Verificación SHA256 fallida. El backup puede estar corrupto." >&2
    exit 1
  }
  echo "[OK] Integridad verificada."
else
  echo "[WARN] No existe SHA256SUMS.txt — backup generado sin checksums, se omite verificación."
fi

NEO4J_ADMIN_RESOLVE='if command -v neo4j-admin >/dev/null 2>&1; then command -v neo4j-admin; elif [ -x /var/lib/neo4j/bin/neo4j-admin ]; then echo /var/lib/neo4j/bin/neo4j-admin; elif [ -x /opt/neo4j/bin/neo4j-admin ]; then echo /opt/neo4j/bin/neo4j-admin; else exit 127; fi'

# 1) Restaurar tar de volúmenes
echo "[INFO] Restaurando volúmenes..."
for short_name in "${VOLUMES[@]}"; do
  full_name="${PROJECT_NAME}_${short_name}"
  archive="$BACKUP_DIR/volumes/${full_name}.tgz"

  if [[ ! -f "$archive" ]]; then
    echo "[WARN] No existe backup para $full_name, se omite"
    continue
  fi

  echo "  - $full_name <- $(basename "$archive")"
  docker volume create "$full_name" >/dev/null

  docker run --rm \
    -v "$full_name:/to" \
    alpine:3.20 \
    sh -c 'rm -rf /to/* /to/.[!.]* /to/..?* 2>/dev/null || true'

  docker run --rm \
    -v "$full_name:/to" \
    -v "$BACKUP_DIR/volumes:/from:ro" \
    alpine:3.20 \
    sh -c "cd /to && tar xzf /from/${full_name}.tgz"
done

# 2) Restauración lógica Neo4j (recomendada para migración cross-platform)
if [[ "$LOAD_NEO4J_DUMP" == "true" ]]; then
  dump_file="$BACKUP_DIR/neo4j/neo4j.dump"
  if [[ -f "$dump_file" ]]; then
    echo "[INFO] Aplicando neo4j-admin load desde dump lógico..."
    docker run --rm \
      -v "${PROJECT_NAME}_neo4j_data:/data" \
      -v "$BACKUP_DIR/neo4j:/backup:ro" \
      "$NEO4J_IMAGE" \
      bash -lc "set -e; NEO4J_ADMIN=\$($NEO4J_ADMIN_RESOLVE); \"\$NEO4J_ADMIN\" database load neo4j --from-path=/backup --overwrite-destination=true"
  else
    echo "[WARN] No se encontró dump lógico en $dump_file. Se mantiene solo restauración por tar."
  fi
fi

echo "[OK] Restauración completada para proyecto: $PROJECT_NAME"
echo "[OK] Ya puedes levantar servicios: docker compose -f deployment/docker-compose.yml up -d"
