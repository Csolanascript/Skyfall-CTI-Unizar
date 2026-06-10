# SKYFALL-CTI — Contexto Completo del Proyecto (TFG)

> **Archivo de referencia para la redacción de la memoria.**  
> Contiene todo el contexto técnico, arquitectónico y metodológico del proyecto. Usar como fuente de verdad al redactar cada capítulo del TFG y como prompt base para herramientas de IA.

---

## 1. Datos Académicos

| Campo | Valor |
|---|---|
| **Título (ES)** | Diseño de una plataforma para la gestión de Ciberinteligencia basada en microservicios |
| **Título (EN)** | Design of a microservices-based platform for Cyber Threat Intelligence (CTI) management |
| **Autor** | Carlos Solana Melero |
| **Directores** | Alfredo Ramírez / Ricardo Julio Rodríguez |
| **Titulación** | Grado en Ingeniería Informática |
| **Centro** | EINA — Universidad de Zaragoza |
| **Año** | 2026 |
| **Plantilla** | `TFG-SkyfallCTI.tex` (estilo IEEE, biblatex, fancyhdr, A4) |

---

## 2. Problema que Resuelve

El proceso actual de investigación de **Indicadores de Compromiso (IOC)** en entornos corporativos de ciberseguridad es:

- **Manual y fragmentado**: los analistas consultan individualmente múltiples fuentes públicas dispersas (VirusTotal, AbuseIPDB, OTX, Shodan, MalwareBazaar…).
- **Dependiente de servicios externos de pago**: la mayoría de fuentes enriquecidas requieren API keys de pago o tienen límites estrictos de tasa.
- **Lento y propenso a errores**: la agregación manual introduce sesgos de interpretación y consume tiempo de valor.
- **Sin persistencia ni correlación**: cada investigación comienza de cero; no hay grafo de conocimiento compartido que relacione IOCs ya investigados.

**Objetivo central**: construir una plataforma única que permita:
1. **Consultar localmente** (en lenguaje natural) un grafo de conocimiento sobre CVEs, IOCs y APTs.
2. **Investigar IOCs automáticamente** consultando múltiples fuentes OSINT de forma centralizada.
3. **Persistir y correlacionar** cada investigación para reutilización futura.

---

## 3. Stack Tecnológico Completo

### 3.1 Infraestructura base

| Componente | Rol | Tecnología |
|---|---|---|
| **Kafka (KRaft)** | Bus de mensajería asíncrona — columna vertebral | Apache Kafka |
| **Neo4j** | Grafo de conocimiento centralizado (STIX 2.1) | Neo4j Enterprise |
| **Docker Compose** | Despliegue contenedorizado de todos los servicios | Docker |
| **Nginx** | Reverse proxy + servidor de la SPA | Nginx |
| **Redis** | Caché y broker de sesiones | Redis |
| **PostgreSQL** | Base de datos relacional (IntelOwl + KEVin) | PostgreSQL |
| **MongoDB** | Almacenamiento de correlaciones CVE/KEV | MongoDB |

### 3.2 Microservicios propios

| Servicio | Descripción técnica | Tecnología |
|---|---|---|
| **skyfall-api** | API central FastAPI: consultas Neo4j, proxy IntelOwl, generación de informes PDF, autologin Neo4j | Python / FastAPI / WeasyPrint |
| **skyfall-ui** | SPA de visualización e interacción | React / Next.js / D3.js |
| **intelowl-client** | Cliente asíncrono IntelOwl: consumer Kafka, pool de workers, conversión a STIX 2.1, producer Kafka | Python / FastAPI / pyintelowl / uvloop |
| **consumer-neo4j** | Consumer Kafka → ingesta STIX bundles en Neo4j | Python / confluent-kafka / neo4j-driver / stix2 |
| **mitre-ingestor** | Ingesta MITRE ATT&CK desde GitHub + enriquecimiento OTX | Python / requests / stix2 |
| **feeds2stix-runner** | Convierte feeds de amenazas a STIX y los publica en Kafka | Python / Git / subprocess |
| **dumps-crawler** | Crawling de repos GitHub (malware dumps, IOC lists) | Python / requests / confluent-kafka |
| **telegram-crawler** | Crawling de canales Telegram de threat intelligence | Python / Telethon / confluent-kafka |
| **intelowl-client** (kevin-api integrado) | Wrapper KEVin: CISA KEV + NVD + MITRE correlation | Python / Gunicorn / Gevent |
| **n8n** | Motor de orquestación de flujos de trabajo | N8N |

### 3.3 Fuentes externas integradas

