#!/usr/bin/env bash
# Generates a self-signed TLS certificate for Skyfall CTI.
# Usage: bash gen-ssl.sh [IP_OR_HOSTNAME]
#   e.g. bash gen-ssl.sh zgv-socciber01
#   e.g. bash gen-ssl.sh 10.120.5.90

set -euo pipefail

HOST="${1:-localhost}"
SSL_DIR="$(dirname "$0")/ssl"

mkdir -p "$SSL_DIR"

# If the argument looks like an IPv4 address, add it as an IP SAN only
if [[ "$HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  SAN="IP:${HOST},DNS:localhost"
else
  # It's a hostname: try to resolve it so both DNS and IP SANs are included
  RESOLVED_IP=$(getent hosts "$HOST" 2>/dev/null | awk '{print $1}' | head -1)
  if [[ -n "$RESOLVED_IP" ]]; then
    SAN="DNS:${HOST},IP:${RESOLVED_IP},DNS:localhost"
    echo "Resolved: ${HOST} → ${RESOLVED_IP}"
  else
    SAN="DNS:${HOST},DNS:localhost"
  fi
fi

echo "SAN: ${SAN}"

openssl req -x509 -nodes -days 3650 -newkey rsa:4096 \
  -keyout "$SSL_DIR/skyfall.key" \
  -out    "$SSL_DIR/skyfall.crt" \
  -subj   "/CN=${HOST}/O=Skyfall-CTI/C=ES" \
  -addext "subjectAltName=${SAN}"

chmod 600 "$SSL_DIR/skyfall.key"
chmod 644 "$SSL_DIR/skyfall.crt"

echo ""
echo "Certificate generated in $SSL_DIR"
echo "  Cert : skyfall.crt  (valid 10 years)"
echo "  Key  : skyfall.key"
echo ""
echo "To avoid browser warnings, import skyfall.crt as a trusted CA in your OS or browser."
