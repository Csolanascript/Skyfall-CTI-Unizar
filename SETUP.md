# Skyfall CTI — Setup Guide

> **TL;DR** — Clona, edita `.env`, ejecuta `./setup.sh`. Listo en ~5 min.

---

## Prerequisitos

| Herramienta | Versión mínima | Verificar |
|---|---|---|
| Docker | 24+ | `docker --version` |
| Docker Compose | v2 (plugin) | `docker compose version` |
| Git | cualquiera | `git --version` |

> En Linux, asegúrate de que tu usuario está en el grupo `docker` (`sudo usermod -aG docker $USER`) o los comandos necesitarán `sudo`.

---

## 1. Clonar el repositorio

```bash
git clone https://github.com/Csolanascript/Skyfall-CTI
cd Skyfall-CTI
```

---

## 2. Configurar el `.env`

```bash
cp deployment/.env.example deployment/.env
```

Edita `deployment/.env` y rellena **como mínimo** estas variables:

```dotenv
# Obligatorio — genera con: openssl rand -hex 32
N8N_ENCRYPTION_KEY=

# Obligatorio — genera con: python3 -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
KAFKA_CLUSTER_ID=

# Obligatorio — contraseña para el owner de n8n
N8N_DEFAULT_USER_PASSWORD=

# Opcional pero recomendado para scraping completo
GITHUB_TOKEN=
OTX_API_KEY=
GROK_API_KEY=
NVD_API_KEY=
```

> La variable `INTELOWL_API_KEY` se puede dejar vacía al principio. El script de setup la rellena automáticamente después del primer arranque.

---

## 3. Lanzar el setup automático

```bash
chmod +x setup.sh
./setup.sh
```

El script hace todo lo siguiente por ti:
- Verifica dependencias
- Crea los volúmenes Docker externos requeridos
- Construye las imágenes locales
- Arranca todos los servicios
- Espera a que IntelOwl esté sano y obtiene la API key
- Actualiza el `.env` con la key obtenida
- Reinicia los servicios dependientes

---

## 4. Acceder a la plataforma

Una vez que el script termina, todos los servicios están disponibles:

| Servicio | URL | Credenciales por defecto |
|---|---|---|
| **Skyfall UI** | http://localhost | — |
| **Skyfall API** | http://localhost/api/docs | — |
| **Neo4j Browser** | http://localhost/neo4j-browser/ | `neo4j` / (ver `.env` `NEO4J_PASSWORD`) |
| **Intel-Owl** | http://localhost:8002 | `admin` / `admin` |
| **n8n** | http://localhost:5679 | ver `.env` `N8N_DEFAULT_USER_*` |
| **Kafka UI** | http://localhost:8080 | — |
| **KEVin API** | http://localhost:8001 | — |

---

## 5. Crear un usuario en Intel-Owl (opcional)

En modo `DJANGO_TEST_SERVER=True` se crea automáticamente `admin/admin`. Para crear usuarios adicionales:

```bash
docker exec -ti intelowl python3 manage.py createsuperuser
```

Para obtener una API key de un usuario existente via CLI:

```bash
docker exec -ti intelowl python3 manage.py drf_create_token <username>
```

---

## Arquitectura rápida

```
                        ┌──────────┐
              :80       │  nginx   │
  Browser ──────────────┤  proxy   │
                        └──┬───┬───┘
                      /    │   │  /api/
                           ▼   ▼
                    skyfall-ui  skyfall-api
                    (Next.js)   (FastAPI)
                                    │
                              ┌─────┴──────┐
                              │   Neo4j    │
                              │  (grafo    │
                              │  STIX 2.1) │
                              └────────────┘

  Ingestores → Kafka → consumer-neo4j → Neo4j
  (mitre, telegram, dumps, feeds2stix, OTX)

  Intel-Owl ← intelowl-client (enriquecimiento)
  n8n (pipelines OSINT/social)
  KEVin (CISA KEV + NVD)
```

---

## Comandos útiles

```bash
# Ver estado de todos los servicios
docker compose -f deployment/docker-compose.yml ps

# Ver logs de un servicio concreto
docker compose -f deployment/docker-compose.yml logs -f skyfall-api

# Parar todo (preserva volúmenes/datos)
docker compose -f deployment/docker-compose.yml down

# Parar y borrar TODOS los datos
docker compose -f deployment/docker-compose.yml down -v

# Reconstruir una imagen tras cambios en código
docker compose -f deployment/docker-compose.yml build skyfall-api
docker compose -f deployment/docker-compose.yml up -d skyfall-api
```

---

## Solución de problemas

**`volume ... declared as external, but could not be found`**
→ Ejecuta `./setup.sh` — crea los volúmenes automáticamente.

**Intel-Owl tarda mucho en arrancar**
→ Normal. La imagen descarga dependencias en el primer arranque. Espera 2-3 min o monitoriza con `docker compose logs -f intelowl`.

**`INTELOWL_API_KEY` vacía después del setup**
→ Ejecuta manualmente: `docker exec intelowl python3 manage.py drf_create_token admin` y pega el resultado en `deployment/.env`.

**Neo4j no conecta**
→ Verifica que `NEO4J_AUTH` en `.env` coincide con `NEO4J_USER`/`NEO4J_PASSWORD` (formato `usuario/contraseña`).
