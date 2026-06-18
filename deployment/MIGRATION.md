# Skyfall-CTI — Guía de Migración a Nuevo Servidor

Todo lo que **no se transfiere con `git pull`**: volúmenes Docker, credenciales y secretos.

---

## Qué contiene cada servicio crítico

| Servicio | Volumen(es) en backup | Qué contiene |
|---|---|---|
| **Neo4j** | `neo4j/neo4j.dump` + `deployment_neo4j_data.tgz` | Grafo CTI completo (IOCs, STIX, relaciones) |
| **n8n** | `deployment_n8n_data.tgz` | Workflows, credenciales cifradas, ejecuciones |
| **IntelOwl DB** | `deployment_intelowl_pg_data.tgz` | PostgreSQL: jobs, reportes, análisis históricos |
| **IntelOwl config** | `deployment_intelowl_shared_files.tgz` | Playbooks personalizados, archivos de configuración |
| IntelOwl static | `deployment_intelowl_static_content.tgz` | Assets web (opcional, se regenera) |
| IntelOwl logs | `deployment_intelowl_generic_logs.tgz` | Logs históricos (opcional) |
| Kafka | `deployment_kafka_data.tgz` | Mensajes en tránsito (generalmente prescindible) |
| MITRE staging | `deployment_mitre_staging.tgz` | Cache ATT&CK local (se repoblará automáticamente) |
| KEVin MongoDB | `deployment_kevin_mongo_data.tgz` | Base de datos CISA KEV + NVD |
| Telegram sessions | `deployment_telegram_sessions.tgz` | Sesiones de Telegram (requiere re-autenticación si cambia IP) |
| feeds2stix | `deployment_feeds2stix_repo_cache.tgz` + `deployment_feeds2stix_outputs.tgz` | Cache de repositorio y bundles STIX generados |

---

## Paso 1 — Generar backup fresco (servidor origen)

Ejecutar en el servidor actual **con el stack en ejecución**:

```bash
cd /ruta/al/repo/Skyfall-CTI

COMPOSE_PROJECT_NAME=unizar bash deployment/scripts/backup_volumes.sh \
  --backup-dir /opt/skyfall-backup/$(date +%Y%m%d_%H%M%S)
```

El script:
1. Genera un dump lógico de Neo4j (`neo4j-admin database dump`)
2. Empaqueta todos los volúmenes en `.tgz`
3. Calcula SHA256 de todos los archivos para verificación de integridad

---

## Paso 2 — Transferir al nuevo servidor

```bash
# Desde el servidor origen:
rsync -avz --progress /opt/skyfall-backup/20260511_XXXXXX/ \
  usuario@nuevo-servidor:/opt/skyfall-backup/

# También el .env (NUNCA va en git):
scp deployment/.env usuario@nuevo-servidor:/opt/skyfall-backup/env.bak
```

---

## Paso 3 — Preparar el nuevo servidor

```bash
# Clonar el repositorio
git clone <repo-url> /opt/Skyfall-CTI
cd /opt/Skyfall-CTI

# Crear el .env con los valores reales
cp deployment/.env.example deployment/.env
# Editar con los valores del env.bak transferido
```

### Variables críticas en `.env`

| Variable | Por qué es crítica |
|---|---|
| `N8N_ENCRYPTION_KEY` | **Debe ser idéntica** al origen. Si cambia, n8n no puede descifrar ninguna credencial guardada |
| `NEO4J_AUTH` / `NEO4J_PASSWORD` | Credenciales del grafo |
| `INTELOWL_DJANGO_SECRET` | Clave de sesiones Django de IntelOwl |
| `INTELOWL_DB_PASSWORD` | Contraseña PostgreSQL de IntelOwl |
| `GROK_API_KEY` / `GITHUB_TOKEN` / `OTX_API_KEY` | APIs externas (deben copiarse del origen) |

---

## Paso 4 — Restaurar datos y arrancar

```bash
# Opción A: script automático (recomendado)
bash deployment/scripts/init_new_server.sh \
  --backup-dir /opt/skyfall-backup/20260511_XXXXXX

# Opción B: restauración manual
COMPOSE_PROJECT_NAME=unizar bash deployment/scripts/restore_volumes.sh \
  --backup-dir /opt/skyfall-backup/20260511_XXXXXX \
  --project unizar

# Levantar el stack
docker compose -f deployment/docker-compose.yml up -d
```

