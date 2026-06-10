#!/usr/bin/env bash
# Diagnóstico aislado del push a OpenCTI.
# Crea UN indicator mínimo sin código intermedio. Si falla: problema en OpenCTI.
# Si funciona: el problema está en cómo lo llama nuestro código.

set -euo pipefail

# --- cargar .env desde el directorio del script ---
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "$SCRIPT_DIR/.env" ]]; then
  set -o allexport
  source "$SCRIPT_DIR/.env"
  set +o allexport
fi

URL="${OPENCTI_URL:?Falta OPENCTI_URL}"
TOKEN="${OPENCTI_TOKEN:?Falta OPENCTI_TOKEN}"
TEST_PATTERN="[ipv4-addr:value = '198.51.100.42']"
VALID_FROM="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

echo "URL: $URL"
echo "Token: ${TOKEN:0:10}... (len=${#TOKEN})"
echo

# helper: ejecuta una query/mutation GraphQL y devuelve el JSON
gql() {
  local query="$1"
  local variables="${2:-{\}}"
  curl -sk \
    -X POST \
    -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" \
    --data "$(jq -n --arg q "$query" --argjson v "$variables" '{query:$q,variables:$v}')" \
    "$URL/graphql"
}

# ============================================================
echo "============================================================"
echo "1. WHO AM I"
echo "============================================================"
resp=$(gql '
  query {
    me {
      id
      name
      user_email
      capabilities { name }
    }
  }
')

if echo "$resp" | jq -e '.errors' > /dev/null 2>&1; then
  echo "ERROR: $(echo "$resp" | jq -r '.errors[0].message')"
  exit 1
fi

me=$(echo "$resp" | jq '.data.me')
echo "User:  $(echo "$me" | jq -r '.name')"
echo "Email: $(echo "$me" | jq -r '.user_email')"
caps=$(echo "$me" | jq -r '[.capabilities[].name] | join("\n")')
cap_count=$(echo "$caps" | wc -l)
echo "Capabilities ($cap_count):"
echo "$caps" | head -20 | sed 's/^/  - /'
(( cap_count > 20 )) && echo "  ... and $((cap_count - 20)) more"

# ============================================================
echo
echo "============================================================"
echo "2. LIST EXISTING INDICATORS"
echo "============================================================"
resp=$(gql '
  query {
    indicators(first: 5) {
      edges {
        node {
          id
          name
          pattern
        }
      }
    }
  }
')

if echo "$resp" | jq -e '.errors' > /dev/null 2>&1; then
  echo "ERROR listing: $(echo "$resp" | jq -r '.errors[0].message')"
else
  count=$(echo "$resp" | jq '.data.indicators.edges | length')
  echo "Found $count existing indicator(s)"
  echo "$resp" | jq -r '.data.indicators.edges[0:3][].node | "  - \(.name // "(no name)") : \(.pattern // "" | .[0:80])"'
fi

# ============================================================
echo
echo "============================================================"
echo "3. CREATE TEST INDICATOR (minimal payload)"
echo "============================================================"
vars=$(jq -n \
  --arg name       "cti-radar TEST indicator" \
  --arg desc       "Test indicator created by debug script - safe to delete" \
  --arg pattern    "$TEST_PATTERN" \
  --arg ptype      "stix" \
  --arg obs_type   "IPv4-Addr" \
  --arg valid_from "$VALID_FROM" \
  '{input:{
      name:$name,
      description:$desc,
      pattern:$pattern,
      pattern_type:$ptype,
      x_opencti_main_observable_type:$obs_type,
      x_opencti_score:50,
      valid_from:$valid_from,
      update:true
   }}')

resp=$(gql '
  mutation IndicatorAdd($input: IndicatorAddInput!) {
    indicatorAdd(input: $input) {
      id
      standard_id
      name
      pattern
    }
  }
' "$vars")

echo "Raw response: $resp" | head -c 500
echo

if echo "$resp" | jq -e '.errors' > /dev/null 2>&1; then
  echo "ERROR creating: $(echo "$resp" | jq -r '.errors[0].message')"
else
  ind=$(echo "$resp" | jq '.data.indicatorAdd')
  ind_id=$(echo "$ind" | jq -r '.id // empty')
  if [[ -n "$ind_id" ]]; then
    echo
    echo "SUCCESS: Indicator ID    = $ind_id"
    echo "         Standard ID     = $(echo "$ind" | jq -r '.standard_id')"
    echo "         Pattern         = $(echo "$ind" | jq -r '.pattern')"
    echo
    echo ">>> CHECK YOUR OPENCTI UI NOW <<<"
    echo ">>> Look for: cti-radar TEST indicator <<<"
    echo ">>> URL: $URL/dashboard/observations/indicators <<<"
  else
    echo "WARNING: Result vacío o sin id"
    echo "Raw result: $ind"
  fi
fi

# ============================================================
echo
echo "============================================================"
echo "4. SEARCH WHAT WE JUST CREATED"
echo "============================================================"
search_vars=$(jq -n \
  --arg pattern "$TEST_PATTERN" \
  '{filters:{
      mode:"and",
      filters:[{key:"pattern",values:[$pattern],mode:"or"}],
      filterGroups:[]
    },
    first:5}')

resp=$(gql '
  query SearchIndicators($first: Int, $filters: FilterGroup) {
    indicators(first: $first, filters: $filters) {
      edges {
        node {
          id
          name
          pattern
        }
      }
    }
  }
' "$search_vars")

if echo "$resp" | jq -e '.errors' > /dev/null 2>&1; then
  echo "ERROR searching: $(echo "$resp" | jq -r '.errors[0].message')"
else
  found=$(echo "$resp" | jq '.data.indicators.edges | length')
  if (( found > 0 )); then
    echo "Found $found matching indicator(s) by pattern search:"
    echo "$resp" | jq -r '.data.indicators.edges[].node |
      "  - id=\(.id)\n    name=\(.name)\n    pattern=\(.pattern)"'
  else
    echo "WARNING: search returned 0 results"
    echo "Significa: create falló silenciosamente, O los filtros de list() están rotos"
  fi
fi

echo
echo "============================================================"
echo "DONE"
echo "============================================================"