| Fuente | Tipo de datos |
|---|---|
| **MITRE ATT&CK** | Tácticas, técnicas y procedimientos (TTPs) |
| **CISA KEV** | Vulnerabilidades explotadas activamente (KEVs) |
| **NVD (NIST)** | Detalles de CVEs |
| **OTX (AlienVault)** | Pulses de threat intelligence |
| **VirusTotal** | Reputación IPs / hashes / dominios (70+ motores) |
| **AbuseIPDB** | Reputación de IPs maliciosas |
| **Shodan** | Puertos abiertos, servicios expuestos |
| **MalwareBazaar** | Hashes de malware |
| **Team Cymru** | Reputación de hashes (Malware Hash Registry) |
| **CrowdStrike Hybrid Analysis** | Análisis dinámico de malware |
| **PolySwarm** | Detección descentralizada de malware |
| **TweetFeed** | IOCs extraídos de X (Twitter) |
| **Emerging Threats** | IPs potencialmente maliciosas (diario) |
| **Telegram** | Canales de threat intelligence |
| **GitHub** | Repositorios de malware y dumps de IOCs |
| **MaxMind** | Geolocalización de IPs |

---

## 4. Arquitectura del Sistema

### 4.1 Flujo principal de datos

```
[Fuentes Externas / Crawlers]
        │
        ▼
[Apache Kafka] ──────────────────────────────────────────┐
        │                                                 │
        ▼                                                 ▼
[consumer-neo4j]                              [intelowl-client]
        │                                                 │
        ▼                                                 ▼
[Neo4j — Grafo STIX 2.1]                      [IntelOwl Platform]
        │                                                 │
        └──────────────┬──────────────────────────────────┘
                       │
                       ▼
               [skyfall-api]
                       │
                       ▼
               [skyfall-ui / Nginx]
                       │
                       ▼
               [Analista de Seguridad]
```

### 4.2 Patrón de mensajería (Kafka Topics)

| Topic | Productor | Consumidor |
|---|---|---|
| `enrichment.requests` | n8n / skyfall-api | intelowl-client |
| `enrichment.results` | intelowl-client | consumer-neo4j |
| Topics STIX | feeds2stix-runner, mitre-ingestor, telegram-crawler, dumps-crawler | consumer-neo4j |

### 4.3 Estándar de datos: STIX 2.1

Todos los datos se modelan y persisten siguiendo el estándar **STIX 2.1** (Structured Threat Information Expression):

- **Objetos STIX utilizados**: `indicator`, `malware`, `attack-pattern`, `threat-actor`, `vulnerability`, `sighting`, `note`, `relationship`, `location`, `identity`, `bundle`
- **Extensiones propias** (prefijo `x_skyfall_*`): campos enriquecidos como `x_vt_malicious`, `x_abuseipdb_abuse_confidence_score`, `x_crowdsec_blocklists`, `x_crowdsec_as_name`, etc.
- **Relaciones clave**: `resolves-to` (dominio→IP), `related-to`, `uses`, `indicates`, `targets`, `attributed-to`

### 4.4 MCP (Model Context Protocol)

El protocolo MCP actúa como interfaz entre el **grafo Neo4j** y **LLMs locales**, permitiendo:
- Consultas en lenguaje natural sobre el grafo de conocimiento
- Ejecución de investigaciones autónomas de IOCs
- Síntesis contextual de inteligencia de amenazas

### 4.5 skyfall-api — Endpoints principales

| Endpoint | Función |
|---|---|
| `POST /analyze` | Lanza análisis IOC vía IntelOwl |
| `POST /query` | Ejecuta Cypher de solo lectura en Neo4j |
| `GET /expand/{node_id}` | Expande vecinos de un nodo del grafo |
| `POST /report` | Genera informe PDF de un IOC (Jinja2 + WeasyPrint) |
| `POST /risk-score` | Calcula puntuación de riesgo Skyfall |
| `GET /neo4j/autologin` | Emite ticket temporal de solo lectura para Neo4j Browser |
| `GET /dashboard/*` | Endpoints de datos para el dashboard |

### 4.6 intelowl-client — Arquitectura interna

1. **Consumer Kafka asíncrono** — lee mensajes de `enrichment.requests`
2. **Pool de workers** (asyncio.Semaphore, uvloop) — análisis concurrentes hacia IntelOwl
3. **Auto-playbook por tipo**: IP → `SkyfallCTIipReputation`, Dominio/URL → `SkyfallCTIurlreputation`, Hash → `SkyfallCTIHashReputation`
4. **Conversión STIX** — cada resultado se convierte a bundle STIX 2.1
5. **Análisis de IPs resueltas** — para dominios/URLs, analiza automáticamente las IPs resueltas y crea relaciones `resolves-to`
6. **Producer Kafka** — publica en `enrichment.results`

### 4.7 Sistema de puntuación de riesgo (Skyfall Risk Score)

Puntuación propia calculada por `skyfall-api` combinando:
- Detecciones VirusTotal (motores maliciosos / sospechosos)
- AbuseIPDB confidence score
- CrowdSec blocklists
- STIX sightings con reputación maliciosa
- Señales de comportamiento (behavior labels CrowdSec)

Niveles: **LOW / MEDIUM / HIGH**

---

### 4.8 Diagrama 1 — Vista de Contenedores Internos (`skyfall-cti-2026-05-12 (2).svg`)

