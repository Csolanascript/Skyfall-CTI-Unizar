def wait_for_internal(url: str, timeout: int = 30, interval: float = 1.0) -> bool:
    """
    Espera hasta que un endpoint interno responda (útil para readiness de servicios).
    Devuelve True si responde antes del timeout, False si no.
    """
    start = time.time()
    while time.time() - start < timeout:
        try:
            body = curl_internal(url)
            if body:
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False
# ============================================================================
#  Skyfall-CTI · Batería de pruebas de integración del stack
#
#  Ejecuta con:  pytest tests/test_stack.py -v
#  Desde:        /deployment (necesita docker compose corriendo)
# ============================================================================
"""
Tests de integración para verificar que todos los servicios del stack
Skyfall-CTI están operativos y se comunican correctamente.
"""
import os
import subprocess
import time

import pytest
import requests

# ── Configuración ────────────────────────────────────────────────────────────

COMPOSE_DIR = os.environ.get("COMPOSE_DIR", ".")  # Se ejecuta desde /deployment

# El nombre del proyecto lo define COMPOSE_PROJECT_NAME (env) o el nombre del
# directorio que contiene el docker-compose.yml.
_PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "deployment")
DOCKER_NETWORK = f"{_PROJECT}_skyfall_backbone"

# Credenciales de Neo4j: se leen del entorno (mismo .env que el compose).
_NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD", "skyfall2026")

# Puertos expuestos al host
PORTS = {
    #"elasticsearch": 9200,
    "neo4j_http": 7474,
    "neo4j_bolt": 7687,
    "kafka": 9092,
    "n8n": 5679,
    "kevin_api": 8001,
    "intelowl": 8002,
    "intelowl_client": 8004,
    "skyfall_api": 8005,
    "web_ui": 80,
    "kibana": 5601,
}

# Servicios que deben estar "Up" (todos)
ALL_SERVICES = [
    "kafka",
    #"elasticsearch",
    "neo4j",
    "n8n",
    "telegram-crawler",
    "dumps-crawler",
    "kevin-mongo",
    "kevin-redis",
    "kevin-api",
    "intelowl",
    "intelowl-daphne",
    "intelowl-celery-beat",
    "intelowl-celery-worker",
    "intelowl-db",
    "intelowl-redis",
    "intelowl-client",
    "consumer-neo4j",
    "skyfall-api",
    "skyfall-ui",
    "nginx-reverse-proxy",
    "kibana",
    #"elastic-agent",
]

# Workers Python sin puerto expuesto (se verifican via docker exec)
PYTHON_WORKERS = [
    "consumer-neo4j",
    "telegram-crawler",
    "dumps-crawler",
    "intelowl-client",
]


# ── Helpers ──────────────────────────────────────────────────────────────────

