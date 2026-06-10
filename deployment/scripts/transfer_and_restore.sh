#!/usr/bin/env bash
# transfer_and_restore.sh — Transfiere el backup por SCP y monta Skyfall-CTI en otro equipo.
#
# Uso (desde este portátil):
#   bash deployment/scripts/transfer_and_restore.sh \
#       --backup-dir Skyfall-backups \
#       --remote-user solana \
#       --remote-host 10.120.245.5
#
# El script:
#   1. Envía el backup y el .env actual al equipo remoto por SCP
#   2. Conecta por SSH y ejecuta allí: git clone + init_new_server.sh + docker compose up -d

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
DEPLOYMENT_DIR="$REPO_ROOT/deployment"

REMOTE_USER=""
REMOTE_HOST=""
REMOTE_DEST="~/skyfall-restore"
LATEST_BACKUP="$(ls -dt "$REPO_ROOT/migration_backups"/2* 2>/dev/null | head -1)"
BACKUP_DIR="${LATEST_BACKUP:-$REPO_ROOT/Skyfall-backups}"
REPO_URL="https://github.com/Csolanascript/Skyfall-CTI.git"
REPO_DEST_REMOTE="~/Documents/GitHub/Skyfall-CTI"
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-deployment}"
SSH_KEY=""
SKIP_TRANSFER="false"
SKIP_REMOTE="false"

usage() {
  cat <<EOF
Uso:
  $(basename "$0") --remote-user USUARIO --remote-host IP [opciones]

Opciones obligatorias:
  --remote-user    Usuario SSH del equipo destino
  --remote-host    IP o hostname del equipo destino

Opciones adicionales:
  --backup-dir     Carpeta de backup local. Default: ${BACKUP_DIR}
  --remote-dest    Ruta destino en el equipo remoto. Default: ${REMOTE_DEST}
  --repo-dest      Ruta donde clonar el repo en remoto. Default: ${REPO_DEST_REMOTE}
  --ssh-key        Ruta a clave SSH privada (opcional, si no usa la por defecto)
  --project        Nombre de proyecto Compose. Default: ${PROJECT_NAME}
  --skip-transfer  Omitir SCP (el backup ya está en el remoto)
  --skip-remote    Solo hacer SCP, no ejecutar nada en remoto
  -h, --help       Mostrar ayuda

Ejemplo:
  bash deployment/scripts/$(basename "$0") \\
      --remote-user solana \\
      --remote-host 10.120.245.5 \\
      --backup-dir Skyfall-backups
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --remote-user)   REMOTE_USER="$2";    shift 2 ;;
    --remote-host)   REMOTE_HOST="$2";    shift 2 ;;
    --backup-dir)    BACKUP_DIR="$2";     shift 2 ;;
    --remote-dest)   REMOTE_DEST="$2";    shift 2 ;;
    --repo-dest)     REPO_DEST_REMOTE="$2"; shift 2 ;;
    --ssh-key)       SSH_KEY="$2";        shift 2 ;;
    --project)       PROJECT_NAME="$2";   shift 2 ;;
    --skip-transfer) SKIP_TRANSFER="true"; shift ;;
    --skip-remote)   SKIP_REMOTE="true";   shift ;;
    -h|--help)       usage; exit 0 ;;
    *) echo "[ERROR] Opción no reconocida: $1" >&2; usage; exit 1 ;;
  esac
done

# ── Validaciones ──────────────────────────────────────────────────────────────

if [[ -z "$REMOTE_USER" || -z "$REMOTE_HOST" ]]; then
  echo "[ERROR] --remote-user y --remote-host son obligatorios" >&2
  usage
  exit 1
fi

if [[ ! -d "$BACKUP_DIR" ]]; then
  echo "[ERROR] Directorio de backup no encontrado: $BACKUP_DIR" >&2
  echo "  Genera uno primero con: bash deployment/scripts/backup_volumes.sh" >&2
  exit 1
fi

if [[ ! -f "$DEPLOYMENT_DIR/.env" ]]; then
  echo "[ERROR] No existe deployment/.env" >&2
  exit 1
fi

SSH_OPTS=(-o StrictHostKeyChecking=accept-new -o ConnectTimeout=10)
if [[ -n "$SSH_KEY" ]]; then
  SSH_OPTS+=(-i "$SSH_KEY")
fi
SCP_OPTS=("${SSH_OPTS[@]}")

echo "============================================================"
echo "  Skyfall-CTI — Transferencia y restauración remota"
echo "============================================================"
echo "  Origen backup : $BACKUP_DIR"
echo "  Destino       : ${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_DEST}"
echo "  Repositorio   : $REPO_URL → ${REPO_DEST_REMOTE}"
echo "  Proyecto      : $PROJECT_NAME"
echo "============================================================"
echo ""

# ── Paso 1: Transferir backup y .env por SCP ─────────────────────────────────

