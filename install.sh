#!/usr/bin/env bash
# One-command installer for the BAR + SEOMEAT OpenCode bundle.
#
# From a checkout:
#   bash install.sh
# Or without cloning first:
#   curl -fsSL https://raw.githubusercontent.com/xxldrago/seomeat-opencode-plugin/main/install.sh | bash
#
# Environment overrides:
#   OPENCODE_CONFIG_DIR   default: ~/.config/opencode
#   SEOMEAT_BUNDLE_DIR    default: $OPENCODE_CONFIG_DIR/seomeat-killer-copywriters
#   WITH_SERVICES=0       skip starting Firecrawl and E5 in Docker
#   INSTALL_DEPS=0        skip npm ci for BAR
set -euo pipefail

REPO_URL="https://github.com/xxldrago/seomeat-opencode-plugin.git"
OC_DIR="${OPENCODE_CONFIG_DIR:-$HOME/.config/opencode}"
BUNDLE_DIR="${SEOMEAT_BUNDLE_DIR:-$OC_DIR/seomeat-killer-copywriters}"
WITH_SERVICES="${WITH_SERVICES:-1}"
INSTALL_DEPS="${INSTALL_DEPS:-1}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"

if [[ ! -f "$REPO_DIR/director/scripts/director_runtime.py" || ! -d "$REPO_DIR/bar" ]]; then
  command -v git >/dev/null 2>&1 || { echo "error: для установки нужен git" >&2; exit 1; }
  if [[ -d "$BUNDLE_DIR/.git" ]]; then
    git -C "$BUNDLE_DIR" pull --ff-only
  else
    mkdir -p "$(dirname "$BUNDLE_DIR")"
    git clone "$REPO_URL" "$BUNDLE_DIR"
  fi
  REPO_DIR="$BUNDLE_DIR"
fi

say() { printf '\n== %s ==\n' "$1"; }

say "Проверка окружения"
command -v node >/dev/null 2>&1 || { echo "error: нужен Node.js >= 22.13" >&2; exit 1; }
node -e 'const [a,b]=process.versions.node.split(".").map(Number); process.exit(a>22 || (a===22 && b>=13) ? 0 : 1)' \
  || { echo "error: нужен Node.js >= 22.13 (сейчас $(node --version))" >&2; exit 1; }
command -v npm >/dev/null 2>&1 || { echo "error: нужен npm" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "error: нужен python3" >&2; exit 1; }
echo "node $(node --version), python3 $(python3 --version 2>&1 | awk '{print $2}')"

say "Установка SEOMEAT в $OC_DIR"
bash "$REPO_DIR/opencode/install.sh"

say "Подготовка БАР"
cd "$REPO_DIR/bar"
if [[ "$INSTALL_DEPS" == "1" ]]; then
  if [[ -d node_modules ]]; then
    echo "node_modules уже установлены"
  else
    npm ci
  fi
fi
if [[ ! -f .dev.vars ]]; then
  cp env.example .dev.vars
  echo "создан bar/.dev.vars из env.example"
fi
set_default() {
  local key="$1" value="$2" tmp
  tmp="$(mktemp)"
  awk -v k="$key" -v v="$value" '
    index($0, k "=") == 1 {
      if ($0 == k "=") print k "=" v; else print
      done = 1
      next
    }
    { print }
    END { if (!done) print k "=" v }
  ' .dev.vars > "$tmp"
  mv "$tmp" .dev.vars
}
set_default FIRECRAWL_API_KEY local-selfhosted
set_default FIRECRAWL_BASE_URL http://127.0.0.1:3002
set_default PHRASE_EMBEDDINGS_URL http://127.0.0.1:8093
echo "заполните XMLRIVER_USER и XMLRIVER_KEY в $REPO_DIR/bar/.dev.vars"

if [[ "$WITH_SERVICES" == "1" ]]; then
  say "Запуск Firecrawl и E5"
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    [[ -f "$REPO_DIR/infra/firecrawl/.env" ]] || cp "$REPO_DIR/infra/firecrawl/.env.example" "$REPO_DIR/infra/firecrawl/.env"
    docker compose -f "$REPO_DIR/infra/firecrawl/docker-compose.yaml" up -d
    docker compose -f "$REPO_DIR/bar/services/phrase-embeddings/docker-compose.yml" up -d --build
    echo "E5 скачает intfloat/multilingual-e5-large-instruct при первом запуске"
    echo "(модель хранится в томе phrase-embedding-models и не коммитится)."
  else
    echo "Docker недоступен: пропускаю Firecrawl и E5."
    echo "После установки Docker выполните:"
    echo "  docker compose -f $REPO_DIR/infra/firecrawl/docker-compose.yaml up -d"
    echo "  docker compose -f $REPO_DIR/bar/services/phrase-embeddings/docker-compose.yml up -d --build"
  fi
fi

say "Готово"
cat <<EOF
SEOMEAT установлен в $OC_DIR
БАР лежит в $REPO_DIR/bar

Запуск:
  $REPO_DIR/start.sh

Затем откройте http://localhost:3000/analyzer и перезагрузите OpenCode.
Маршруты SEOMEAT для отчётов БАР: bar (создание) и bar-optimize (дожим).
EOF
