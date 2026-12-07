# SEOMEAT Убийца Копирайтеров 1.5.30 — Codex

Релиз сохраняет все системные исправления 1.5.28 и 1.5.29 и закрывает
совместимость terminal handoff со старыми Run Pack. Валидный receipt прежнего
формата мигрируется только при точном совпадении кандидата и material report:
исходник архивируется по hash, исходное время загрузки сохраняется, а receipt
получает привязку к terminal reason и SHA terminal attempt.

Повторные `next-action`, `report`, `reflect` и `text-handoff` после этого не
изменяют принятое поколение отчётов и не возвращают run в integrity-loop.
