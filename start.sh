#!/usr/bin/env bash
# Start the local BAR + Firecrawl + E5 stack.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  [[ -f "$REPO_DIR/infra/firecrawl/.env" ]] || cp "$REPO_DIR/infra/firecrawl/.env.example" "$REPO_DIR/infra/firecrawl/.env"
  docker compose -f "$REPO_DIR/infra/firecrawl/docker-compose.yaml" up -d
  docker compose -f "$REPO_DIR/bar/services/phrase-embeddings/docker-compose.yml" up -d --build
else
  echo "Docker недоступен: Firecrawl и E5 не запущены." >&2
fi

cd "$REPO_DIR/bar"
exec npm run dev