def docker_compose(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Ejecuta un comando docker compose en el directorio de deployment."""
    return subprocess.run(
        ["docker", "compose", *args],
        capture_output=True,
        text=True,
        cwd=COMPOSE_DIR,
        check=check,
    )


def docker_exec(service: str, *cmd: str) -> subprocess.CompletedProcess:
    """Ejecuta un comando dentro de un contenedor de servicio."""
    return docker_compose("exec", "-T", service, *cmd, check=False)


def curl_internal(url: str) -> str:
    """
    Verifica conectividad interna en la red de Docker devolviendo el CUERPO.
    """
    try:
        result = subprocess.run([
            "docker", "run", "--rm",
            "--network", DOCKER_NETWORK,
            "curlimages/curl:8.5.0", 
            "curl", "-s", url  # Eliminamos el flag -w %{http_code}
        ], capture_output=True, text=True, timeout=10)
        
        return result.stdout.strip() 
    except Exception:
        return ""

    def test_can_index_document(self):
        """Se puede indexar y buscar un documento de prueba."""
        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "--network", DOCKER_NETWORK,
                "curlimages/curl", "-s",
                "-X", "POST",
                "http://elasticsearch:9200/test-index/_doc/1",
                "-H", "Content-Type: application/json",
                "-d", '{"test": "skyfall-ci", "timestamp": "2026-02-12"}',
            ],
            capture_output=True, text=True,
        )
        assert '"result":"created"' in result.stdout or '"result":"updated"' in result.stdout

        # Leer de vuelta
        body = curl_internal("http://elasticsearch:9200/test-index/_doc/1")
        assert "skyfall-ci" in body

        # Limpiar
        subprocess.run(
            [
                "docker", "run", "--rm",
                "--network", DOCKER_NETWORK,
                "curlimages/curl", "-s",
                "-X", "DELETE",
                "http://elasticsearch:9200/test-index",
            ],
            capture_output=True, text=True,
        )


class TestNeo4j:
    """Verifica que Neo4j esté operativo."""

    @classmethod
    def setup_class(cls):
        """Espera a que Neo4j HTTP esté listo (hasta 60s)."""
        assert wait_for_internal(
            "http://neo4j:7474", timeout=60
        ), "Neo4j no arrancó en 60s"


    def test_bolt_connection(self):
        """Se puede conectar por Bolt y ejecutar un query Cypher."""
        result = docker_exec(
            "consumer-neo4j",  # tiene el driver neo4j instalado
            "python", "-c",
            (
                "from neo4j import GraphDatabase; "
                f"d = GraphDatabase.driver('bolt://neo4j:7687', auth=('neo4j','{_NEO4J_PASSWORD}')); "
                "s = d.session(); "
                "r = s.run('RETURN 1 AS n').single(); "
                "print(r['n']); "
                "s.close(); d.close()"
            ),
        )
        assert result.returncode == 0
        assert "1" in result.stdout


class TestKafka:
    """Verifica que Kafka esté operativo."""

    @classmethod
    def setup_class(cls):
        """Espera a que Kafka esté listo aceptando conexiones (hasta 30s)."""
        deadline = time.time() + 30
        while time.time() < deadline:
            r = docker_exec(
                "kafka",
                "kafka-topics", "--bootstrap-server", "localhost:9092", "--list",
            )
            if r.returncode == 0:
                return
            time.sleep(3)
        raise AssertionError("Kafka no arrancó en 30s")

    def test_broker_accessible(self):
        """El broker responde a kafka-topics --list."""
        result = docker_exec(
            "kafka",
            "kafka-topics", "--bootstrap-server", "localhost:9092", "--list",
        )
        assert result.returncode == 0

    def test_produce_consume_roundtrip(self):
        """Se puede producir y consumir un mensaje completo."""
        topic = "ci-test-roundtrip"

        # Crear topic
        docker_exec(
            "kafka",
            "kafka-topics", "--bootstrap-server", "localhost:9092",
            "--create", "--topic", topic,
            "--partitions", "1", "--replication-factor", "1",
        )

        # Producir mensaje
        docker_exec(
            "kafka",
            "bash", "-c",
            f'echo "skyfall-test-msg" | kafka-console-producer '
            f'--bootstrap-server localhost:9092 --topic {topic}',
        )
        time.sleep(3)

        # Consumir mensaje (retry con timeout extendido)
        for _ in range(3):
            result = docker_exec(
                "kafka",
                "kafka-console-consumer",
                "--bootstrap-server", "localhost:9092",
                "--topic", topic,
                "--from-beginning",
                "--timeout-ms", "10000",
            )
            if "skyfall-test-msg" in result.stdout:
                break
            time.sleep(2)
        assert "skyfall-test-msg" in result.stdout

        # Limpiar
        docker_exec(
            "kafka",
            "kafka-topics", "--bootstrap-server", "localhost:9092",
            "--delete", "--topic", topic,
        )


# ═══════════════════════════════════════════════════════════════════════════════
#  3. TESTS DE ORQUESTACIÓN (n8n)
# ═══════════════════════════════════════════════════════════════════════════════

class TestN8n:
    """Verifica la instancia de n8n."""

    def test_n8n_health(self):
        """n8n responde al health check."""
        r = requests.get(f"http://localhost:{PORTS['n8n']}/healthz", timeout=10)
        assert r.status_code == 200

    def test_n8n_data_volume(self):
        """La instancia tiene su volumen de datos montado."""
        result = docker_compose(
            "exec", "-T", "n8n",
            "ls", "/home/node/.n8n",
            check=False,
        )
        assert result.returncode == 0


# ═══════════════════════════════════════════════════════════════════════════════
#  4. TESTS DE SERVICIOS CUSTOM (Python/FastAPI)
# ═══════════════════════════════════════════════════════════════════════════════





class TestSkyfallAPI:
    """Verifica Skyfall API (FastAPI + Neo4j)."""

    def test_health(self):
        r = requests.get(f"http://localhost:{PORTS['skyfall_api']}/health", timeout=10)
        assert r.status_code == 200
        assert r.json()["service"] == "skyfall-api"

    def test_docs_available(self):
        r = requests.get(f"http://localhost:{PORTS['skyfall_api']}/docs", timeout=10)
        assert r.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════════
#  5. TESTS DE INTEL-OWL
# ═══════════════════════════════════════════════════════════════════════════════

class TestIntelOwl:
    """Verifica Intel-Owl v6.5.1 (despliegue stock: uwsgi + daphne + celery)."""

    # ── Infraestructura interna ──

    def test_postgres_accessible(self):
        """PostgreSQL acepta conexiones."""
        result = docker_exec(
            "intelowl-db",
            "pg_isready", "-U", "intelowl", "-d", "intel_owl_db",
        )
        assert result.returncode == 0

    def test_postgres_has_tables(self):
        """Las migraciones Django crearon tablas en la BD."""
        result = docker_exec(
            "intelowl-db",
            "psql", "-U", "intelowl", "-d", "intel_owl_db",
            "-tAc", "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema='public';",
        )
        assert result.returncode == 0
        count = int(result.stdout.strip())
        assert count > 30, f"Solo {count} tablas; las migraciones no se aplicaron"

    def test_redis_accessible(self):
        """Redis responde a PING."""
        result = docker_exec(
            "intelowl-redis",
            "redis-cli", "ping",
        )
        assert "PONG" in result.stdout

    # ── uWSGI / Django API ──

    def test_uwsgi_healthy(self):
        """El contenedor uwsgi pasó su health check."""
        result = docker_compose(
            "ps", "intelowl",
            "--format", "{{.Status}}",
            check=False,
        )
        assert "healthy" in result.stdout.lower()

    def test_api_responds_401(self):
        """Intel-Owl API responde 401 sin auth (señal de que funciona)."""
        r = requests.get(
            f"http://localhost:{PORTS['intelowl']}/api/",
            timeout=15,
        )
        assert r.status_code == 401

    # ── Daphne (WebSockets / ASGI) ──

    def test_daphne_healthy(self):
        """El contenedor daphne pasó su health check."""
        result = docker_compose(
            "ps", "intelowl-daphne",
            "--format", "{{.Status}}",
            check=False,
        )
        assert "healthy" in result.stdout.lower()

    # ── Celery Beat (scheduler) ──

    def test_celery_beat_alive(self):
        """El scheduler Celery Beat está corriendo."""
        result = docker_compose(
            "ps", "intelowl-celery-beat",
            "--format", "{{.Status}}",
            check=False,
        )
        assert "Up" in result.stdout

    def test_celery_beat_connected_to_broker(self):
        """Celery Beat se conectó al broker Redis."""
        result = docker_compose("logs", "intelowl-celery-beat", check=False)
        assert "redis://intelowl-redis:6379/1" in result.stdout + result.stderr

    # ── Celery Worker Default ──

    def test_celery_worker_alive(self):
        """El worker Celery Default está corriendo."""
        result = docker_compose(
            "ps", "intelowl-celery-worker",
            "--format", "{{.Status}}",
            check=False,
        )
        assert "Up" in result.stdout

    def test_celery_worker_queues(self):
        """El worker está suscrito a las colas default, broadcast y config."""
        result = docker_compose("logs", "intelowl-celery-worker", check=False)
        combined = result.stdout + result.stderr
        for queue in ["default", "broadcast", "config"]:
            assert queue in combined, (
                f"Cola '{queue}' no encontrada en logs del worker"
            )




class TestIntelOwlClient:
    """Verifica el cliente asíncrono de Intel-Owl (Python/FastAPI)."""

    @classmethod
    def setup_class(cls):
        """Espera a que intelowl-client arranque (hasta 60s)."""
        assert wait_for_internal(
            "http://intelowl-client:8000/health", timeout=60
        ), "intelowl-client no arrancó en 60s"

    def test_health(self):
        """El endpoint /health responde OK."""
        r = requests.get(f"http://localhost:{PORTS['intelowl_client']}/health", timeout=10)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert data["service"] == "intelowl-client"

    def test_health_internal(self):
        """Responde al health desde la red backbone."""
        body = curl_internal("http://intelowl-client:8000/health")
        assert "intelowl-client" in body

    def test_docs_available(self):
        """La documentación OpenAPI está accesible."""
        r = requests.get(f"http://localhost:{PORTS['intelowl_client']}/docs", timeout=10)
        assert r.status_code == 200

    def test_analyze_endpoint_rejects_empty(self):
        """El endpoint /analyze rechaza peticiones sin observable."""
        r = requests.post(
            f"http://localhost:{PORTS['intelowl_client']}/analyze",
            json={},
            timeout=10,
        )
        assert r.status_code == 422  # Validation error

    def test_batch_endpoint_exists(self):
        """El endpoint /analyze/batch está registrado."""
        r = requests.post(
            f"http://localhost:{PORTS['intelowl_client']}/analyze/batch",
            json={"observables": []},
            timeout=10,
        )
        # Lista vacía → respuesta vacía pero 200
        assert r.status_code == 200
        assert r.json() == []

    def test_has_pyintelowl(self):
        """La dependencia pyintelowl está instalada."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c", "from pyintelowl import IntelOwl; print('ok')",
        )
        assert result.returncode == 0
        assert "ok" in result.stdout

    def test_has_uvloop(self):
        """uvloop está instalado (rendimiento)."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c", "import uvloop; print('ok')",
        )
        assert result.returncode == 0
        assert "ok" in result.stdout

    def test_has_stix2(self):
        """La dependencia stix2 está instalada."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c", "import stix2; print('ok')",
        )
        assert result.returncode == 0
        assert "ok" in result.stdout

    def test_stix_converter_importable(self):
        """El módulo stix_converter es importable dentro del contenedor."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c",
            "from stix_converter import job_to_stix_bundle; print('ok')",
        )
        assert result.returncode == 0
        assert "ok" in result.stdout

    def test_stix_conversion_produces_valid_bundle(self):
        """La conversión STIX genera un bundle válido con un job simulado."""
        code = """
