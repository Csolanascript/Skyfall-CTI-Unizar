# Skyfall-CTI · MCP Fetch Bridge
# Envuelve mcp-server-fetch (STDIO) como endpoint SSE para Bifrost corporativo
FROM python:3.12-slim
RUN pip install --no-cache-dir mcp-proxy mcp-server-fetch
CMD ["mcp-proxy", "--host", "0.0.0.0", "--port", "9002", "--", "python", "-m", "mcp_server_fetch"]