> **Tipo de diagrama**: C4 Container Diagram (vista interna del sistema SkyfallCTI)
> **Herramienta**: exportado desde un editor React Flow / xyflow
> **Fichero**: `memoria/skyfall-cti-2026-05-12 (2).svg` (1252×778 px)

Este diagrama muestra **todos los contenedores y volúmenes que componen SkyfallCTI desplegados mediante Docker Compose**, organizados en dos capas lógicas diferenciadas:

#### Capa de entrada y orquestación

| Componente | Tipo | Descripción |
|---|---|---|
| **N8NWorkflow** | SERVICE | Motor de orquestación de flujos. Actúa como punto de entrada de cada pipeline, wakeando y ejecutando los crawlers y servicios de ingesta según sus schedules. |
| **Skyfall Frontend (Nginx)** | WEB | Single Page Application servida por Nginx. Punto de acceso del analista a toda la plataforma. |
| **Skyfall-api** | SERVICE | API central FastAPI: proxy hacia IntelOwl, consultas Cypher a Neo4j, generación de informes PDF, cálculo de riesgo. |
| **KevinAPI** | SERVICE | Wrapper CISA KEV + NVD + MITRE. Correlaciona CVEs con KEVs y los almacena en MongoDB. Se apoya en Redis para caché. |
| **MCPServer** | API | Servidor MCP que consulta el grafo Neo4j y proporciona contexto a LLMs locales. |
| **KafkaUI** | SERVICE | Interfaz web de administración del clúster Kafka. |

#### Capa de mensajería

| Componente | Tipo | Descripción |
|---|---|---|
| **KafkaCluster (Enrich Queue)** | QUEUE | Topic de entrada `enrichment.requests`. Recibe solicitudes de enriquecimiento de IOCs. Producen: n8n, skyfall-api. Consume: IntelOwlClient. |
| **Kafka Cluster (Enriched Queue)** | QUEUE | Topic de salida `enrichment.results`. Recibe los resultados STIX enriquecidos. Produce: IntelOwlClient. Consume: ConsumerNeo4j. |
| **Kraft Node** | COMPONENT | Nodo KRaft que coordina réplicas y particiones del clúster Kafka sin ZooKeeper. |

#### Capa de ingesta y crawling

| Componente | Tipo | Descripción |
|---|---|---|
| **TelegramCrawler** | SERVICE | Crawlea canales Telegram de CTI (p.ej. `Telegram-CTI`) y publica datos en Kafka. Activado por n8n. |
| **MitreIngestor** | SERVICE | Descarga y procesa la base de datos MITRE ATT&CK desde GitHub. La enriquece con pulses OTX y la publica en Kafka y directamente en Neo4j. |
| **Feeds2StixRunner** | SERVICE | Convierte feeds de amenazas (Emerging Threats, abuse.ch, etc.) a formato STIX 2.1 y los publica en Kafka. Mantiene un repositorio local clonado con Git. |
| **DumpsCrawler** | SERVICE | Crawlea repositorios GitHub con dumps de IOCs y hashes maliciosos. Publica en Kafka. |
| **ConsumerNeo4j** (+1 réplica) | SERVICE | Consumer Kafka universal: lee todos los topics STIX y los ingesta en Neo4j normalizando nodos y relaciones según STIX 2.1. |

#### Capa IntelOwl

| Componente | Tipo | Descripción |
|---|---|---|
| **IntelOwl** | SERVICE | Plataforma de agregación de threat intelligence. Centraliza +300 analyzers. |
| **IntelOwlClient** (+2 workers) | SERVICE | Cliente asíncrono propio. Consumer de la Enrich Queue. Invoca IntelOwl, convierte resultados a STIX, publica en la Enriched Queue. |
| **Celery Worker (Réplica 1 y 2)** | COMPONENT | Workers Celery de IntelOwl que ejecutan los playbooks de análisis de forma paralela. |
| **Intelowl Celery Beat** | COMPONENT | Scheduler de tareas periódicas de IntelOwl. |
| **Intelowl Daphne** | COMPONENT | Servidor ASGI de IntelOwl para WebSocket y HTTP. |
| **PostgreSQLDatabase** | DATABASE | Base de datos relacional de IntelOwl (jobs, usuarios, configuración). |
| **RedisCache** | CACHE | Caché compartida de IntelOwl y broker de mensajería interna. |

#### Capa de persistencia

| Componente | Tipo | Descripción |
|---|---|---|
| **Neo4jDatabase** | DATABASE | Grafo de conocimiento central. Almacena todos los objetos STIX 2.1 y sus relaciones. |
| **MongoDBDatabase** | DATABASE | Almacén de correlaciones CVE/KEV gestionado por KevinAPI. |
| **N8N data** | VOLUME | Volumen persistente de configuración y workflows de n8n. |
| **Intelowl PGdata** | VOLUME | Datos de PostgreSQL de IntelOwl. |
| **Kevin Mongo Data** | VOLUME | Datos de MongoDB de KevinAPI. |
| **Neo4j Data** | VOLUME | Datos del grafo Neo4j. |
| **Intelowl Data / Static** | VOLUME | Archivos estáticos y datos de IntelOwl. |
| **feeds2stix_repo_cache** | VOLUME | Caché del repositorio git de feeds2stix. |
| **feeds2stix_outputs** | VOLUME | Salida de los feeds convertidos a STIX. |
| **Intelowl Shared Files/Logs** | VOLUME | Archivos compartidos y logs de IntelOwl entre contenedores. |