import json
from stix_converter import job_to_stix_bundle
job = {
    "id": 999,
    "observable_name": "8.8.8.8",
    "observable_classification": "ip",
    "status": "reported_without_fails",
    "tlp": "AMBER",
    "received_request_time": "2025-01-01T00:00:00Z",
    "finished_analysis_time": "2025-01-01T00:00:05Z",
    "process_time": 5.0,
    "analyzer_reports": [
        {
            "name": "AbuseIPDB",
            "status": "SUCCESS",
            "report": {"abuse_confidence_score": 0},
            "errors": [],
            "process_time": 1.2,
            "start_time": "2025-01-01T00:00:01Z",
            "end_time": "2025-01-01T00:00:02Z",
            "type": "analyzer"
        }
    ]
}
bundle = job_to_stix_bundle(job)
assert bundle["type"] == "bundle"
assert bundle["id"].startswith("bundle--")
types = {o["type"] for o in bundle["objects"]}
assert "identity" in types
assert "indicator" in types
assert "report" in types
assert "note" in types
assert "ipv4-addr" in types
assert "relationship" in types
print("stix_ok")
"""
        result = docker_exec("intelowl-client", "python", "-c", code)
        assert result.returncode == 0, f"STIX conversion failed: {result.stderr}"
        assert "stix_ok" in result.stdout

    def test_stix_conversion_malicious_detection(self):
        """Detecta maliciosidad via CloudFlare_Malicious_Detector y verifica Sighting + indicador malicious-activity."""
        code = """
