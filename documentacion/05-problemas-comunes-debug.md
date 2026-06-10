# 05 — Problemas comunes y debug

Guía de diagnóstico. Alias asumido:
`alias dc='docker compose -f deployment/docker-compose.yml'`.

---

## Metodología general de debug

Ante cualquier fallo, en este orden:

```bash
dc ps                        # 1) ¿qué contenedor está caído / unhealthy / restarting?
dc logs --tail=100 <servicio>   # 2) lee sus últimos logs
dc logs -f <servicio>        # 3) sigue en vivo mientras reproduces el fallo
docker stats --no-stream     # 4) ¿algún contenedor consumiendo toda la RAM/CPU?
```

Para entrar a un contenedor a inspeccionar:

```bash
docker exec -ti <contenedor> sh    # o bash
```

Reinicio quirúrgico de un servicio (sin tocar el resto):

```bash
dc up -d --no-deps --force-recreate <servicio>
```

---

## Problemas de arranque / infraestructura

### `volume ... declared as external, but could not be found`
Los volúmenes externos no existen aún.
→ Ejecuta `./setup.sh` (los crea), o créalos a mano:
`docker volume create deployment_neo4j_data` (y el resto, ver `setup.sh`).

### Un contenedor en bucle `Restarting`
```bash
dc logs --tail=80 <servicio>
```
Causas típicas: dependencia no `healthy` aún, variable de `.env` ausente, o
puerto ocupado en el host.

### Puerto ocupado (`address already in use`)
Algo ya escucha en `:80`, `:7474`, `:8002`, etc.
```bash
lsof -i :80          # identifica el proceso
```
Mata el proceso conflictivo o cambia el mapeo de puertos en el compose.

---

## IntelOwl

### Tarda muchísimo en arrancar
Normal en el primer arranque (migraciones de Postgres). Hasta 2–3 min hasta
quedar `healthy`. El healthcheck tiene `start_period: 300s`.
```bash
dc logs -f intelowl
```

### `INTELOWL_API_KEY no configurada` / errores 401 al enriquecer
La key está vacía o desincronizada.
→ Rota/regenera y propaga siguiendo [04 — IntelOwl y API keys](04-intelowl-api-keys.md).
Atajo:
```bash
docker exec intelowl python3 manage.py drf_create_token admin
# pega el resultado en INTELOWL_API_KEY del .env y luego:
dc up -d --no-deps --force-recreate intelowl-client dumps-crawler n8n skyfall-api
```

### Los análisis se quedan "pending" y no terminan
Suele ser el worker de Celery caído o sin broker.
```bash
dc ps intelowl-celery-worker intelowl-redis
dc logs --tail=80 intelowl-celery-worker
dc restart intelowl-celery-worker intelowl-celery-beat
```

### No puedo entrar a la UI de IntelOwl
Usa `admin` / `admin`. Si no existe el usuario:
```bash
docker exec -ti intelowl python3 manage.py createsuperuser
```

---

## Neo4j / grafo

### La UI/API no devuelve datos
Comprueba que hay nodos:
```cypher
-- Neo4j Browser → http://localhost/neo4j-browser/
MATCH (n) RETURN labels(n), count(n) ORDER BY count(n) DESC LIMIT 20
```
Si está vacío, no se ha ingerido nada → ver [03 — activación](03-servicios-y-activacion.md)
(p. ej. `RUN_MITRE_INGESTOR=1`).

### Neo4j no conecta / autenticación falla
`NEO4J_AUTH` en `.env` debe tener formato `usuario/contraseña` y coincidir con
`NEO4J_USER` / `NEO4J_PASSWORD`. Si cambiaste la contraseña en `.env` pero el
volumen ya tenía otra, Neo4j seguirá usando la del volumen.
```bash
dc logs --tail=60 neo4j
```

### consumer-neo4j no escribe en el grafo
```bash
dc logs -f consumer-neo4j     # ¿lee de Kafka? ¿errores de conexión a Neo4j?
```
Verifica que `kafka` y `neo4j` están `running` y que hay mensajes en los topics
(Kafka UI → http://localhost:8080).

---

## Kafka

### Mensajes que no llegan al grafo
1. Kafka UI (http://localhost:8080) → revisa que el topic existe y tiene mensajes.
2. Topics esperados: `stix.cve`, `stix.osint`, `stix.telegram`, `stix.social`,
   `stix.dumps`, `stix.mitre`, `enrichment.results`, `enrichment.requests`.
3. Si un consumer va atrasado, mira su consumer group en la UI.

### Kafka no arranca (KRaft)
Requiere `KAFKA_CLUSTER_ID` en `.env` (lo genera `setup.sh`). Si lo cambias con
datos ya escritos, el volumen `deployment_kafka_data` quedará inconsistente.

---

## API / UI

### La UI carga pero falla todo lo de `/api`
nginx no llega a `skyfall-api`.
```bash
dc ps skyfall-api nginx-reverse-proxy
dc logs --tail=60 skyfall-api
curl -s http://localhost:8005/   # prueba la API directa (sin nginx)
```

### El chat / RAG no encuentra contexto
El grafo no está vectorizado o se cambió el modelo de embeddings.
→ Revectoriza (ver [03](03-servicios-y-activacion.md)):
```bash
dc --profile embed run --rm rag-service python main.py --revectorize
```

### Cambié algo del `.env` y "no se aplica"
`restart` no relee el `.env`. Usa:
```bash
dc up -d --no-deps --force-recreate <servicio>
```

### Cambié código de un servicio y no se refleja
Hay que reconstruir la imagen:
```bash
dc build <servicio> && dc up -d --no-deps <servicio>
```

---

## MCP / Bifrost

### Bifrost no conecta al MCP (401/403)
El header Bearer no coincide con `MCP_NEO4J_TOKEN` / `MCP_FETCH_TOKEN`.
```bash
dc logs --tail=60 mcp-gateway
```
Tras cambiar los tokens en `.env`: `dc up -d --no-deps --force-recreate mcp-gateway`.

---

## n8n

### Las credenciales guardadas dejaron de funcionar
Probablemente cambió `N8N_ENCRYPTION_KEY`. Esa clave descifra las credenciales;
si cambia, se pierden y hay que recrearlas en la UI de n8n. **No la cambies** en
un entorno con workflows ya configurados.

---

## Recuperación / backups

### Hacer un backup antes de tocar nada peligroso
```bash
COMPOSE_PROJECT_NAME=deployment bash deployment/scripts/backup_volumes.sh \
  --backup-dir /opt/skyfall-backup/$(date +%Y%m%d_%H%M%S)
```

### Restaurar / migrar a otro servidor
Ver [`../deployment/MIGRATION.md`](../deployment/MIGRATION.md) y los scripts de
`deployment/scripts/` (`restore_volumes.sh`, `init_new_server.sh`).

---

## Limpieza de espacio en disco

```bash
docker system df                 # cuánto ocupan imágenes/volúmenes/build cache
docker image prune               # imágenes colgadas (seguro)
docker builder prune             # cache de build (seguro)
# ⛔ NUNCA: docker volume prune  → borraría datos de la plataforma
```
