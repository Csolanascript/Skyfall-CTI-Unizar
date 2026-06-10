import os
import subprocess
import sys
import time
import shutil
from pathlib import Path


def _as_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "y", "on")


REPO_DIR = Path(os.getenv("FEEDS2STIX_REPO_DIR", "/feeds2stix"))
OUTPUTS_DIR = Path(os.getenv("FEEDS2STIX_OUTPUTS_DIR", str(REPO_DIR / "outputs")))
PROCESSOR_GLOB = os.getenv("FEEDS2STIX_PROCESSOR_GLOB", "processors/**/*.py")
RUN_ONCE = _as_bool(os.getenv("FEEDS2STIX_RUN_ONCE", "false"))
POLL_SECONDS = int(os.getenv("FEEDS2STIX_POLL_SECONDS", "21600"))
INSTALL_REQUIREMENTS = _as_bool(os.getenv("FEEDS2STIX_INSTALL_REQUIREMENTS", "true"), True)
INSTALL_TEST_REQUIREMENTS = _as_bool(os.getenv("FEEDS2STIX_INSTALL_TEST_REQUIREMENTS", "false"), False)
PROCESSOR_TIMEOUT_SECONDS = int(os.getenv("FEEDS2STIX_PROCESSOR_TIMEOUT_SECONDS", "0"))
FIRST_PROCESSOR_TIMEOUT_SECONDS = int(os.getenv("FIRST_PROCESSOR_TIMEOUT_SECONDS", "360"))
FEEDS2STIX_GIT_URL = os.getenv("FEEDS2STIX_GIT_URL", "https://github.com/Csolanascript/feeds2stix")
FEEDS2STIX_GIT_BRANCH = os.getenv("FEEDS2STIX_GIT_BRANCH", "main")
FEEDS2STIX_GIT_PULL = _as_bool(os.getenv("FEEDS2STIX_GIT_PULL", "true"), True)
FEEDS2STIX_ENABLED = _as_bool(os.getenv("FEEDS2STIX_ENABLED", "false"), False)
FEEDS2STIX_ENABLE_CHECK_SECONDS = int(os.getenv("FEEDS2STIX_ENABLE_CHECK_SECONDS", "30"))


def _log(msg: str) -> None:
    print(msg, flush=True)


def _is_enabled() -> bool:
    return _as_bool(os.getenv("FEEDS2STIX_ENABLED", "false"), False)


def _run(cmd: list[str], cwd: Path, env: dict[str, str], timeout: int = 0) -> int:
    _log(f"[feeds2stix-runner] $ {' '.join(cmd)}")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            check=False,
            timeout=(timeout if timeout > 0 else None),
        )
        return proc.returncode
    except subprocess.TimeoutExpired:
        _log(f"[feeds2stix-runner] TIMEOUT ({timeout}s): {' '.join(cmd)}")
        return 124


def _discover_processors(repo_dir: Path) -> list[Path]:
    scripts: list[Path] = []
    for path in sorted(repo_dir.glob(PROCESSOR_GLOB)):
        if not path.is_file() or path.suffix != ".py":
            continue

        try:
            rel = path.relative_to(repo_dir)
        except Exception:
            continue

        if "__pycache__" in path.parts:
            continue
        if path.name == "__init__.py":
            continue
        if not rel.parts or rel.parts[0] != "processors":
            continue

        # Regla práctica: script ejecutable principal = mismo nombre que carpeta
        if path.stem != path.parent.name:
            continue

        scripts.append(path)

    return scripts


def _sync_repo(repo_dir: Path) -> None:
    env = dict(os.environ)
    env.setdefault("GIT_TERMINAL_PROMPT", "0")

    git_dir = repo_dir / ".git"
    if not git_dir.exists():
        if not FEEDS2STIX_GIT_URL:
            raise FileNotFoundError(
                f"No existe repo local en {repo_dir} y FEEDS2STIX_GIT_URL está vacío"
            )

        repo_dir.mkdir(parents=True, exist_ok=True)
        _log(f"[feeds2stix-runner] Inicializando repo git en carpeta existente: {repo_dir}")

        rc = _run(["git", "init"], repo_dir, env)
        if rc != 0:
            raise RuntimeError(f"No se pudo inicializar git en {repo_dir} (exit={rc})")

        _run(["git", "remote", "remove", "origin"], repo_dir, env)
        rc = _run(["git", "remote", "add", "origin", FEEDS2STIX_GIT_URL], repo_dir, env)
        if rc != 0:
            raise RuntimeError(f"No se pudo configurar remote origin ({FEEDS2STIX_GIT_URL})")

        rc = _run(["git", "fetch", "--depth", "1", "origin", FEEDS2STIX_GIT_BRANCH], repo_dir, env)
        if rc != 0:
            raise RuntimeError(f"No se pudo hacer fetch de {FEEDS2STIX_GIT_BRANCH} en {repo_dir}")

        rc = _run(["git", "checkout", "-B", FEEDS2STIX_GIT_BRANCH, "FETCH_HEAD"], repo_dir, env)
        if rc != 0:
            raise RuntimeError(f"No se pudo hacer checkout de {FEEDS2STIX_GIT_BRANCH} en {repo_dir}")
        return

    if not FEEDS2STIX_GIT_PULL:
        return

    _log(f"[feeds2stix-runner] Actualizando repo en {repo_dir} (branch={FEEDS2STIX_GIT_BRANCH})")
    _run(["git", "fetch", "origin", FEEDS2STIX_GIT_BRANCH], repo_dir, env)
    _run(["git", "checkout", FEEDS2STIX_GIT_BRANCH], repo_dir, env)
    _run(["git", "pull", "--ff-only", "origin", FEEDS2STIX_GIT_BRANCH], repo_dir, env)


