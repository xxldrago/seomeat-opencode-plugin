# SEOMEAT «Убийца Копирайтеров» 1.5.7

Релиз упрощает работу writer с зональной семантикой и убирает двойное
требование к фразе и уже входящей в неё лемме.

- Semantic Fitness сначала утверждает recommended/thematic phrases.
- Runtime делает консервативное буквальное пересечение: Unicode normalization,
  trimming, регистр и пунктуация; без стемминга, морфологии и fuzzy matching.
- Лемма, полностью входящая в approved phrase непрерывной последовательностью
  токенов, закрывается этой фразой и не передаётся writer/checker отдельно.
- После пересечения writer получает только residual TXT/H lemmas с importance
  строго выше 40 и только их TXT/H directives.
- Остальные зоны и важности по-прежнему участвуют в проектировании страницы,
  но не создают механический add/coverage gate.
- Final reconciliation различает `covered_by_phrase`, `planning_only` и
  реальные residual lemma gates.
- TZ completion report показывает компактную связь
  `lemma → approved phrase → verified phrase location`.

Проверено на синтетических регрессиях и реальном ZROK task-report: из 600
зональных лемм 99 попали в TXT/H scope выше 40; при сравнении со всеми 300
исходными фразами 37 закрылись буквальным пересечением, 62 остались для
дальнейшего отбора после фактического phrase approval.