#### Relaciones clave entre componentes (extraídas del diagrama)

```
N8NWorkflow         →  KafkaCluster (Enrich)     [Schedules / Delegates]
N8NWorkflow         →  TelegramCrawler           [Wakes Up and executes]
N8NWorkflow         →  MitreIngestor             [Wakes up and executes]
TelegramCrawler     →  KafkaCluster (Enrich)     [Publishes crawled threat intel]
MitreIngestor       →  KafkaCluster (STIX)       [Publishes STIX formatted data]
Feeds2StixRunner    →  KafkaCluster (STIX)       [Publishes STIX formatted data]
DumpsCrawler        →  KafkaCluster (STIX)       [Publishes threat data]
KafkaCluster (Enrich) → IntelOwlClient           [Routes enrichment requests]
IntelOwlClient      →  IntelOwl                  [Analyzes observables]
IntelOwl            →  Celery Workers            [Executes Playbooks]
IntelOwlClient      →  KafkaCluster (Enriched)  [Publishes Results]
KafkaCluster (Enriched) → ConsumerNeo4j          [Gets final enriched data]
ConsumerNeo4j       →  Neo4jDatabase             [Stores STIX data]
MCPServer           →  Neo4jDatabase             [Queries knowledge graph for LLM context]
Skyfall-api         →  Neo4jDatabase             [queries]
Skyfall-api         →  IntelOwlClient            [Delegates analysis]
KevinAPI            →  MongoDBDatabase           [Stores correlation data]
KevinAPI            →  PostgreSQLDatabase        [Reads/Stores data]
KevinAPI            →  RedisCache                [Cache / fast retrieval]
Skyfall Frontend    →  Skyfall-api               [Routes API calls]
Skyfall Frontend    →  KevinAPI                  [Routes KEV queries]
```

---

### 4.9 Diagrama 2 — Vista de Sistemas Externos (`skyfall-cti-2026-05-12 (3).svg`)

> **Tipo de diagrama**: C4 Context / System Landscape Diagram (relaciones con sistemas externos)
> **Herramienta**: exportado desde React Flow / xyflow
> **Fichero**: `memoria/skyfall-cti-2026-05-12 (3).svg` (1252×778 px)

Este diagrama muestra **todas las integraciones de SkyfallCTI con servicios y fuentes de datos externas**, diferenciando claramente entre el sistema propio y el ecosistema de terceros.

#### Sistema central

| Elemento | Tipo | Descripción |
|---|---|---|
| **SkyfallCTI** (+3 subcomponentes) | SYSTEM | La plataforma completa. En el diagrama se muestra como sistema unificado con sus componentes internos agrupados. |
| **EndUser** | PERSON | El analista de seguridad que interactúa con la plataforma a través de la interfaz web. |

#### Fuentes de threat intelligence (entrada de datos)

| Sistema Externo | Relación con SkyfallCTI | Tipo de dato |
|---|---|---|
| **MITRE ATT&CK** | `Copies Database` (vía GitHub API) | TTPs, técnicas, grupos APT |
| **CISA_KEV** | `Gets KEVs` | Vulnerabilidades explotadas activamente |
| **NVD (NIST)** | `Asks for KEV details` | Detalles de CVEs |
| **OTX (AlienVault)** | `Gets Pulses` | Pulses de threat intelligence, IOCs |
| **GitHub** | `Gets potential IOCs` (vía GitHub API) | Repositorios de malware, dumps de hashes |
| **Telegram** | `Collects data` (vía Telethon) | Canales de CTI (`Telegram-CTI`) |
| **rules.emergingthreats.net** | `Gets daily potentially malicious IPs` | IPs potencialmente maliciosas, actualización diaria |
| **Grok/xAI** | `Searches for active threats` (vía xAI API) | Síntesis de amenazas activas mediante LLM |

#### Fuentes de enriquecimiento de IOCs (vía IntelOwl)

| Sistema Externo | Tipo de observable | Tipo de dato enriquecido |
|---|---|---|
| **VirusTotal** | IP, Hash, Dominio | Detecciones multimotoristas (70+ AV engines), permalink |
| **AbuseIPDB** | IP | Confidence score de abuso, reportes históricos |
| **Shodan** | IP | Puertos abiertos, servicios expuestos, ASN |
| **MaxMind** | IP | Geolocalización (ciudad, país, latitud/longitud), ISP |
| **MalwareBazaar / abuse.ch** | Hash, Dominio | Familia de malware, muestras conocidas |
| **Team Cymru** | Hash | Malware Hash Registry, detección porcentual |
| **Hybrid Analysis (CrowdStrike)** | Hash, Fichero | Análisis dinámico en sandbox, comportamiento |
| **PolySwarm** | Hash | Veredicto consensuado de micro-engines descentralizados |
| **TweetFeed** | Hash, IP, Dominio | IOCs extraídos de X (Twitter) en tiempo real |
| **urlscan.io** | Dominio, URL | Screenshot de la web, análisis de contenido |
| **filescan.io** | Fichero | Análisis estático y dinámico de ficheros |
| **Virushee** | Hash | Reputación y cross-engine verification |

