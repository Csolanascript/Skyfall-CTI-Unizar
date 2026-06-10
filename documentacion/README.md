# Skyfall-CTI — Documentación interna de operación

> Manual para analistas que **heredan** la plataforma. Está pensado para que
> puedas operarla de forma autónoma: arrancar, reiniciar, saber qué activar,
> rotar credenciales y depurar problemas **sin conocimiento previo del código**.

Si solo vas a hacer la instalación inicial desde cero, empieza por
[`../SETUP.md`](../SETUP.md). Esta carpeta cubre el **día a día** una vez ya
está desplegado.

---

## Índice

| Documento | Para qué sirve |
|---|---|
| [01 — Arranque y reinicio](01-arranque-y-reinicio.md) | Cómo levantar, parar, reiniciar servicios sin perder datos |
| [02 — Estructura de carpetas](02-estructura-de-carpetas.md) | Qué hay en cada directorio y servicio |
| [03 — Qué activar y cómo](03-servicios-y-activacion.md) | Servicios obligatorios vs. opcionales; flags de activación |
| [04 — IntelOwl y rotación de API keys](04-intelowl-api-keys.md) | Cómo funciona IntelOwl y **cómo rotar la API key por UI** |
| [05 — Problemas comunes y debug](05-problemas-comunes-debug.md) | Diagnóstico y soluciones a fallos frecuentes |

---

## Concepto en 30 segundos

Skyfall-CTI es una plataforma de **Cyber Threat Intelligence** que ingiere
indicadores (IOCs) desde múltiples fuentes, los enriquece, los transforma a
**STIX 2.1** y los persiste en un **grafo Neo4j**. Encima hay una API (FastAPI)
y una interfaz web (Next.js) para consultar, explorar y construir inteligencia.

```
  Fuentes (MITRE, GitHub dumps, Telegram, OSINT, feeds)
        │
        ▼
     Kafka  ──►  consumer-neo4j  ──►  Neo4j (grafo STIX 2.1)
        ▲                                  │
        │                                  ▼
   IntelOwl (enriquecimiento)        skyfall-api (FastAPI)
                                           │
                                           ▼
                                     skyfall-ui (Next.js)
                                           │
                                      nginx :80  ──►  navegador
```

## Atajos imprescindibles

Todos los comandos se ejecutan **desde la raíz del repo** (`Skyfall-CTI/`).
Para no repetir la ruta del compose, exporta este alias en tu sesión:

```bash
alias dc='docker compose -f deployment/docker-compose.yml'
```

A partir de ahí:

```bash
dc ps                 # estado de todos los contenedores
dc logs -f skyfall-api  # logs en vivo de un servicio
dc up -d              # levantar todo
dc down               # parar todo (conserva datos)
dc restart skyfall-ui # reiniciar un servicio
```

> **Importante:** los datos viven en **volúmenes Docker externos** (`deployment_*`).
> `dc down` NO los borra. Solo `dc down -v` los destruye — ver
> [01 — Arranque y reinicio](01-arranque-y-reinicio.md).

## URLs de acceso (entorno por defecto)

| Servicio | URL | Credenciales |
|---|---|---|
| **Skyfall UI** | http://localhost | — |
| **Skyfall API** (docs) | http://localhost/api/docs | — |
| **Neo4j Browser** | http://localhost/neo4j-browser/ | `neo4j` / `NEO4J_PASSWORD` del `.env` |
| **IntelOwl** | http://localhost:8002 | `admin` / `admin` |
| **n8n** | http://localhost:5679 | ver `.env` `N8N_DEFAULT_USER_*` |
| **Kafka UI** | http://localhost:8080 | — |
| **KEVin API** | http://localhost:8001 | — |
| IntelOwl client (interno) | http://localhost:8004 | — |
| Skyfall API (directo) | http://localhost:8005 | — |