El restore script verifica automáticamente los checksums SHA256 antes de restaurar.

---

## Paso 5 — Verificar el despliegue

| Servicio | URL | Check |
|---|---|---|
| UI principal | `http://localhost:3000` | Dashboard carga sin errores |
| Neo4j Browser | `http://localhost:7474` | `MATCH (n) RETURN count(n)` devuelve nodos |
| n8n | `http://localhost:5679` | Workflows visibles y credenciales activas |
| IntelOwl | `http://localhost:8002` | Playbooks disponibles en `/api/playbook/` |
| Kafka UI | `http://localhost:8080` | Topics existentes visibles |
| KEVin API | `http://localhost:8001` | `GET /api/v1/kev` responde |

### Verificar Neo4j específicamente

```cypher
-- En Neo4j Browser (http://localhost:7474):
MATCH (n) RETURN labels(n), count(n) ORDER BY count(n) DESC LIMIT 20
```

---

## Paso 6 — Rotar credenciales DENTRO de los servicios (post-restore)

> **Importante:** la mayoría de credenciales viven *dentro* de los volúmenes,
> no en el `.env`. Cambiar el `.env` antes de restaurar **no las rota**: tras
> el restore siguen activas las del despliegue origen. Hay que rotarlas dentro
> de cada servicio y *después* actualizar el `.env` con los valores nuevos.

| Servicio | Dónde vive la credencial | Cómo rotarla |
|---|---|---|
| **Neo4j** | Datastore (`unizar_neo4j_data`) | `docker exec -it deployment-neo4j-1 cypher-shell -u neo4j -p '<password-antigua>'` y ejecutar `ALTER CURRENT USER SET PASSWORD FROM '<antigua>' TO '<nueva>';` → actualizar `NEO4J_PASSWORD` y `NEO4J_AUTH` en `.env` |
| **IntelOwl API key** | Postgres (`unizar_intelowl_pg_data`) | Django admin (`http://localhost:8002/admin/durin/authtoken/`): borrar el token antiguo, crear uno nuevo → copiar a `INTELOWL_API_KEY` en `.env` y re-guardar en las credenciales de n8n que lo usen |
| **IntelOwl DB** | Volumen de Postgres | `docker exec -it <intelowl-db> psql -U intelowl -d intel_owl_db -c "ALTER USER intelowl WITH PASSWORD '<nueva>';"` → actualizar `INTELOWL_DB_PASSWORD` en `.env` y reiniciar los contenedores de IntelOwl |
| **n8n usuario/login** | Volumen (`unizar_n8n_data`) | `N8N_DEFAULT_USER_*` solo aplica en el primer arranque; cambiar email/password desde la UI de n8n (Settings → Personal) |
| **Credenciales de workflows n8n** | Cifradas en el volumen | Revisar cada credencial guardada en n8n y sustituir los secretos del origen (API key IntelOwl, tokens, etc.) |
| **Superusuario IntelOwl** | Postgres | En modo DEBUG se crea `admin/admin`; cambiar la password desde Django admin o desactivar `DEBUG`/`DJANGO_TEST_SERVER` |

Las claves de **proveedores externos** (GitHub, xAI/Grok, NVD, OTX, Telegram,
Elastic) no se rotan generando un valor aleatorio: hay que **emitir claves
nuevas en cada proveedor** con la cuenta de la nueva organización y revocar
las antiguas.

---

## Notas de seguridad

- El directorio de backup **no debe subirse a git** (ya está en `.gitignore`)
- Eliminar el backup del servidor origen una vez verificada la migración
- En el nuevo servidor, restringir permisos: `chmod 600 deployment/.env`
- Si el nuevo servidor tiene IP diferente, las sesiones de Telegram requerirán re-autenticación manual
- Revisar que los puertos expuestos (3000, 7474, 7687, 5679, 8002, 8080) estén protegidos por firewall

---

## Referencia rápida de scripts

| Script | Uso |
|---|---|
| `deployment/scripts/backup_volumes.sh` | Generar backup completo (origen) |
| `deployment/scripts/restore_volumes.sh` | Restaurar volúmenes (destino) |
| `deployment/scripts/init_new_server.sh` | Setup completo en servidor nuevo (destino) |
