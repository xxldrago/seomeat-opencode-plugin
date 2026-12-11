#!/usr/bin/env bash
# Stop the local Firecrawl and E5 containers. The E5 model volume is preserved.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker compose -f "$REPO_DIR/bar/services/phrase-embeddings/docker-compose.yml" down
  docker compose -f "$REPO_DIR/infra/firecrawl/docker-compose.yaml" down
else
  echo "Docker недоступен." >&2
fi
