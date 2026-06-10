FROM python:3.12-slim

# Directorio de trabajo
WORKDIR /runner

# Instalamos git para que el runner pueda sincronizar el repo
# Añadimos iputils-ping por si necesitas depurar red en el futuro
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ca-certificates \
       git \
    && rm -rf /var/lib/apt/lists/*

# Instalamos las dependencias base que el runner necesita para arrancar
# (requests es necesaria para bajar los feeds)
RUN pip install --no-cache-dir requests stix2 geoip2

# Copiamos el script del runner
COPY run_feeds2stix.py /runner/run_feeds2stix.py

# IMPORTANTE: 
# Si el archivo JSON ya lo tienes localmente y quieres que vaya DENTRO de la imagen:
# COPY threatview_domain_enriched.json /runner/threatview_domain_enriched.json

# Definimos las variables de entorno por defecto
ENV FEEDS2STIX_REPO_DIR=/feeds2stix
ENV FEEDS2STIX_OUTPUTS_DIR=/feeds2stix/outputs
ENV FEEDS2STIX_ENABLED=true

# Creamos el punto de montaje para el volumen del repositorio
RUN mkdir -p /feeds2stix

# Comando de ejecución
CMD ["python", "/runner/run_feeds2stix.py"]