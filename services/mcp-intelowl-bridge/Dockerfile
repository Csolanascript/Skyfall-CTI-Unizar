# Skyfall-CTI · MCP IntelOwl Bridge
# Expone herramientas MCP de análisis de observables (IP/dominio/hash/URL)
# delegando en intelowl-client:8000 con polling interno hasta 30 s.
FROM python:3.12-slim
RUN pip install --no-cache-dir mcp-proxy mcp httpx
COPY server.py /app/server.py
WORKDIR /app
CMD ["mcp-proxy", "--host", "0.0.0.0", "--port", "9002", "--", "python", "server.py"]
