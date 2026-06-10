# Skyfall-CTI · MCP Neo4j Bridge
# Envuelve mcp-neo4j-cypher (STDIO) como endpoint SSE para Bifrost corporativo
FROM python:3.12-slim
RUN pip install --no-cache-dir mcp-proxy mcp-neo4j-cypher
CMD ["mcp-proxy", "--host", "0.0.0.0", "--port", "9001", "--pass-environment", "--", "mcp-neo4j-cypher"]