#### Relaciones clave entre sistemas (extraídas del diagrama)

```
MITRE ATT&CK     →  SkyfallCTI   [Copies Database — GitHub API]
CISA_KEV         →  SkyfallCTI   [Gets KEVs]
OTX              →  SkyfallCTI   [Gets Pulses]
GitHub           →  SkyfallCTI   [Gets potential IOCs]
Telegram         →  SkyfallCTI   [Collects data — Telethon]
rules.emerging   →  SkyfallCTI   [Gets daily malicious IPs]
Grok/xAI         →  SkyfallCTI   [Searches for active threats]
SkyfallCTI       →  NVD          [Asks for KEV details]
SkyfallCTI       →  VirusTotal   [Investigates IP/Hash]
SkyfallCTI       →  AbuseIPDB    [Investigates IP — feeds data to]
SkyfallCTI       →  Shodan       [Investigates IP]
SkyfallCTI       →  MaxMind      [Geo locates IP]
SkyfallCTI       →  Team Cymru   [Investigates Hash]
SkyfallCTI       →  MalwareBazaar [Asks for Hash/File details]
SkyfallCTI       →  Hybrid Analysis [Asks for file info]
SkyfallCTI       →  PolySwarm    [Investigates Hash]
SkyfallCTI       →  TweetFeed    [Uses]
SkyfallCTI       →  urlscan.io   [calls api]
SkyfallCTI       →  filescan.io  [calls api]
SkyfallCTI       →  Virushee     [Investigates Hash]
SkyfallCTI       →  EndUser      [Web interface]
```

#### Diferencia entre los dos diagramas

| Aspecto | Diagrama 1 (interno) | Diagrama 2 (externo) |
|---|---|---|
| **Alcance** | Contenedores Docker internos | Sistemas y APIs externas |
| **Audiencia** | Desarrollador / arquitecto | Director del TFG / comité evaluador |
| **Nivel C4** | C4 Container | C4 Context / Landscape |
| **Qué muestra** | Cómo se comunican los microservicios entre sí | Con qué fuentes externas se integra la plataforma |

---

## 5. Plan de Trabajo / Fases del TFG

| Fase | Descripción |
|---|---|
| **1. Estado del arte** | Revisión de OpenCTI, STIX 2.1, fuentes OSINT, herramientas CTI existentes |
| **2. Establecimiento de objetivos** | Definición formal de objetivos técnicos y funcionales |
| **3. Diseño y despliegue de infraestructura** | Arquitectura distribuida, Docker Compose, red de contenedores |
| **4. Herramientas de recopilación** | telegram-crawler, dumps-crawler, feeds2stix-runner |
| **5. Configuración IntelOwl** | Playbooks personalizados, analyzers, conectores con fuentes externas |
| **6. Grafo de conocimiento** | consumer-neo4j, esquema STIX en Neo4j, correlaciones |
| **7. Interfaz MCP** | Integración MCP para consultas con LLMs locales |
| **8. Interfaz web** | skyfall-ui: dashboard, análisis IOC, explorador de grafo, generación de informes |
| **9. Redacción TFG** | Memoria formal siguiendo plantilla LaTeX EINA |

---

## 6. Estructura de la Memoria (`.tex`)

Basada en `TFG-SkyfallCTI.tex` con la siguiente estructura de capítulos:

```
Portada
Resumen (ES) + Abstract (EN)
Índice de contenidos / figuras / tablas / listados
─────────────────────────────────────────────────
Cap. 1: Introducción
  1.1 Objetivo y alcance
  1.2 Contexto del trabajo
  1.3 Métodos, herramientas y estado del arte
  1.4 Estructura de la memoria

Cap. 2: Metodología
  2.1 Marco metodológico
  2.2 Procedimientos

Cap. 3: Desarrollo
  3.1 Descripción del trabajo
  3.2 Detalle (por fases)
  3.3 Consideraciones adicionales

Cap. 4: Resultados
  4.1 Evaluación
  4.2 Análisis de resultados
  4.3 Comparación con trabajos relacionados

Cap. 5: Conclusiones
  5.1 Resumen del trabajo
  5.2 Cumplimiento de objetivos
  5.3 Aportaciones propias
  5.4 Valoración crítica
  5.5 Trabajos futuros
  5.6 Valoración personal

Referencias (IEEE)
Anexos
```

---

## 7. Palabras Clave Sugeridas

