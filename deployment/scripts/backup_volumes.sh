#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
DEPLOYMENT_DIR="$REPO_ROOT/deployment"

PROJECT_NAME="${COMPOSE_PROJECT_NAME:-unizar}"
NEO4J_CONTAINER="${NEO4J_CONTAINER:-deployment-neo4j-1}"
NEO4J_IMAGE="${NEO4J_IMAGE:-neo4j:enterprise}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_DIR_DEFAULT="$REPO_ROOT/migration_backups/$TIMESTAMP"
BACKUP_DIR="$BACKUP_DIR_DEFAULT"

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
  $(basename "$0") [--project NOMBRE] [--backup-dir RUTA]

Opciones:
  --project      Nombre del proyecto Compose (prefijo de volúmenes). Default: ${PROJECT_NAME}
  --backup-dir   Directorio de salida de backup. Default: ${BACKUP_DIR_DEFAULT}
  -h, --help     Mostrar ayuda

Ejemplo:
  COMPOSE_PROJECT_NAME=unizar $(basename "$0") --backup-dir "$REPO_ROOT/migration_backups/unizar_linux"
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      PROJECT_NAME="$2"
      shift 2
      ;;
    --backup-dir)
      BACKUP_DIR="$2"
      shift 2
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

mkdir -p "$BACKUP_DIR/volumes" "$BACKUP_DIR/neo4j" "$BACKUP_DIR/meta"
chmod 777 "$BACKUP_DIR/neo4j" "$BACKUP_DIR/volumes" || true

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] docker no está disponible en PATH" >&2
  exit 1
fi

echo "[INFO] Proyecto Compose: $PROJECT_NAME"
echo "[INFO] Backup dir: $BACKUP_DIR"
echo "[INFO] Contexto Docker: $(docker context show)"

NEO4J_ADMIN_RESOLVE='if command -v neo4j-admin >/dev/null 2>&1; then command -v neo4j-admin; elif [ -x /var/lib/neo4j/bin/neo4j-admin ]; then echo /var/lib/neo4j/bin/neo4j-admin; elif [ -x /opt/neo4j/bin/neo4j-admin ]; then echo /opt/neo4j/bin/neo4j-admin; else exit 127; fi'

if [[ -f "$DEPLOYMENT_DIR/docker-compose.yml" ]]; then
  cp "$DEPLOYMENT_DIR/docker-compose.yml" "$BACKUP_DIR/meta/docker-compose.yml"
fi
if [[ -f "$DEPLOYMENT_DIR/.env" ]]; then
  cp "$DEPLOYMENT_DIR/.env" "$BACKUP_DIR/meta/.env"
fi

# 1) Dump lógico de Neo4j (prioritario)
NEO4J_DUMP_PATH="$BACKUP_DIR/neo4j/neo4j.dump"
echo "[INFO] Generando dump lógico de Neo4j..."
if docker ps --format '{{.Names}}' | grep -qx "$NEO4J_CONTAINER"; then
  docker exec "$NEO4J_CONTAINER" bash -lc "set -e; NEO4J_ADMIN=\$($NEO4J_ADMIN_RESOLVE); \"\$NEO4J_ADMIN\" database dump neo4j --to-path=/tmp --overwrite-destination=true"
  docker cp "$NEO4J_CONTAINER:/tmp/neo4j.dump" "$NEO4J_DUMP_PATH"
  docker exec "$NEO4J_CONTAINER" rm -f /tmp/neo4j.dump || true
else
  echo "[WARN] Contenedor Neo4j no está corriendo (${NEO4J_CONTAINER}). Intentando dump con volumen..."
  docker run --rm \
    --user 0:0 \
    -v "${PROJECT_NAME}_neo4j_data:/data" \
    -v "$BACKUP_DIR/neo4j:/backup" \
    "$NEO4J_IMAGE" \
    bash -lc "set -e; NEO4J_ADMIN=\$($NEO4J_ADMIN_RESOLVE); \"\$NEO4J_ADMIN\" database dump neo4j --to-path=/backup --overwrite-destination=true"
fi

# 2) Backup tar de todos los volúmenes
echo "[INFO] Empaquetando volúmenes..."
for short_name in "${VOLUMES[@]}"; do
  full_name="${PROJECT_NAME}_${short_name}"
  if ! docker volume inspect "$full_name" >/dev/null 2>&1; then
    echo "[WARN] Volumen no existe, se omite: $full_name"
    continue
  fi

  out_file="$BACKUP_DIR/volumes/${full_name}.tgz"
  echo "  - $full_name -> $(basename "$out_file")"

  docker run --rm \
    -v "$full_name:/from:ro" \
    -v "$BACKUP_DIR/volumes:/to" \
    alpine:3.20 \
    sh -c "cd /from && tar czf /to/${full_name}.tgz ."
done

cat > "$BACKUP_DIR/meta/backup_manifest.txt" <<EOF
created_at=$(date -Iseconds)
docker_context=$(docker context show)
project_name=${PROJECT_NAME}
neo4j_container=${NEO4J_CONTAINER}
neo4j_image=${NEO4J_IMAGE}
backup_dir=${BACKUP_DIR}
volumes=${VOLUMES[*]}
EOF

# 3) Checksums de integridad (todos los archivos del backup)
echo "[INFO] Calculando checksums SHA256..."
(
  cd "$BACKUP_DIR"
  find volumes neo4j meta -type f | sort | xargs sha256sum > SHA256SUMS.txt
)

echo "[OK] Backup completado en: $BACKUP_DIR"
echo "[OK] Incluye dump lógico Neo4j: $NEO4J_DUMP_PATH"
echo "[OK] Checksums: $BACKUP_DIR/SHA256SUMS.txt"
