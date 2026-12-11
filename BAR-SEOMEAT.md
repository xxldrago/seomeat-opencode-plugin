# БАР + SEOMEAT для OpenCode

Единый бандл: SEOMEAT «Убийца копирайтеров», анализатор релевантности БАР,
self-hosted Firecrawl и локальный сервис `multilingual-e5-large-instruct`.

## Что внутри

| Путь | Назначение |
|---|---|
| `director/`, `skills/`, `opencode/` | SEOMEAT 1.5.43 и интеграция с OpenCode |
| `bar/` | исходники БАР (MIT): Next.js-приложение, анализ зон, лемм и N-грамм |
| `infra/firecrawl/` | self-hosted Firecrawl на официальных Docker-образах |
| `install.sh` | установка одной командой |
| `start.sh` / `stop.sh` | запуск и остановка локального стека |

## Требования

- macOS или Linux;
- Node.js >= 22.13 и npm;
- Python 3.10+ как `python3`;
- OpenCode 2.x;
- Docker (Colima или Docker Desktop) для Firecrawl и E5. Без Docker БАР
  работает, но Firecrawl-fallback и семантическое сходство E5 отключаются.

## Установка одной командой

```sh
curl -fsSL https://raw.githubusercontent.com/xxldrago/seomeat-opencode-plugin/main/install.sh | bash
```

Или из уже склонированного репозитория:

```sh
bash install.sh
```

Установщик:

1. клонирует репозиторий в `~/.config/opencode/seomeat-killer-copywriters`
   (если запущен не из checkout);
2. подключает SEOMEAT к `~/.config/opencode` через `opencode/install.sh`;
3. выполняет `npm ci` для БАР и создаёт `bar/.dev.vars` из `env.example`;
4. прописывает локальные адреса Firecrawl и E5;
5. поднимает Firecrawl и E5 через Docker Compose, если Docker доступен.

Пропустить сервисы: `WITH_SERVICES=0 bash install.sh`.
Пропустить `npm ci`: `INSTALL_DEPS=0 bash install.sh`.

## Настройка

В `bar/.dev.vars` заполните ключи XMLRiver:

```text
XMLRIVER_USER=...
XMLRIVER_KEY=...
```

Файл не коммитится. Остальные значения установщик заполняет сам:

```text
FIRECRAWL_API_KEY=local-selfhosted
FIRECRAWL_BASE_URL=http://127.0.0.1:3002
PHRASE_EMBEDDINGS_URL=http://127.0.0.1:8093
```

## Запуск

```sh
./start.sh
```

- БАР: <http://localhost:3000/analyzer>
- Firecrawl: <http://127.0.0.1:3002>
- E5: <http://127.0.0.1:8093/healthz>

Модель `intfloat/multilingual-e5-large-instruct` скачивается при первом запуске
E5 и хранится в Docker-томе `phrase-embedding-models`. Веса модели в репозиторий
не входят.

Остановить контейнеры: `./stop.sh`.

## БАР внутри SEOMEAT

XLSX-выгрузка БАР («Скачать XLSX» в разделе ТЗ) совместима с расширенным
task-report, поэтому SEOMEAT принимает её как semantic source. В директоре
доступны маршруты:

- `bar` — создать страницу по отчёту БАР;
- `bar-optimize` — дожать существующую страницу по отчёту БАР.

Пример:

```sh
python3 -X utf8 ~/.config/opencode/seomeat-killer-copywriters/director/scripts/director_runtime.py \
  init --workspace "$PWD" --request "$PWD/request.md" --run-id bar-run \
  --operation create --source /absolute/task-report-kupit-vpn.xlsx
```

Дальше маршрут выбирается в директоре через `plan-template --route bar` или
`--route bar-optimize`. Подробности: `bar-workflow.md` в references роутера.

## Обновление

```sh
git -C ~/.config/opencode/seomeat-killer-copywriters pull --ff-only
bash ~/.config/opencode/seomeat-killer-copywriters/install.sh
```

Обновление SEOMEAT поверх локальной копии может потребовать повторного
применения правок маршрутов `bar`/`bar-optimize`.

## Удаление

```sh
BUNDLE=~/.config/opencode/seomeat-killer-copywriters
docker compose -f "$BUNDLE/bar/services/phrase-embeddings/docker-compose.yml" down 2>/dev/null || true
docker compose -f "$BUNDLE/infra/firecrawl/docker-compose.yaml" down 2>/dev/null || true
rm -f ~/.config/opencode/plugins/seomeat-guards.js
rm -rf ~/.config/opencode/skills/seomeat
rm -f ~/.config/opencode/skills/content-*
rm -f ~/.config/opencode/director
rm -f ~/.config/opencode/scripts/super_uk_content_cli.py \
      ~/.config/opencode/scripts/seomeat_pretool_guard.py \
      ~/.config/opencode/scripts/seomeat_stop_guard.py
rm -rf "$BUNDLE"
```