**ES**: ciberinteligencia, indicadores de compromiso, grafo de conocimiento, STIX, arquitectura de microservicios, OSINT, análisis de amenazas, IntelOwl, Neo4j, Apache Kafka

**EN**: cyber threat intelligence, indicators of compromise, knowledge graph, STIX, microservices architecture, OSINT, threat analysis, IntelOwl, Neo4j, Apache Kafka

---

## 8. Comparativa con Trabajos Relacionados

| Herramienta | Limitación vs Skyfall-CTI |
|---|---|
| **OpenCTI** | Plataforma genérica, sin pipeline de enriquecimiento automático integrado, sin MCP |
| **MISP** | Orientado a sharing de IOCs, no a investigación automatizada ni visualización de grafos |
| **TheHive + Cortex** | Workflow de respuesta a incidentes, no plataforma de inteligencia proactiva |
| **VirusTotal Enterprise** | Servicio de pago, no desplegable localmente, sin grafo de conocimiento propio |

**Ventaja diferencial de Skyfall-CTI**:
- Totalmente autoalojado (on-premise)
- Pipeline end-to-end: ingesta → enriquecimiento → grafo STIX → consulta natural vía MCP
- Correlación automática de entidades (IOC↔CVE↔APT↔TTPs)
- Generación de informes PDF automatizados
- Orquestación de flujos con n8n

---

## 9. Consideraciones de Diseño Clave

### 9.1 Por qué Kafka
- Desacopla productores de consumidores → escalabilidad horizontal
- Tolerancia a fallos: los mensajes persisten aunque el consumidor caiga
- Permite múltiples consumidores independientes del mismo topic
- KRaft mode: sin dependencia de ZooKeeper

### 9.2 Por qué Neo4j y STIX 2.1
- Los IOCs y sus relaciones son grafos por naturaleza (IOC → IP → ASN → APT → TTP)
- STIX 2.1 es el estándar de facto de la industria CTI
- Cypher permite consultas de grafos expresivas y eficientes
- Visualización nativa con Neo4j Browser

### 9.3 Por qué IntelOwl
- Agrega +300 analyzers en una sola plataforma
- API REST + SDK Python (pyintelowl)
- Playbooks configurables por tipo de observable
- Reduce drásticamente el número de integraciones directas necesarias

### 9.4 Por qué n8n
- Orquestación visual de flujos sin código
- Integración nativa con Kafka, HTTP, webhooks
- Permite workflows complejos (triggers, bifurcaciones, reintentos)
- Punto de entrada controlado para cada flujo de datos

### 9.5 Rendimiento del intelowl-client
- **uvloop**: event-loop 2-4x más rápido que asyncio estándar
- **asyncio.Semaphore**: limita concurrencia hacia IntelOwl, evita saturación
- **Pooling HTTP**: reutilización de conexiones vía requests.Session (pyintelowl)
- **asyncio.gather**: procesamiento en lotes concurrente

---

## 10. Prompt para OpenAI Prism / LLM — v2 (basado en borrador real)

> **NOTA**: Este prompt ya incorpora el borrador completo del PDF generado.
> Úsalo como base y sustituye `[TU TAREA]` al final.

