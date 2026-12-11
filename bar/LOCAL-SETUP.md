# Локальная установка БАР + E5 + Firecrawl

Всё развёрнуто на этом Mac (arm64, 16 GB RAM).

## Компоненты

| Компонент | Где | Адрес | Как запускается |
|---|---|---|---|
| БАР (веб-приложение) | этот каталог | http://localhost:3000 | `npm run dev` |
| E5 phrase-embeddings | `services/phrase-embeddings` | http://127.0.0.1:8093 | `node services/phrase-embeddings/start.mjs` |
| Firecrawl (self-hosted) | `~/Documents/firecrawl` | http://127.0.0.1:3002 | `docker compose up -d` |

## Конфигурация

Секреты и ключи лежат в `.dev.vars` (не коммитится, см. `.gitignore`):

```text
XMLRIVER_USER=...
XMLRIVER_KEY=...
FIRECRAWL_API_KEY=local-selfhosted
FIRECRAWL_BASE_URL=http://127.0.0.1:3002
PHRASE_EMBEDDINGS_URL=http://127.0.0.1:8093
```

`FIRECRAWL_BASE_URL` добавлен в `lib/semantic-analysis.ts`: без него БАР
обращается к `https://api.firecrawl.dev`, а не к локальному Firecrawl.

## E5

- Python 3.12 через `uv` (`uv python install 3.12`), окружение в `services/phrase-embeddings/.venv`.
- Модель `intfloat/multilingual-e5-large-instruct` скачивается при первом запуске в `work/hf-cache`.
- Проверка: `curl http://127.0.0.1:8093/healthz` → `"status":"ready"`.

## Firecrawl

- Docker работает через **Colima**: выделено 4 CPU и 8 ГБ памяти (`colima start --cpu 4 --memory 8`).
- `docker-compose.yaml` переключён на готовые образы (`ghcr.io/firecrawl/...`) вместо сборки; лимиты памяти уменьшены под 8 ГБ VM.
- `.env` в каталоге firecrawl: `USE_DB_AUTHENTICATION=false`, `PORT=3002`.
- Если Docker не запущен: `colima start`.

## Быстрый запуск / остановка

```bash
bash work/start-local.sh   # поднять E5, Firecrawl и БАР
bash work/stop-local.sh    # остановить всё
```

Логи: `work/phrase-embeddings.log`, `work/bar-dev.log`, `docker compose -f ~/Documents/firecrawl/docker-compose.yaml logs`.