def _install_deps(repo_dir: Path, env: dict[str, str]) -> None:
    req = repo_dir / "requirements.txt"
    tests_req = repo_dir / "tests" / "requirements.txt"

    if INSTALL_REQUIREMENTS and req.exists():
        rc = _run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r", str(req)], repo_dir, env)
        if rc != 0:
            raise RuntimeError(f"Error instalando requirements ({req})")

    if INSTALL_TEST_REQUIREMENTS and tests_req.exists():
        rc = _run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r", str(tests_req)], repo_dir, env)
        if rc != 0:
            raise RuntimeError(f"Error instalando test requirements ({tests_req})")


def _run_cycle(repo_dir: Path) -> tuple[int, int]:
    env = dict(os.environ)
    env["PYTHONPATH"] = "."

    processors = _discover_processors(repo_dir)
    _log(f"[feeds2stix-runner] Procesadores detectados: {len(processors)}")

    ok = 0
    fail = 0
    for idx, script in enumerate(processors):
        # --- LÓGICA ESPECIAL PARA THREATVIEW DOMAIN ---
        # Si el script es el de dominios, no lo ejecutamos, solo copiamos el archivo
        if "threatview_domain" in script.name or "threatview_domain" in str(script.parent):
            _log(f"[feeds2stix-runner] >>> MODO BYPASS: Copiando archivo pre-enriquecido para {script.name}")
            
            # 1. Definir dónde está el archivo origen (asumimos raíz del repo o carpeta del procesador)
            source_file = repo_dir / "threatview_domain_enriched.json"
            if not source_file.exists():
                source_file = script.parent / "threatview_domain_enriched.json"
            
            # 2. Definir destino (Estructura que espera el Ingestor de Neo4j)
            # El volumen de salida es OUTPUTS_DIR (definido arriba en tu script)
            dest_dir = OUTPUTS_DIR / "threatview_domain" / "bundles"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest_file = dest_dir / "threatview_domain_enriched.json"

            try:
                if source_file.exists():
                    shutil.copy2(source_file, dest_file)
                    _log(f"[feeds2stix-runner] COPIA EXITOSA: {source_file} -> {dest_file}")
                    ok += 1
                else:
                    _log(f"[feeds2stix-runner] ERROR: No se encontró el archivo origen en {source_file}")
                    fail += 1
            except Exception as e:
                _log(f"[feeds2stix-runner] ERROR al copiar archivo: {e}")
                fail += 1
            
            continue # IMPORTANTE: Saltamos al siguiente procesador sin ejecutar el actual
        
        # --- EJECUCIÓN NORMAL PARA EL RESTO DE PROCESADORES ---
        timeout = PROCESSOR_TIMEOUT_SECONDS
        if idx == 0 and FIRST_PROCESSOR_TIMEOUT_SECONDS > 0:
            timeout = FIRST_PROCESSOR_TIMEOUT_SECONDS
            _log(f"[feeds2stix-runner] Timeout primer processor: {timeout}s ({script})")

        rc = _run([sys.executable, str(script)], repo_dir, env, timeout)
        if rc == 0:
            ok += 1
        else:
            fail += 1
            _log(f"[feeds2stix-runner] ERROR en {script} (exit={rc})")

    _log(f"[feeds2stix-runner] Ciclo completado. OK={ok} FAIL={fail}")
    return ok, fail


def main() -> None:
    _log(f"[feeds2stix-runner] Repo target: {REPO_DIR}")
    _log(f"[feeds2stix-runner] Git URL: {FEEDS2STIX_GIT_URL}")
    _log(f"[feeds2stix-runner] Git branch: {FEEDS2STIX_GIT_BRANCH}")
    _log(f"[feeds2stix-runner] Outputs: {OUTPUTS_DIR}")
    _log(f"[feeds2stix-runner] Processor glob: {PROCESSOR_GLOB}")
    _log(f"[feeds2stix-runner] FEEDS2STIX_ENABLED (inicio): {FEEDS2STIX_ENABLED}")

    cycle = 1
    while True:
        if not _is_enabled():
            _log("[feeds2stix-runner] Runner deshabilitado (FEEDS2STIX_ENABLED=false). Esperando activación manual...")
            while not _is_enabled():
                time.sleep(max(FEEDS2STIX_ENABLE_CHECK_SECONDS, 5))
            _log("[feeds2stix-runner] Runner habilitado. Iniciando ejecución.")

        _sync_repo(REPO_DIR)
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

        env = dict(os.environ)
        env["PYTHONPATH"] = "."
        _install_deps(REPO_DIR, env)

        _log(f"[feeds2stix-runner] Iniciando ciclo {cycle}")
        _run_cycle(REPO_DIR)

        if RUN_ONCE:
            _log("[feeds2stix-runner] FEEDS2STIX_RUN_ONCE=true, saliendo.")
            return

        _log(f"[feeds2stix-runner] Esperando {POLL_SECONDS}s para siguiente ciclo...")
        time.sleep(max(POLL_SECONDS, 60))
        cycle += 1


if __name__ == "__main__":
    main()
