# 02 — Estructura de carpetas

Vista de alto nivel del repositorio. Solo se documenta lo relevante para operar.

```
Skyfall-CTI/
├── setup.sh                  # Instalación automática desde cero
├── SETUP.md                  # Guía de instalación inicial
├── documentacion/            # ESTA documentación interna de operación
├── deployment/               # Todo lo de despliegue (Docker, nginx, scripts)
├── services/                 # Código fuente de cada microservicio
├── memoria/                  # Memoria del TFG en LaTeX (no operativo)
├── design-system/            # Sistema de diseño (Cyber-Sentinel HUD)
├── curator+opencti/          # Integración OpenCTI / curator (opcional)
├── tests/                    # Tests
└── Skyfall-backups/ , migration_backups/   # Backups locales
```

---

## `deployment/` — el centro de operaciones

Aquí vive **todo lo que necesitas para arrancar y mantener** la plataforma.

| Archivo / carpeta | Qué es |
|---|---|
| `docker-compose.yml` | **Definición de todos los servicios.** La fuente de verdad del stack |
| `.env` | Secretos y configuración real (NO está en git) |
| `.env.example` | Plantilla del `.env` con todas las variables documentadas |
| `nginx-reverse-proxy.conf` | Proxy `:80` → enruta `/` a la UI, `/api/` a la API, `/neo4j-browser/` a Neo4j |
| `nginx-reverse-proxy-ssl.conf` / `docker-compose.ssl.yml` / `gen-ssl.sh` | Variante con HTTPS |
| `mcp-gateway.Caddyfile` | Auth Bearer del gateway MCP (puertos 9001/9002) |
| `MIGRATION.md` | Guía de migración a otro servidor (backup/restore) |
| `scripts/backup_volumes.sh` | Genera backup completo (Neo4j dump + tgz de volúmenes + SHA256) |
| `scripts/restore_volumes.sh` | Restaura volúmenes verificando checksums |
| `scripts/init_new_server.sh` | Setup completo en servidor nuevo desde un backup |
| `scripts/transfer_and_restore.sh` | Transferencia + restauración entre servidores |

---

## `services/` — microservicios

Cada subcarpeta es un servicio con su propio `Dockerfile`. Se construyen
localmente (`dc build`). Agrupados por función:

### Núcleo (interfaz + API + grafo)
| Servicio | Rol | Puerto host |
|---|---|---|
| `skyfall-ui` | Frontend Next.js | (interno, vía nginx :80) |
| `skyfall-api` | API FastAPI sobre Neo4j; chat LLM, RAG, Forge STIX | 8005 |
| `consumer-neo4j` | Consume Kafka y escribe nodos/relaciones STIX en Neo4j | — |

### Ingesta de inteligencia
| Servicio | Rol |
|---|---|
| `mitre-ingestor` | Descarga MITRE ATT&CK (Enterprise/Mobile/ICS) + OTX → Kafka |
| `dumps-crawler` | Scrapea IPs/hashes de GitHub → enriquece → Kafka |
| `telegram-crawler` | Crawler de Telegram → STIX → Neo4j directo |
| `feeds2stix-runner` | Ejecuta processors de feeds y genera bundles STIX |

### Enriquecimiento
| Servicio | Rol | Puerto host |
|---|---|---|
| `intelowl-client` | Cliente async de IntelOwl (IPs, hashes, dominios, URLs) | 8004 |
| `kevin-api` | API de CISA KEV + NVD/MITRE | 8001 |

### Puentes MCP (exposición a Bifrost corporativo)
| Servicio | Rol |
|---|---|
| `mcp-neo4j-bridge` | MCP Cypher sobre Neo4j (SSE), tras gateway :9001 |
| `mcp-intelowl-bridge` | MCP IntelOwl (SSE), tras gateway :9002 |
| `mcp-fetch-bridge` | Puente MCP de fetch genérico (legacy) |

### Otros
| Servicio | Rol |
|---|---|
| `rag-service` | **Job manual** de vectorización del grafo (profile `embed`) |
| `nginx` | Recursos del proxy (la config activa está en `deployment/`) |
| `frontend` | Frontend antiguo/auxiliar |

> Los servicios **gestionados por imagen oficial** (Kafka, Neo4j, IntelOwl,
> Postgres, Redis, Mongo, n8n, Caddy, nginx) NO tienen carpeta en `services/`:
> se descargan como imagen en el `docker-compose.yml`.

---

## Mapa de servicios del `docker-compose.yml`

| Grupo | Contenedores |
|---|---|
| Mensajería | `kafka`, `kafka-ui` |
| Grafo | `neo4j` |
| Orquestación no-code | `n8n` |
| Ingesta | `mitre-ingestor`, `dumps-crawler`, `telegram-crawler`, `feeds2stix-runner` |
| KEVin | `kevin-mongo`, `kevin-redis`, `kevin-api` |
| IntelOwl | `intelowl-db`, `intelowl-redis`, `intelowl`, `intelowl-daphne`, `intelowl-celery-beat`, `intelowl-celery-worker` |
| Cliente IntelOwl | `intelowl-client` |
| Consumo Kafka | `consumer-neo4j` |
| Interfaz + IA | `skyfall-api`, `skyfall-ui`, `rag-service` (manual) |
| MCP | `mcp-neo4j-bridge`, `mcp-intelowl-bridge`, `mcp-gateway` |
| Proxy | `nginx-reverse-proxy` |

---

## Dónde viven los datos (volúmenes)

Todos los volúmenes son **externos** y llevan prefijo `deployment_`:

| Volumen | Contiene |
|---|---|
| `deployment_neo4j_data` | El grafo CTI completo |
| `deployment_intelowl_pg_data` | Jobs, reportes y análisis de IntelOwl |
| `deployment_intelowl_shared_files` | Playbooks/config personalizados de IntelOwl |
| `deployment_n8n_data` | Workflows y credenciales cifradas de n8n |
| `deployment_kafka_data` | Mensajes en tránsito |
| `deployment_kevin_mongo_data` | Base de CISA KEV + NVD |
| `deployment_mitre_staging` | Cache ATT&CK |
| `deployment_telegram_sessions` | Sesiones autenticadas de Telegram |
| `deployment_feeds2stix_repo_cache` / `_outputs` | Repo de feeds y bundles generados |

Inspecciona cualquiera con: `docker volume inspect deployment_neo4j_data`.