if [[ "$SKIP_TRANSFER" == "false" ]]; then
  echo "[INFO] Comprobando conectividad SSH con ${REMOTE_HOST}..."
  if ! ssh "${SSH_OPTS[@]}" "${REMOTE_USER}@${REMOTE_HOST}" "echo ok" >/dev/null 2>&1; then
    echo "[ERROR] No se puede conectar a ${REMOTE_USER}@${REMOTE_HOST}" >&2
    echo "  Comprueba que el equipo está encendido y SSH activo." >&2
    exit 1
  fi
  echo "[OK] SSH conectado."

  echo ""
  echo "[INFO] Creando directorio destino en remoto..."
  ssh "${SSH_OPTS[@]}" "${REMOTE_USER}@${REMOTE_HOST}" "mkdir -p ${REMOTE_DEST}"

  BACKUP_SIZE="$(du -sh "$BACKUP_DIR" | cut -f1)"
  echo "[INFO] Transfiriendo backup (${BACKUP_SIZE}) — puede tardar varios minutos..."
  scp "${SCP_OPTS[@]}" -r "$BACKUP_DIR/." "${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_DEST}/"

  echo "[INFO] Transfiriendo .env actual (deployment/.env)..."
  scp "${SCP_OPTS[@]}" "$DEPLOYMENT_DIR/.env" "${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_DEST}/.env-actual"

  echo "[OK] Transferencia completada."
else
  echo "[INFO] --skip-transfer: omitiendo SCP."
fi

# ── Paso 2: Setup remoto por SSH ──────────────────────────────────────────────

if [[ "$SKIP_REMOTE" == "true" ]]; then
  echo ""
  echo "[INFO] --skip-remote: omitiendo setup remoto."
  echo ""
  echo "  Conéctate manualmente y ejecuta en ${REMOTE_HOST}:"
  echo ""
  echo "    ssh ${REMOTE_USER}@${REMOTE_HOST}"
  echo "    git clone $REPO_URL ${REPO_DEST_REMOTE}"
  echo "    cp ${REMOTE_DEST}/.env-actual ${REPO_DEST_REMOTE}/deployment/.env"
  echo "    bash ${REPO_DEST_REMOTE}/deployment/scripts/init_new_server.sh \\"
  echo "        --backup-dir ${REMOTE_DEST} --project ${PROJECT_NAME}"
  echo "    cd ${REPO_DEST_REMOTE}/deployment && docker compose up -d"
  exit 0
fi

echo ""
echo "[INFO] Ejecutando setup en ${REMOTE_HOST}..."
ssh "${SSH_OPTS[@]}" "${REMOTE_USER}@${REMOTE_HOST}" bash -s \
    "$REPO_URL" "$REPO_DEST_REMOTE" "$REMOTE_DEST" "$PROJECT_NAME" \
    <<'REMOTE_SCRIPT'
set -euo pipefail
REPO_URL="$1"
REPO_DEST="$2"
BACKUP_DIR="$3"
PROJECT_NAME="$4"

echo ""
echo "──────────────────────────────────────────────"
echo "  [REMOTO] Comprobando dependencias"
echo "──────────────────────────────────────────────"

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] Docker no está instalado en el equipo remoto." >&2
  echo "  Mac:   instala Docker Desktop desde https://www.docker.com/products/docker-desktop/" >&2
  echo "  Linux: sudo apt install -y docker.io docker-compose-plugin" >&2
  exit 1
fi
echo "[OK] Docker: $(docker --version)"

if ! command -v git >/dev/null 2>&1; then
  echo "[ERROR] git no está instalado." >&2
  exit 1
fi
echo "[OK] git: $(git --version)"

echo ""
echo "──────────────────────────────────────────────"
echo "  [REMOTO] Clonando repositorio"
echo "──────────────────────────────────────────────"

REPO_PARENT="$(dirname "$REPO_DEST")"
mkdir -p "$REPO_PARENT"

if [[ -d "$REPO_DEST/.git" ]]; then
  echo "[INFO] Repositorio ya existe, haciendo git pull..."
  git -C "$REPO_DEST" pull --ff-only
else
  echo "[INFO] Clonando $REPO_URL → $REPO_DEST"
  git clone "$REPO_URL" "$REPO_DEST"
fi

echo ""
echo "──────────────────────────────────────────────"
echo "  [REMOTO] Copiando .env"
echo "──────────────────────────────────────────────"
cp "$BACKUP_DIR/.env-actual" "$REPO_DEST/deployment/.env"
echo "[OK] .env copiado a $REPO_DEST/deployment/.env"

echo ""
echo "──────────────────────────────────────────────"
echo "  [REMOTO] Restaurando volúmenes Docker"
echo "──────────────────────────────────────────────"
COMPOSE_PROJECT_NAME="$PROJECT_NAME" \
  bash "$REPO_DEST/deployment/scripts/init_new_server.sh" \
    --backup-dir "$BACKUP_DIR" \
    --project "$PROJECT_NAME"

echo ""
echo "──────────────────────────────────────────────"
echo "  [REMOTO] Levantando stack"
echo "──────────────────────────────────────────────"
cd "$REPO_DEST/deployment"
docker compose up -d

echo ""
echo "============================================================"
echo "  [REMOTO] Setup completado"
echo "============================================================"
echo ""
echo "  UI principal  : http://$(hostname -I | awk '{print $1}')"
echo "  Neo4j Browser : http://$(hostname -I | awk '{print $1}'):7474"
echo "  n8n           : http://$(hostname -I | awk '{print $1}'):5679"
echo "  IntelOwl      : http://$(hostname -I | awk '{print $1}'):8002"
echo "  Kafka UI      : http://$(hostname -I | awk '{print $1}'):8080"
echo ""
REMOTE_SCRIPT

echo ""
echo "============================================================"
echo "  [OK] Todo listo en ${REMOTE_HOST}"
echo "============================================================"
echo ""
echo "  Accede a la UI en: http://${REMOTE_HOST}"
echo ""
