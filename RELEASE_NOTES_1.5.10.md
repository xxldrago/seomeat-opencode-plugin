# SEOMEAT Убийца Копирайтеров 1.5.10

Релиз исправляет только подтверждённые сбои реального запуска 1.5.7. Уже
работающие правила SEO-охвата, два redundancy gate, один редакторский проход и
одна финальная приёмка не ужесточались.

## Что исправлено

- CLI на Windows переводит stdout/stderr в UTF-8 до печати JSON и русских
  сообщений. Символы вроде `→` больше не ломают запуск в CP1251-консоли.
- `project-status` по умолчанию возвращает короткий операционный статус без
  полного brief и knowledge inventory. Для диагностики сохранены `--verbose`
  и file-backed `--output`.
- `source_tz` принимает одиночный проверенный Contract v2 JSON с ledger
  sidecars. Он проверяется и переиспользуется без передачи в `openpyxl`;
  повреждённый JSON, смешанный JSON/XLSX и неверный `tz_format` блокируются
  предметной ошибкой.
- `semantic_query_projection` обновлена до v2. В модель идут все фразы, только
  уникальные TXT/H леммы с importance >40 и агрегированные zonal targets.
  Остальной полный инвентарь закрывается count/hash reconciliation. На
  синтетическом аналоге реального набора из 2406 items осталось 566 модельных
  строк, размер проекции меньше 256 KiB.
- При отсутствии обязательного material-context attempt ошибка Semantic
  Fitness теперь сообщает ожидаемый шаг, требуемое действие и готовую команду
  `resume`.
- Writer-ready pack и финальная reconciliation теперь применяют решение
  Semantic Design к остаточным зональным леммам. В writer попадают только
  `implement`/`covered_existing` с coverage contract; исключённые леммы
  остаются planning-only, а blocked/deferred нельзя скрыть.
- Финальный semantic gate больше не доверяет переданным lexical
  counts и locations. `semantic-reconcile` заново строит и обязательно
  сохраняет exact-text coverage report. Для SEO-ТЗ completion report
  fail-closed переоткрывает intake, design, writer pack, этот rebuilt
  coverage и reconciliation и сверяет их с принятым content SHA.

## Что не включено

Полноценная команда `produce`, которая сама выполняет host-агентов, web research,
writer и все файловые шаги, не выдана за точечный фикс. Текущий Python CLI
материализует и проверяет артефакты, а генеративную оркестрацию выполняет host.
Автоматический host-level production runner сохранён отдельной крупной задачей
бэклога.

## Проверки релиза

- Canonical runtime: **238 total — 237 passed**, 1 capability-aware Windows
  test skipped.
- Router/integration: **43 tests passed**.
- System, installation, plugin и все skill validators проверяются после
  синхронизации 14 bundles и перед упаковкой.
- Детерминированный ZIP и SHA-256 sidecar создаются сборщиком релиза.
