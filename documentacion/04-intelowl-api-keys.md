# 04 — IntelOwl y rotación de API keys

IntelOwl es el motor de **enriquecimiento** de la plataforma: recibe observables
(IPs, hashes, dominios, URLs) y ejecuta analizadores/playbooks contra fuentes de
reputación. Skyfall lo consume a través de una **API key** (token de 40 caracteres
hexadecimales) que debe estar sincronizada en varios sitios.

---

## 1. Cómo está montado IntelOwl aquí

Es un despliegue **stock de IntelOwl v6.5.1** en modo desarrollo (sin el nginx
oficial; la API se expone directamente). Sus contenedores:

| Contenedor | Rol |
|---|---|
| `intelowl` | API Django/uWSGI. En modo `DJANGO_TEST_SERVER=True` + `DEBUG=True` arranca con `runserver` y **crea automáticamente el superusuario `admin`/`admin`** |
| `intelowl-db` | PostgreSQL 16 (jobs, reportes, tokens) |
| `intelowl-redis` | Broker Celery + WebSockets |
| `intelowl-daphne` | ASGI / WebSockets |
| `intelowl-celery-beat` | Scheduler periódico (playbooks/ingestors) |
| `intelowl-celery-worker` | Ejecuta los analizadores |

- **UI / API de IntelOwl:** http://localhost:8002 (login `admin` / `admin`)
- **Admin de Django:** http://localhost:8002/admin/
- Skyfall NO habla con IntelOwl directamente, sino a través de `intelowl-client`
  (http://localhost:8004), que es quien usa la API key.

---

## 2. Quién usa la API key (`INTELOWL_API_KEY`)

La misma key vive en `deployment/.env` y la consumen **cuatro** servicios:

| Servicio | Para qué |
|---|---|
| `intelowl-client` | Cliente async principal (todas las peticiones de enriquecimiento) |
| `skyfall-api` | Estado de integraciones / disparo de análisis desde la UI |
| `dumps-crawler` | Enriquece los IOCs scrapeados antes de mandarlos a Kafka |
| `n8n` | Nodos de enriquecimiento en los pipelines OSINT |

> Si la key está mal/vacía, `intelowl-client` registra:
> `INTELOWL_API_KEY no configurada — todas las peticiones fallarán con 401`.
> Ese es el síntoma típico de una key desincronizada.

---

## 3. Rotar la API key POR LA UI (procedimiento recomendado)

Rotar = generar una key nueva, invalidar la antigua y propagarla. Tres pasos:
**(A) generar en la UI → (B) ponerla en el `.env` → (C) reiniciar los 4 servicios.**

### Paso A — Generar la nueva key desde la interfaz

**Opción A1 — GUI de IntelOwl** (http://localhost:8002):
1. Inicia sesión como `admin` / `admin`.
2. Abre el menú de usuario (arriba a la derecha) → **"API Access / Sessions"**.
3. Pulsa **"Generate"** (o **"Regenerate"** si ya existía una). Al regenerar, la
   key anterior queda invalidada de inmediato.
4. **Copia la key** (cadena de 40 caracteres hex). Solo se muestra una vez.

**Opción A2 — Admin de Django** (http://localhost:8002/admin/) — siempre disponible:
1. Inicia sesión como `admin` / `admin`.
2. Ve a la sección de **Tokens** (auth token).
3. Para **rotar**: borra el token existente del usuario `admin` y crea uno nuevo
   (botón *Add*, selecciona el usuario `admin`, guarda).
4. Copia el valor del token (40 hex).

> Ambas vías producen el mismo tipo de token. Si en tu versión de la UI no ves la
> página de API Access, usa el admin de Django (A2) o el método CLI (sección 5).

### Paso B — Escribir la key en el `.env`

Edita `deployment/.env` y sustituye la línea:

```dotenv
INTELOWL_API_KEY=<pega_aqui_la_nueva_key_de_40_hex>
```

### Paso C — Propagar a los servicios que la usan

`restart` no relee el `.env`; hay que **recrear** los contenedores:

```bash
docker compose -f deployment/docker-compose.yml up -d --no-deps --force-recreate \
  intelowl-client dumps-crawler n8n skyfall-api
```

### Paso D — Verificar

```bash
# 1) El cliente ya NO debe quejarse de la key:
docker compose -f deployment/docker-compose.yml logs --tail=30 intelowl-client

# 2) Prueba de extremo a extremo desde la UI:
#    http://localhost  → IOC Analysis Engine → analiza una IP (p. ej. 8.8.8.8)
#    Debe devolver enriquecimiento sin error 401.
```

---

## 4. Rotación de OTRAS credenciales (resumen)

Mismo patrón siempre: **cambiar en `.env` → recrear los servicios que la usan**.

| Credencial | Dónde se genera | Servicios a recrear |
|---|---|---|
| `INTELOWL_API_KEY` | UI/admin de IntelOwl (este doc) | `intelowl-client dumps-crawler n8n skyfall-api` |
| `NEO4J_PASSWORD` + `NEO4J_AUTH` | Neo4j Browser / `.env` | `neo4j skyfall-api consumer-neo4j mcp-neo4j-bridge telegram-crawler` |
| `MCP_NEO4J_TOKEN` / `MCP_FETCH_TOKEN` | `openssl rand -hex 32` | `mcp-gateway` |
| `GITHUB_TOKEN`, `OTX_API_KEY`, `GROK_API_KEY`, `NVD_API_KEY` | Sus respectivos portales | el servicio que la consume |

> ⚠️ **No rotes `N8N_ENCRYPTION_KEY`** si ya hay credenciales guardadas en n8n:
> esa clave las descifra; al cambiarla, **se pierden todas**.
> ⚠️ Cambiar `NEO4J_PASSWORD` con datos ya existentes requiere también cambiar la
> contraseña dentro de Neo4j (no solo en `.env`), o el grafo no arrancará.

---

## 5. Método CLI (rápido, para automatizar o si la UI falla)

Genera/rota el token del usuario `admin` por línea de comandos:

```bash
docker exec intelowl python3 manage.py drf_create_token admin
# → imprime el token de 40 hex (lo crea si no existe; si existe, lo devuelve)
```

Para **forzar** una key nueva (invalidando la anterior), bórrala primero:

```bash
docker exec -ti intelowl python3 manage.py shell -c \
 "from rest_framework.authtoken.models import Token; \
  from django.contrib.auth import get_user_model; \
  Token.objects.filter(user__username='admin').delete()"
docker exec intelowl python3 manage.py drf_create_token admin
```

Luego sigue los **pasos B, C y D** de la sección 3 para propagarla.

> El `setup.sh` hace exactamente esto en el primer arranque: obtiene el token con
> `drf_create_token admin`, lo escribe en `.env` y recrea los servicios.

---

## 6. Crear usuarios adicionales de IntelOwl

```bash
docker exec -ti intelowl python3 manage.py createsuperuser
# y su token:
docker exec intelowl python3 manage.py drf_create_token <username>
```