```
Eres un asistente experto en redacción académica técnica en español.
Estoy escribiendo la memoria de mi Trabajo Fin de Grado (TFG) en la EINA
(Escuela de Ingeniería y Arquitectura), Grado en Ingeniería Informática,
Universidad de Zaragoza, 2026.

== REGLAS DE ESTILO OBLIGATORIAS ==
- Redacción IMPERSONAL en todo momento: "se ha diseñado", "se implementó",
  "se observa", "la plataforma ofrece". NUNCA "hemos", "yo", "nosotros".
- Estilo técnico-académico IEEE en español.
- Las figuras se referencian con \cref{fig:X}, las tablas con \cref{tab:X},
  los listings con \cref{lst:X}.
- Bibliografía con \cite{clave}: las claves existentes son oasis-stix21,
  neo4j, kafka, intelowl, mitre-attack. Sugiere nuevas si son relevantes.
- Longitud orientativa por sección: 400-700 palabras (salvo que se indique).

== DATOS DEL PROYECTO ==
Título ES: "Diseño de una plataforma para la gestión de Ciberinteligencia
            basada en microservicios"
Título EN: "Design of a microservices-based platform for Cyber Threat
            Intelligence (CTI) management"
Autor: Carlos Solana Melero
Directores: Alfredo Ramírez / Ricardo Julio Rodríguez

== PROBLEMA RESUELTO ==
La investigación de Indicadores de Compromiso (IOC) en entornos corporativos
era manual, fragmentada y dependiente de fuentes externas de pago. Los
analistas consultaban individualmente VirusTotal, AbuseIPDB, Shodan,
MalwareBazaar, OTX, etc., sin persistencia común ni correlación automática.

== SOLUCIÓN: SKYFALL-CTI ==
Plataforma CTI autoalojada basada en microservicios. Stack principal:
- Apache Kafka (KRaft mode): bus de mensajería asíncrona, columna vertebral
- Neo4j: grafo de conocimiento central modelado con STIX 2.1
- IntelOwl: motor de +300 analizadores de threat intelligence
- Docker Compose: despliegue contenedorizado completo
- Redis, PostgreSQL, MongoDB: caches y almacenes auxiliares
- n8n: orquestación de flujos de trabajo y scheduling
- MCPServer: interfaz entre Neo4j y LLMs locales (consultas en lenguaje natural)
- skyfall-api (FastAPI): API central con Cypher, proxy IntelOwl, PDF, riesgo
- skyfall-ui (React/Next.js/D3.js): interfaz web, dashboard, informes

Microservicios de ingesta/crawling:
- intelowl-client: consumer Kafka asíncrono → IntelOwl → STIX → Kafka
- consumer-neo4j: consumer universal de topics STIX → Neo4j
- mitre-ingestor: MITRE ATT&CK + OTX pulses → Kafka + Neo4j
- feeds2stix-runner: feeds OSINT → STIX → Kafka
- dumps-crawler: repos GitHub malware → Kafka
- telegram-crawler: canales Telegram CTI → Kafka

Fuentes externas (ingesta): MITRE ATT&CK, CISA KEV, NVD, OTX, GitHub,
Telegram, Emerging Threats, Grok/xAI

Fuentes de enriquecimiento vía IntelOwl: VirusTotal, AbuseIPDB, Shodan,
MaxMind, MalwareBazaar, Team Cymru, Hybrid Analysis (CrowdStrike), PolySwarm,
TweetFeed, urlscan.io, filescan.io, Virushee

== MODELO DE DATOS ==
STIX 2.1: indicator, malware, attack-pattern, threat-actor, vulnerability,
sighting, note, location, identity, relationship, bundle.
Relaciones: resolves-to, related-to, uses, indicates, targets, attributed-to.
Extensiones propias prefijo x_skyfall_*: x_vt_malicious,
x_abuseipdb_abuse_confidence_score, x_crowdsec_blocklists, etc.

== KAFKA TOPICS ==
enrichment.requests  → solicitudes de análisis IOC
enrichment.results   → resultados STIX enriquecidos
stix.cve             → vulnerabilidades CVE/KEV
stix.osint           → feeds OSINT normalizados
stix.telegram        → datos de canales Telegram
stix.dumps           → IOCs de repositorios GitHub
stix.mitre           → objetos MITRE ATT&CK

== SKYFALL RISK SCORE ==
Puntuación propia que combina: detecciones VirusTotal, AbuseIPDB confidence
score, CrowdSec blocklists, sightings STIX con reputación maliciosa y
etiquetas de comportamiento. Tres niveles: LOW / MEDIUM / HIGH.

== DIAGRAMAS DE ARQUITECTURA (incluidos en la memoria como figuras) ==
- Fig. 5.1 (skyfall-cti-2026-05-12 (2).svg): Diagrama C4 de contenedores
  internos. Muestra N8NWorkflow, dos KafkaClusters (Enrich Queue +
  Enriched Queue), IntelOwlClient (+2 workers), IntelOwl con Celery Workers
  (x2) + Daphne + Beat, ConsumerNeo4j, MCPServer, Skyfall-api, KevinAPI,
  Neo4jDatabase, MongoDB, PostgreSQL, Redis, KafkaUI y todos los volúmenes
  Docker. Relaciones clave: n8n→Kafka, crawlers→Kafka, Kafka→IntelOwlClient,
  IntelOwlClient→IntelOwl, IntelOwlClient→Kafka(salida), ConsumerNeo4j→Neo4j,
  MCPServer→Neo4j, skyfall-api→Neo4j, skyfall-api→IntelOwlClient.

- Fig. 5.2 (skyfall-cti-2026-05-12 (3).svg): Diagrama C4 de contexto externo.
  Muestra SkyfallCTI como sistema central relacionado con 20+ sistemas externos
  organizados en fuentes de ingesta (MITRE, CISA, NVD, OTX, GitHub, Telegram,
  Emerging Threats, Grok/xAI) y fuentes de enriquecimiento (VirusTotal,
  AbuseIPDB, Shodan, MaxMind, MalwareBazaar, Team Cymru, Hybrid Analysis,
  PolySwarm, TweetFeed, urlscan, filescan, Virushee).

== ESTRUCTURA DE LA MEMORIA (7 capítulos + anexos) ==
Cap. 1: Introducción
  1.1 Objetivo y alcance
  1.2 Contexto del trabajo (menciona Fig. 5.2)
  1.3 Métodos, herramientas y estado del arte (cita oasis-stix21, neo4j,
      kafka, intelowl, mitre-attack)
  1.4 Estructura de la memoria

Cap. 2: Objetivos generales y específicos
  2.1 Objetivo general
  2.2 Objetivos específicos (7 bullets concretos)

Cap. 3: Estado de la cuestión
  Cuadro 3.1: Comparativa OpenCTI / MISP / TheHive+Cortex / VirusTotal Ent.

Cap. 4: Metodología
  4.1 Marco metodológico (iterativo e incremental)
  4.2 Procedimientos
  Cuadro 4.1: Tabla de 9 fases

Cap. 5: Desarrollo
  5.1 Descripción del trabajo
  5.2 Arquitectura interna (Fig. 5.1 — C4 contenedores)
  5.3 Flujo de datos (Listing 5.1 Kafka topics)
  5.4 Microservicios desarrollados
  5.5 Modelo de datos STIX 2.1
  5.6 Sistema de puntuación de riesgo
  5.7 Integraciones externas (Fig. 5.2 — C4 contexto)

Cap. 6: Resultados
  6.1 Evaluación
  6.2 Análisis de resultados
  6.3 Comparación con trabajos relacionados
  Cuadro 6.1: Componentes principales y resultados

Cap. 7: Conclusiones y recomendaciones
  7.1 Conclusiones
  7.2 Cumplimiento de objetivos
  7.3 Aportaciones propias
  7.4 Limitaciones
  7.5 Trabajos futuros
  7.6 Valoración personal

Anexo A: Acrónimos principales
Anexo B: Fragmento de despliegue Docker Compose
Anexo C: Material gráfico pendiente (ELIMINAR en versión final)

== BORRADOR ACTUAL — RESUMEN/ABSTRACT YA ESCRITOS ==
El resumen y abstract ya están redactados y son correctos.
PROBLEMA detectado: el resumen usa "Hemos estudiado" / "Hemos desarrollado"
(primera persona del plural) y el abstract usa "I developed" — AMBOS deben
corregirse a impersonal: "Se ha estudiado" / "Se desarrolló" / "was designed".

== LO QUE NECESITA MÁS DESARROLLO ==
Los siguientes apartados están redactados de forma breve y deben expandirse:
- §5.2 Arquitectura interna: describir las 5 capas con más detalle técnico
- §5.4 Microservicios: profundizar en intelowl-client (uvloop, semaphore,
  auto-playbook por tipo, resolución de IPs enlazadas) y consumer-neo4j
- §6.1 Evaluación: añadir métricas concretas (nodos en grafo, latencia
  media de análisis, número de analyzers ejecutados, etc.)
- §6.2 Análisis: expandir ventajas de Neo4j vs relacional para CTI,
  ventajas de Kafka frente a REST síncrono, impacto del MCP
- §7.4 Limitaciones: ser más específico (cuotas de API, cold-start de
  IntelOwl, tiempo de análisis con POLL_TIMEOUT=300s, etc.)

== TU TAREA ==
[DESCRIBE AQUÍ LO QUE QUIERES: expandir una sección concreta, corregir
el estilo impersonal, añadir citas bibliográficas, proponer más trabajos
futuros, redactar §5.4 con más profundidad técnica, etc.]
```