import json
from stix_converter import job_to_stix_bundle
job = {
    "id": 1000,
    "observable_name": "evil.example.com",
    "observable_classification": "domain",
    "status": "reported_without_fails",
    "tlp": "RED",
    "received_request_time": "2025-01-01T00:00:00Z",
    "finished_analysis_time": "2025-01-01T00:00:05Z",
    "process_time": 5.0,
    "analyzer_reports": [
        {
            "name": "CloudFlare_Malicious_Detector",
            "status": "SUCCESS",
            "report": {"malicious": True},
            "errors": [],
            "process_time": 2.0,
            "type": "analyzer"
        }
    ]
}
bundle = job_to_stix_bundle(job)
types = [o["type"] for o in bundle["objects"]]
assert "sighting" in types, f"No sighting object found. Types: {types}"
rel_types = [o["relationship_type"] for o in bundle["objects"] if o["type"] == "relationship"]
assert "based-on" in rel_types, f"No 'based-on' relationship. Rels: {rel_types}"
indicator = [o for o in bundle["objects"] if o["type"] == "indicator"][0]
assert "malicious-activity" in indicator.get("indicator_types", []), f"indicator_types: {indicator.get('indicator_types')}"
print("malicious_ok")
"""
        result = docker_exec("intelowl-client", "python", "-c", code)
        assert result.returncode == 0, f"Malicious detection failed: {result.stderr}"
        assert "malicious_ok" in result.stdout

    def test_stix_output_env_var(self):
        """La variable STIX_OUTPUT está configurada en el contenedor."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c",
            "import os; print(os.getenv('STIX_OUTPUT', 'unset'))",
        )
        assert result.returncode == 0
        assert result.stdout.strip() == "true"


