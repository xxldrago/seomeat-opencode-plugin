# SEOMEAT «Убийца копирайтеров» 1.5.43 — установка в OpenCode

Исходник: `[SuperSliv.biz] SEOMEAT_Ubiytsa_Kopirayterov_Codex_Plugin_1.5.43 .zip`
(плагин формата Codex, адаптирован под OpenCode).

## Установка на другой машине из GitHub

Репозиторий: <https://github.com/xxldrago/seomeat-opencode-plugin>

```sh
git clone https://github.com/xxldrago/seomeat-opencode-plugin.git \
  ~/.config/opencode/seomeat-killer-copywriters
bash ~/.config/opencode/seomeat-killer-copywriters/opencode/install.sh
```

Затем перезагрузить OpenCode. Нужен OpenCode 2.x и Python 3.

## Как это работает

Вызов **только явный**: «запусти SEOMEAT», «SEOMEAT: …», «@seomeat».
Обычные просьбы «напиши SEO-статью» в пайплайн не попадают — все внутренние
скиллы скрыты из автосписка модели.

Точка входа — скилл `seomeat` (`~/.config/opencode/skills/seomeat/SKILL.md`).
Он загружает директора `content-system-router`, дальше модули грузятся по ID
по указанию директора.

## Файлы

| Путь | Назначение |
|---|---|
| `~/.config/opencode/seomeat-killer-copywriters/` | Полное дерево плагина 1.5.43 |
| `~/.config/opencode/skills/seomeat/` | Роутер, единственный авто-рекламируемый скилл |
| `~/.config/opencode/skills/content-*` | 14 симлинков на модули; в их `SKILL.md` добавлено `metadata.opencode/autoinvoke: false` |
| `~/.config/opencode/director` | Симлинк на `director/` плагина |
| `~/.config/opencode/scripts/{super_uk_content_cli,seomeat_pretool_guard,seomeat_stop_guard}.py` | Симлинки для резолва `$PLUGIN_ROOT` как `~/.config/opencode` |
| `~/.config/opencode/plugins/seomeat-guards.js` | OpenCode-адаптер PreToolUse-гарда |

## Гарды (только в рабочих папках)

`seomeat-guards.js` перехватывает `tool.execute.before` для `write`, `edit`,
`patch`, `shell`. Он **ничего не делает**, если в рабочей папке (или выше по
дереву, но не в `$HOME` и не в `/`) нет `.seomeat-active-run.json`. То есть
гард включается только там, где реально идёт Run Pack, и гаснет, когда маркер
исчезает или Run Pack завершён.

Python-гард вызывается с Claude-совместимым payload, exit code 2 → запись
блокируется, текст причины уходит модели. Любая ошибка самого гарда
(нет python, таймаут) не блокирует работу.

Настройки через env: `SEOMEAT_PYTHON`, `SEOMEAT_PLUGIN_ROOT`.

**Stop-гард не портирован**: в OpenCode V2 нет hook'а остановки сессии,
эквивалентного Claude `Stop`, а эмуляция через события потребовала бы
вмешиваться в завершение хода. Защита от ложного «готово» сейчас держится на
инструкциях директора, а не на гарде.

## Проверка

```sh
python3 -X utf8 ~/.config/opencode/seomeat-killer-copywriters/director/scripts/director_runtime.py --help
/Applications/OpenCode.app/Contents/Resources/opencode-cli plugin list
```

## Обновление/переустановка

Распаковать новую версию поверх `~/.config/opencode/seomeat-killer-copywriters/`,
затем заново добавить `metadata.opencode/autoinvoke: false` в `SKILL.md`
каждого модуля (14 файлов). Роутер и `seomeat-guards.js` лежат отдельно и
обновлением не затрагиваются.

## Удаление

```sh
rm -f ~/.config/opencode/plugins/seomeat-guards.js
rm -rf ~/.config/opencode/skills/seomeat
rm -f ~/.config/opencode/skills/content-*
rm -f ~/.config/opencode/director
rm -f ~/.config/opencode/scripts/super_uk_content_cli.py \
      ~/.config/opencode/scripts/seomeat_pretool_guard.py \
      ~/.config/opencode/scripts/seomeat_stop_guard.py
rm -rf ~/.config/opencode/seomeat-killer-copywriters
/Applications/OpenCode.app/Contents/Resources/opencode-cli reload
```
