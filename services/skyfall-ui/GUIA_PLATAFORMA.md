# Skyfall CTI — Guía completa de la plataforma web

> **Stack:** Next.js 14 · FastAPI `/api/*` (proxy nginx) · Neo4j · IntelOwl  
> **URL base en desarrollo:** `http://localhost:3000`

---

## Tabla de contenidos

1. [Pantalla de inicio](#1-pantalla-de-inicio)
2. [IOC Analysis Engine — Análisis de indicadores](#2-ioc-analysis-engine--análisis-de-indicadores)
3. [IOC Explorer — Feed de indicadores en vivo](#3-ioc-explorer--feed-de-indicadores-en-vivo)
4. [Dashboards de inteligencia](#4-dashboards-de-inteligencia)
5. [AI Assistant — Chat CTI](#5-ai-assistant--chat-cti)
6. [Graph Console — Neo4j embebido](#6-graph-console--neo4j-embebido)
7. [Threat News — Feed de noticias](#7-threat-news--feed-de-noticias)
8. [Sistema de temas](#8-sistema-de-temas)

---

## 1. Pantalla de inicio

**Ruta:** `/`

La pantalla de inicio es el punto de entrada central a toda la plataforma. Contiene tres bloques funcionales:

### 1.1 IOC Analysis Engine (hero)

El bloque principal de la pantalla. Permite lanzar un análisis de un indicador de compromiso directamente desde el inicio.

- **Campo de búsqueda:** acepta IP (IPv4/IPv6), hash de archivo (MD5, SHA1, SHA256) o dominio/URL.
- **Detección automática de tipo:** cuando el selector está en `AUTO`, la plataforma identifica el tipo del indicador mientras el usuario escribe y lo muestra junto al campo (`DETECTED: IP`, `HASH` o `DOMAIN`).
- **Selector de tipo manual:** botones `AUTO / IP / HASH / DOMAIN` debajo del campo para forzar el tipo si la detección automática no coincide con la intención.
- **Botón ANALYZE:** envía el indicador al analizador correcto (`/intelowl/analyze-ip`, `/intelowl/analyze-hash` o `/intelowl/analyze-domain` según el tipo resuelto).
- **Acceso rápido por teclado:** `Enter` en el campo lanza el análisis sin necesidad de usar el ratón.

### 1.2 Explore Platform (cards de navegación)

Cuatro tarjetas de acceso rápido a las secciones principales:

| Card | Ruta | Descripción |
|---|---|---|
| **IOC EXPLORER** | `/explore` | Feed en tiempo real de indicadores — buscar, filtrar, investigar |
| **AI ASSISTANT** | `/chat` | Consulta en lenguaje natural a la base de conocimiento CTI |
| **GRAPH CONSOLE** | `/explorer` | Neo4j Browser embebido para exploración avanzada de grafos |
| **DASHBOARDS** | `/dashboards` | Analytics de IOCs, CVEs, Malware y MITRE ATT&CK |

### 1.3 News Feed (widget)

Resumen compacto de las últimas noticias de ciberseguridad, incrustado al pie de la home. Enlaza con la página completa `/news`.

---

## 2. IOC Analysis Engine — Análisis de indicadores

Tres rutas especializadas, cada una con el mismo componente base (`ObservableAnalyzerPage`) configurado para su tipo:

| Tipo | Ruta | Placeholder de ejemplo |
|---|---|---|
| IP / CIDR | `/intelowl/analyze-ip` | `185.91.127.81` |
| Hash (MD5/SHA1/SHA256) | `/intelowl/analyze-hash` | `d41d8cd98f00b204e9800998ecf8427e` |
| Dominio / URL | `/intelowl/analyze-domain` | `malicious.ru` |

### 2.1 Flujo de análisis

1. El usuario introduce el observable en el campo y pulsa **ANALYZE**.
2. La UI envía el observable a IntelOwl (`GET /analyze/submit?observable=<obs>&tlp=CLEAR`) y obtiene un `job_id`.
3. Se inicia un ciclo de polling cada ~20 segundos sobre `GET /job/<job_id>/result`.
4. Mientras los analyzers están en ejecución se muestra el estado `analyzers_running` con un spinner.
5. Cuando el estado pasa a terminal (`reported_without_fails`, `reported_with_fails`, `failed`, `killed`) se renderizan los resultados.

### 2.2 Pestañas de resultados

**External (IntelOwl)**
- Resultados agregados de todos los analyzers ejecutados (VirusTotal, CrowdSec, AbuseIPDB, etc.).
- Puntuación de detección, motores maliciosos, reputación, comportamientos.
- STIX Bundle generado, con opción de copiarlo al portapapeles o descargarlo como JSON.

**Local (Neo4j)**
- Búsqueda del observable en la base de datos local.
- Relaciones con APTs, campañas, malware, técnicas MITRE ATT&CK almacenadas previamente.

### 2.3 Visualizaciones adicionales

- **IOC Globe Map:** mapa 3D del globo terráqueo con la geolocalización del observable (cuando aplica para IPs).
- **Force Graph 2D:** grafo de relaciones del observable con los nodos conectados en Neo4j.
- **Historial de análisis:** análisis previos del mismo observable, accesibles en la misma sesión.
- **Botón Copy / Download:** exporta el STIX bundle completo.

---

## 3. IOC Explorer — Feed de indicadores en vivo

**Ruta:** `/explore`

Vista en tiempo real de todos los indicadores de compromiso almacenados en Neo4j, con capacidades avanzadas de inspección.

### 3.1 Panel de estadísticas (header)

Cuatro contadores animados al cargar:

- **Total IOCs** — número total de indicadores en la base de datos.
- **Malicious** — IOCs con reputación `malicious` o con detecciones VirusTotal ≥ 5.
- **High Confidence** — IOCs con score de confianza ≥ 75.
- **Recent 24h** — indicadores añadidos o actualizados en las últimas 24 horas.

### 3.2 Tabla de indicadores

Cada fila representa un IOC con las siguientes columnas:

| Columna | Descripción |
|---|---|
| **Indicador** | Valor del IOC (IP, dominio, hash). Negrita si la fila está en hover. |
| **Tipos** | Pills con los tipos STIX del indicador (ej. `malicious-activity`, `anomalous-activity`). Muestra máx. 2, con contador `+N` si hay más. |
| **Confidence** | Barra de progreso + número (0–100). Rojo ≥ 75, naranja ≥ 50, gris el resto. |
| **VT** | Número de motores maliciosos de VirusTotal. Solo visible si > 0. |
| **Reputation** | Badge de CrowdSec: `MALICIOUS`, `SUSPICIOUS`, `SAFE`, `BENIGN`. Color según severidad. |
| **Country** | Código ISO del país de origen. |

El borde izquierdo de cada fila está coloreado según el nivel de amenaza (rojo → naranja → verde/gris).

### 3.3 Hover preview

Al pasar el ratón por encima de un IOC, aparece un tooltip flotante con información enriquecida:
- Ciudad, país, ASN, organización ASN.
- Score AbuseIPDB, comportamientos CrowdSec.
- Técnicas MITRE ATT&CK asociadas.
- Fechas de creación y última modificación.

### 3.4 Modal de grafo de relaciones

Al hacer clic en un IOC se abre un modal con el **grafo de relaciones** del indicador extraído de Neo4j:
- Nodos vecinos (campañas, grupos APT, malware, técnicas, vulnerabilidades).
- Navegación interactiva del grafo (zoom, arrastrar nodos).
- Detalles del nodo seleccionado en un panel lateral.

### 3.5 Secciones informativas

Debajo de la tabla, el IOC Explorer muestra:
- **Campañas activas:** lista de campañas con actor de amenaza, muestras de malware, conteo de técnicas.
- **Top Groups:** grupos APT con mayor actividad, sus aliases, arsenal de malware y técnicas asociadas.
- **IOCs recientes:** los últimos indicadores ingresados, con reputación y geolocalización rápida.

---

## 4. Dashboards de inteligencia

**Ruta:** `/dashboards` (alias de `/custom-dashboard`)

Panel de analytics completo con 8 pestañas independientes. Todos los datos provienen de consultas en tiempo real a Neo4j a través de la API FastAPI. Los gráficos y contadores se animan al cargar con GSAP.

### 4.1 IOCs + GEO

Visión general geográfica y estadística del inventario de IOCs.

- **Estadísticas:** Total IOCs · Campañas · Total ASN · Total IPs · Países · Attack Vectors.
- **Country of Origin:** gráfico de barras con los países de procedencia de los IOCs.
- **IOC Types Breakdown:** donut chart con la distribución de tipos (IP, hash, dominio, etc.).
- **IOC Hosting — Top ASN Orgs:** donut chart con las organizaciones ASN que hospedan más IOCs.
- **ASN Infrastructure Types:** barras con los tipos de infraestructura ASN (hosting, ISP, VPN, etc.).
- **IPs with Most Connections:** tabla con las IPs que tienen más relaciones en el grafo.

### 4.2 IOC Vectors

Análisis temporal de vectores de ataque.

- **Last Analyzed IPs:** tabla con las últimas IPs enriquecidas (IP, ASN, país, última actualización).
- **Correlated IPs — Last 7 Days:** IPs correlacionadas en los últimos 7 días con su patrón de ataque.

### 4.3 Intrusion Set

Inteligencia sobre grupos de amenaza.

- **Most Dangerous Groups:** tabla clasificada por número de campañas (grupo, campañas, total IOCs).
- **Known Intrusion Set Aliases:** tabla de alias conocidos de cada grupo APT.

### 4.4 IPs & Domains

Tres sub-pestañas:

**Domains & TLDs**
- Últimos dominios enriquecidos con fecha de último avistamiento.
- Distribución de TLDs (donut chart).
- Dominios que resuelven a la misma IP (infraestructura compartida).

**DNS Threat Flags**
- Contadores de dominios marcados como maliciosos por: Cloudflare, DNS4EU, UltraDNS.
- Gráfico de barras comparativo entre los tres proveedores.
- Porcentaje de flag rate por proveedor sobre el total de dominios analizados.

**Indicators**
- Distribución de tipos de indicadores (donut chart).
- Indicadores vinculados a múltiples familias de malware.

### 4.5 Techniques

Análisis de técnicas MITRE ATT&CK.

- **Most Targeted Platforms:** barras con los sistemas operativos/plataformas más atacadas.
- **Biggest Intrusion Sets — Malware Arsenal:** tabla con arsenal de herramientas por grupo.
- **Most Used Techniques:** técnicas con más actores utilizándolas.
- **Best Mitigations:** mitigaciones con mayor cobertura de técnicas.
- **Unmitigated Techniques:** técnicas activas sin mitigación conocida en la BD.

### 4.6 CVEs

Inteligencia sobre vulnerabilidades.

- **Estadísticas:** Total CVEs · KEV (Known Exploited Vulnerabilities) · Top EPSS Score · Targeted Software.
- **Highest Exploit Probability (EPSS):** tabla de CVEs con mayor probabilidad de explotación activa.
- **Attack Vector Distribution:** donut chart de vectores de ataque (Network, Local, Adjacent, Physical).
- **Known Exploited CVEs (KEV):** lista de CVEs confirmados como explotados, ordenados por CVSS.
- **Most Targeted Software:** productos con mayor número de vulnerabilidades registradas.
- **Patch References:** tabla de CVEs con URLs de parches y fixes disponibles.

### 4.7 Malware

Inteligencia sobre familias de malware.

- **Most Targeted Platforms:** donut con plataformas más atacadas por malware.
- **Top MITRE Contributors:** investigadores/organizaciones que más malware han reportado.
- **Malware Arsenal by APT Group:** tabla con las herramientas de cada grupo y tamaño del arsenal.
- **Shared Malware:** malware utilizado por múltiples grupos distintos (infraestructura compartida).
- **Malware Aliases:** tabla de nombres alternativos por los que se conoce cada familia.
- **NAIKON — Shared Techniques:** técnicas MITRE compartidas entre familias de malware.

### 4.8 Node Status

Estado interno del grafo Neo4j (útil para administración y auditoría de datos).

- **Node Type Distribution:** donut con la proporción de cada tipo de nodo (IOC, APT, Malware, etc.).
- **Relationship Type Distribution:** donut con los tipos de relaciones más frecuentes.
- **Ingestion Medium:** origen del dato por método de ingesta (Telegram, MITRE, IntelOwl, etc.).
- **Data Density:** promedio de propiedades por tipo de nodo.
- **Unconnected Nodes:** nodos sin relaciones, útiles para detectar datos incompletos o huérfanos.

---

## 5. AI Assistant — Chat CTI

**Ruta:** `/chat`

Interfaz de chat con un modelo LLM especializado en CTI y Neo4j. Dispone de **tres modos de operación** seleccionables:

### 5.1 Modo: Intrusion Set

Pensado para investigar grupos APT y sus relaciones en la base de datos local.

**Metodología:** "Exploración de Esquema Dinámico" (no asume relaciones, las descubre en tiempo real).

Protocolo en 3 pasos:
1. **LOCALIZACIÓN:** consulta inicial para encontrar el IntrusionSet y sus relaciones directas.
2. **ANÁLISIS:** basado en los resultados, decide el siguiente paso de investigación.
3. **EXTRACCIÓN:** consulta específica usando el ID STIX confirmado.

El asistente genera consultas Cypher, las explica, muestra resultados en tablas y propone consultas de seguimiento. Usa siempre IDs STIX para evitar ambigüedades entre aliases.

### 5.2 Modo: IP / Observable

Orquestador de análisis de dos niveles para un observable específico.

- **Nivel 1 — Neo4j Local:** busca el observable y sus relaciones con APTs o Malware en la BD local.
- **Nivel 2 — IntelOwl:** si no hay datos locales o se necesita enriquecimiento externo, lanza el flujo `submit → polling` a través de la API de IntelOwl. El asistente espera a que el job termine antes de generar el reporte (no inventa resultados intermedios).

Formato de respuesta: tablas para IOCs, listas para técnicas MITRE ATT&CK, notificación de envío al topic Kafka `enrichment.results`.

### 5.3 Modo: General CTI

Asistente de propósito general para consultas Neo4j y preguntas de CTI.

- Ayuda a construir consultas Cypher sobre el schema STIX 2.1 (`IntrusionSet`, `AttackPattern`, `Malware`, `Tool`, `Indicator`, `Campaign`, `Vulnerability`, `Identity`).
- Explica resultados en lenguaje natural.
- Sugiere consultas de seguimiento para profundizar en la investigación.

### 5.4 Funciones del chat

- **Historial de conversación:** los mensajes persisten en la sesión actual.
- **Copy de mensaje:** cada respuesta del asistente tiene botón para copiar al portapapeles.
- **Clear conversation:** limpia el historial y reinicia el contexto.
- **Timestamps:** cada mensaje muestra la hora de envío/recepción.

---

## 6. Graph Console — Neo4j embebido

**Ruta:** `/explorer`

Integración del **Neo4j Browser** oficial embebido en un iframe dentro de la plataforma.

### 6.1 Auto-conexión

Al cargar la página, la plataforma intenta conectarse automáticamente a Neo4j con las credenciales de solo lectura del preset `Skyfall Neo4j Read-Only`:
- URI: configurable via `NEXT_PUBLIC_NEO4J_BROWSER_URI` (default: `bolt://localhost:7687`)
- Usuario: configurable via `NEXT_PUBLIC_NEO4J_BROWSER_USER` (default: `skyfall_readonly`)

El estado de la conexión se indica con un banner:
- **Auto-login in progress...** → intentando conectar.
- **Auto-login connected.** → sesión activa.
- **Auto-login failed.** → fallo tras 25s / 80 intentos; revisar consola.

Si la auto-conexión falla, hay un botón de reintento que recarga el iframe.

### 6.2 Capacidades del browser

Una vez conectado, el Neo4j Browser embebido ofrece acceso completo a:
- **Cypher REPL:** ejecutar cualquier consulta de lectura (`MATCH`, `RETURN`, `WITH`, `UNWIND`, etc.).
- **Visualización de grafos:** los resultados con nodos y relaciones se renderizan como un grafo interactivo.
- **Visualización tabular:** alternativa a la vista de grafo para resultados tabulares.
- **Historial de consultas:** las queries ejecutadas durante la sesión quedan guardadas.
- **Exportar resultados:** descarga los resultados en formato CSV o JSON.

### 6.3 Abrir en pestaña nueva

Enlace disponible al pie de la sección para abrir el Neo4j Browser en una pestaña independiente del navegador, sin el wrapper de la plataforma.

---

## 7. Threat News — Feed de noticias

**Ruta:** `/news`

Agregador de noticias de ciberseguridad con las últimas 30 días de publicaciones.

### 7.1 Fuentes monitorizadas

| Fuente | Color identificador |
|---|---|
| BleepingComputer | Naranja rojizo |
| The Hacker News | Azul cielo |
| Krebs on Security | Verde |
| Dark Reading | Naranja |
| SecurityWeek | Púrpura |

### 7.2 Filtros disponibles

- **Búsqueda por texto libre:** filtra artículos por coincidencia en título, resumen o nombre de fuente. El campo tiene botón de limpiar.
- **Filtro por fuente:** pills para seleccionar una fuente específica o mostrar todas (`ALL SOURCES`).
- **Contador de resultados:** muestra cuántos artículos coinciden con los filtros activos.

### 7.3 Tarjeta de noticia

Cada artículo muestra:
- Badge de fuente con color identificador.
- Fecha de publicación.
- Título completo.
- Resumen (cuando está disponible).
- Enlace "READ FULL ARTICLE" que abre el artículo original en una nueva pestaña.

### 7.4 Actualización manual

Botón **REFRESH** que fuerza un cache bust en la API y descarga las últimas noticias disponibles. Útil si el feed no se ha actualizado automáticamente.

---

## 8. Sistema de temas

Disponible en **todas las páginas** mediante el botón en la barra superior (`DARK` / `LIGHT`).

- **Dark mode (por defecto):** fondo negro total (`#000000`), tipografía monoespaciada, acento rojo (#E85419), scanlines sutiles como efecto CRT.
- **Light mode:** fondo crema/arena (`#F0EFE8`), misma estructura pero con colores adaptados para lectura diurna.
- **Persistencia:** la preferencia se guarda en `localStorage` bajo la clave `skyfall-theme` y se restaura al recargar la página.
- **Alcance global:** el toggle afecta a toda la aplicación a través del `ThemeProvider` en `lib/theme.tsx`.

---

*Generado automáticamente el 2026-05-14. Actualizar si se añaden nuevas rutas o funcionalidades.*