---

## 11. Acrónimos Principales

| Acrónimo | Significado |
|---|---|
| CTI | Cyber Threat Intelligence |
| IOC | Indicator of Compromise |
| TTP | Tactics, Techniques and Procedures |
| APT | Advanced Persistent Threat |
| CVE | Common Vulnerabilities and Exposures |
| KEV | Known Exploited Vulnerabilities |
| STIX | Structured Threat Information Expression |
| TAXII | Trusted Automated eXchange of Indicator Information |
| OSINT | Open Source Intelligence |
| MCP | Model Context Protocol |
| LLM | Large Language Model |
| SPA | Single Page Application |
| ASN | Autonomous System Number |
| TLP | Traffic Light Protocol |

---

## 12. Notas para la Redacción

- **Idioma principal**: Español (la memoria se redacta en español)
- **Estilo**: Técnico-académico, IEEE, sin primera persona del singular (usar "se realizó", "se implementó")
- **Formato de código**: usar `lstlisting` con lenguaje especificado
- **Figuras clave**:
  - `skyfall-cti-2026-05-12 (2).svg` → Diagrama C4 de contenedores internos (§4.8 de este documento)
  - `skyfall-cti-2026-05-12 (3).svg` → Diagrama C4 de contexto / sistemas externos (§4.9 de este documento)
  - Convertir SVGs a PNG/PDF para incluirlos en LaTeX con `\includegraphics`
- **Bibliografía**: usar `biblatex` con `backend=biber`, archivo `referencias.bib`
- **Acrónimos**: definir todos con `\newacronym` y usar `\gls{}` en el texto
- **Referencias cruzadas**: usar `\cref{}` (paquete cleveref) en lugar de `\ref{}`
- **Secciones donde citar los diagramas**:
  - Diagrama 2 (externo) → Cap. 1 Introducción (contexto del trabajo) y Cap. 3 Desarrollo (diseño de infraestructura)
  - Diagrama 1 (interno) → Cap. 3 Desarrollo (detalle de microservicios) y Cap. 2 Metodología

---

*Documento generado el 2026-05-12. Actualizar si cambia la arquitectura del sistema.*