# ═══════════════════════════════════════════════════════════════════════════════
#  6. TESTS DE WORKERS PYTHON
# ═══════════════════════════════════════════════════════════════════════════════

class TestPythonWorkers:
    """Verifica que los workers Python están vivos."""

    @pytest.mark.parametrize("service", PYTHON_WORKERS)
    def test_worker_alive(self, service: str):
        """El worker responde a un exec de Python."""
        result = docker_exec(service, "python", "-c", "print('alive')")
        assert result.returncode == 0
        assert "alive" in result.stdout

    @pytest.mark.parametrize("service", PYTHON_WORKERS)
    def test_worker_has_dependencies(self, service: str):
        """Las dependencias pip están instaladas."""
        result = docker_exec(service, "pip", "list", "--format=columns")
        assert result.returncode == 0


# ═══════════════════════════════════════════════════════════════════════════════
#  7. TESTS DE UI
# ═══════════════════════════════════════════════════════════════════════════════

class TestWebUI:
    """Verifica la UI expuesta por el proxy nginx."""

    def test_serves_html(self):
        """El proxy nginx sirve la página de Next.js."""
        r = requests.get(f"http://localhost:{PORTS['web_ui']}", timeout=10)
        assert r.status_code == 200
        assert "Skyfall" in r.text or "Threat Intelligence" in r.text

    def test_nginx_running(self):
        """El proceso nginx del reverse proxy está activo."""
        result = docker_exec("nginx-reverse-proxy", "nginx", "-t")
        assert result.returncode == 0


# ═══════════════════════════════════════════════════════════════════════════════
#  8. TESTS DE CONECTIVIDAD INTER-SERVICIO
# ═══════════════════════════════════════════════════════════════════════════════

