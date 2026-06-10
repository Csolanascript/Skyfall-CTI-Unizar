# 01 — Arranque, parada y reinicio

> Regla de oro: **el código viaja por `git`; los datos viven en volúmenes Docker
> externos** (`deployment_neo4j_data`, `deployment_intelowl_pg_data`, …). Mientras
> no borres esos volúmenes, puedes parar y reiniciar las veces que quieras sin
> perder nada.

Todos los comandos se ejecutan desde la raíz del repo. Se asume el alias:

```bash
alias dc='docker compose -f deployment/docker-compose.yml'
```

---

## 1. Arranque desde cero (servidor nuevo / primer despliegue)

Usa el script automático, que crea los volúmenes, construye imágenes, arranca
todo y configura la API key de IntelOwl:

```bash
./setup.sh
```

Detalle completo en [`../SETUP.md`](../SETUP.md). Si vienes de una migración con
backup, sigue [`../deployment/MIGRATION.md`](../deployment/MIGRATION.md).

---

## 2. Arranque normal (el día a día)

Si la plataforma ya estuvo desplegada en esta máquina (los volúmenes ya existen):

```bash
dc up -d            # levanta todos los servicios en segundo plano
dc ps               # comprueba que todo está "running"/"healthy"
```

El orden de arranque lo gestiona Docker mediante `depends_on` y healthchecks.
**IntelOwl tarda** (migraciones de Postgres en el primer arranque): hasta 2–3 min
hasta quedar `healthy`. El resto de servicios que dependen de él esperarán.

---

## 3. Parar la plataforma

```bash
dc down             # para y elimina los contenedores — LOS DATOS SE CONSERVAN
```

`down` borra los contenedores y la red, pero **no** los volúmenes externos.
Al volver a hacer `dc up -d` recuperas el estado anterior.

> ⛔ **NUNCA uses `dc down -v` salvo que quieras destruir TODO** (grafo Neo4j,
> jobs de IntelOwl, workflows de n8n, etc.). La `-v` borra volúmenes. Como los
> volúmenes están declarados `external`, en la práctica Compose no los borrará
> automáticamente, pero no te fíes: para reseteo total ver sección 7.

---

## 4. Reiniciar un único servicio

```bash
dc restart skyfall-api          # reinicio rápido (mismo contenedor/imagen)
```

Si cambiaste **variables de entorno** en el `.env`, `restart` NO basta: hay que
recrear el contenedor para que relea el `.env`:

```bash
dc up -d --no-deps --force-recreate skyfall-api
```

Si cambiaste **código** de un servicio propio (carpeta en `services/`), hay que
reconstruir la imagen:

```bash
dc build skyfall-api
dc up -d --no-deps skyfall-api
```

---

## 5. Reinicio completo limpio (sin borrar datos)

Útil cuando algo quedó en estado raro y quieres empezar de cero los procesos
pero conservar el grafo, IntelOwl, n8n, etc.:

```bash
dc down
dc up -d
```

Para forzar recreación de todos los contenedores releyendo el `.env`:

```bash
dc up -d --force-recreate
```

---

## 6. Tras cambiar el `.env`

El `.env` está en `deployment/.env`. Cuando edites una variable, recrea **solo
los servicios que la consumen**. Ejemplos frecuentes:

| Variable que cambiaste | Recrear estos servicios |
|---|---|
| `INTELOWL_API_KEY` | `intelowl-client dumps-crawler n8n skyfall-api` |
| `NEO4J_PASSWORD` / `NEO4J_AUTH` | `neo4j skyfall-api consumer-neo4j mcp-neo4j-bridge telegram-crawler rag-service` |
| `BIFROST_API_KEY` / `LLM_*` | `skyfall-api` (y revectorizar, ver doc 03) |
| `MCP_*_TOKEN` | `mcp-gateway` |

```bash
dc up -d --no-deps --force-recreate intelowl-client dumps-crawler n8n skyfall-api
```

> Cambiar `N8N_ENCRYPTION_KEY` **invalida todas las credenciales guardadas en
> n8n** y cambiar el modelo de embeddings **invalida los vectores** del grafo.
> Ver doc 03 y 05.

---

## 7. Reseteo total (destruye datos) — solo si sabes lo que haces

```bash
dc down
docker volume rm deployment_neo4j_data deployment_intelowl_pg_data \
  deployment_n8n_data deployment_kafka_data deployment_kevin_mongo_data \
  deployment_mitre_staging deployment_telegram_sessions \
  deployment_intelowl_shared_files deployment_intelowl_static_content \
  deployment_intelowl_generic_logs deployment_feeds2stix_repo_cache \
  deployment_feeds2stix_outputs
./setup.sh
```

Antes de hacer esto, **haz un backup**:

```bash
COMPOSE_PROJECT_NAME=deployment bash deployment/scripts/backup_volumes.sh \
  --backup-dir /opt/skyfall-backup/$(date +%Y%m%d_%H%M%S)
```

---

## 8. Comprobación rápida post-arranque

```bash
dc ps                                   # todo "running"; IntelOwl "healthy"
curl -s http://localhost/api/health || curl -s http://localhost:8005/health
```

- UI carga en http://localhost
- Neo4j responde: en el Browser ejecuta `MATCH (n) RETURN count(n)`
- IntelOwl: http://localhost:8002 con `admin/admin`

Si algo falla, ve a [05 — Problemas comunes y debug](05-problemas-comunes-debug.md).