class TestNetworkConnectivity:
    """
    Verifica que los servicios pueden comunicarse entre sí
    a través de las redes Docker definidas.
    """

    def test_n8n_reaches_kafka(self):
        """n8n puede resolver el DNS de Kafka en backbone."""
        result = docker_exec(
            "n8n",
            "wget", "-q", "-O", "-", "--timeout=5",
            "http://kafka:29092",
        )
        # Kafka no responde HTTP en el puerto binario, pero si resuelve
        # el DNS y conecta, wget fallará con error de protocolo, no de DNS
        # Suficiente verificar que no sea error de resolución
        combined = result.stdout + result.stderr
        assert "Resolving kafka" not in combined or "failed" not in combined.lower()

    def test_intelowl_client_reaches_intelowl(self):
        """intelowl-client puede alcanzar Intel-Owl API."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c",
            "import urllib.request, urllib.error\n"
            "try:\n"
            "    urllib.request.urlopen('http://intelowl:8001/api/')\n"
            "except urllib.error.HTTPError as e:\n"
            "    print(e.code)\n"
            "except Exception as e:\n"
            "    print('ERR', e)\n",
        )
        combined = result.stdout + result.stderr
        assert "401" in combined or "200" in combined

    def test_intelowl_client_reaches_kafka(self):
        """intelowl-client puede conectar a Kafka."""
        result = docker_exec(
            "intelowl-client",
            "python", "-c",
            "from confluent_kafka import Producer; "
            "p = Producer({'bootstrap.servers': 'kafka:29092'}); "
            "p.flush(timeout=5); "
            "print('ok')",
        )
        assert result.returncode == 0
        assert "ok" in result.stdout

    def test_skyfall_api_reaches_neo4j(self):
        """skyfall-api puede alcanzar Neo4j."""
        result = docker_exec(
            "skyfall-api",
            "python", "-c",
            "import urllib.request; "
            "r = urllib.request.urlopen('http://neo4j:7474'); "
            "print(r.read().decode())",
        )
        assert "neo4j_version" in result.stdout


    def test_consumer_neo4j_reaches_neo4j(self):
        """consumer-neo4j puede conectar a Neo4j."""
        result = docker_exec(
            "consumer-neo4j",
            "python", "-c",
            "from neo4j import GraphDatabase; "
            f"d = GraphDatabase.driver('bolt://neo4j:7687', auth=('neo4j','{_NEO4J_PASSWORD}')); "
            "s = d.session(); "
            "r = s.run('RETURN 42 AS n').single(); "
            "print(r['n']); "
            "s.close(); d.close()",
        )
        assert "42" in result.stdout

    def test_backbone_is_internal(self):
        """
        Los servicios en skyfall_backbone no deberían tener salida a internet.
        Verificamos que un contenedor solo-backbone no resuelve DNS externo.
        """
        # intelowl-db está SOLO en backbone
        result = docker_exec(
            "intelowl-db",
            "sh", "-c",
            "ping -c 1 -W 2 google.com 2>&1 || echo 'NO_INTERNET'",
        )
        combined = result.stdout + result.stderr
        # Debe fallar: sin gateway, no hay salida
        assert "NO_INTERNET" in combined or "bad address" in combined or "unreachable" in combined


# ═══════════════════════════════════════════════════════════════════════════════
#  9. TESTS DE MITRE ATT&CK INGESTOR
# ═══════════════════════════════════════════════════════════════════════════════

class TestMitreIngestor:
    """
    Verifica que el contenedor mitre-ingestor se ejecutó correctamente:
    descargó los datos de MITRE ATT&CK, los validó con stix2 y los
    produjo en el topic stix.mitre de Kafka.
    """

    # def test_container_exited_successfully(self):
    #     """mitre-ingestor terminó con exit code 0 (ingesta completada)."""
    #     result = docker_compose(
    #         "ps", "-a", "mitre-ingestor",
    #         "--format", "{{.Status}}",
    #     )
    #     status = result.stdout.strip().lower()
    #     assert "exited (0)" in status, (
    #         f"mitre-ingestor no terminó limpiamente: {result.stdout.strip()}"
    #     )

    # def test_logs_show_completion(self):
    #     """Los logs confirman que la ingesta se completó."""
    #     result = docker_compose("logs", "mitre-ingestor", check=False)
    #     combined = result.stdout + result.stderr
    #     assert "Ingesta completada" in combined, (
    #         "No se encontró mensaje de finalización en los logs"
    #     )

    # def test_logs_show_enterprise_domain(self):
    #     """Se descargó el dominio enterprise-attack."""
    #     result = docker_compose("logs", "mitre-ingestor", check=False)
    #     combined = result.stdout + result.stderr
    #     assert "enterprise-attack" in combined

    # def test_logs_show_validation_ok(self):
    #     """La validación con stix2.MemoryStore pasó correctamente."""
    #     result = docker_compose("logs", "mitre-ingestor", check=False)
    #     combined = result.stdout + result.stderr
    #     assert "Validación" in combined and "OK" in combined, (
    #         "No se encontró confirmación de validación STIX en los logs"
    #     )

    # def test_bundle_file_written(self):
    #     """El JSON consolidado debe existir en el volumen compartido."""
    #     # usamos un contenedor temporal para inspeccionar el volumen
    #     result = subprocess.run(
    #         [
    #             "docker", "run", "--rm",
    #             "-v", f"{_PROJECT}_mitre_staging:/data",
    #             "busybox", "ls", "/data",
    #         ],
    #         capture_output=True, text=True,
    #     )
    #     assert "mitre_bundle.json" in result.stdout, (
    #         "El archivo mitre_bundle.json no apareció en el volumen"
    #     )




# ═══════════════════════════════════════════════════════════════════════════════
#  10. TESTS DE RESILIENCIA BÁSICA
# ═══════════════════════════════════════════════════════════════════════════════

class TestResilience:
    """
    Verifica comportamiento básico de resiliencia:
    los workers sobreviven a reinicios cortos de dependencias.
    """




