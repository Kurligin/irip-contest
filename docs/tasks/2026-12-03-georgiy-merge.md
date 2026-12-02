# Георгию: правки по ревью #16–#20 и слияние всего в main (03.12.2026)

Ревью прогнало все PR по отдельности и вместе с нашей веткой. Общий вывод: #16, #17 — сливать;
#18 — сливать (замечания ниже можно позже); #19 — после правки 1; #20 — после правок 1–4.
Наша ветка `ivan/jobe-and-materials` (песочница Jobe после трёх ревью безопасности + задачи по
материалам курса: черновики, генерация, окно с деревом) — готова, 548 тестов.

Правила — как раньше: без force push, новая логика с тестом, black/ruff/prettier/сборка чистые,
коды возврата смотреть отдельно. Данные стенда не трогать. **Выкладку на стенд делаем мы** (доступа у
тебя нет) — от тебя нужен зелёный `main` на GitHub.

## 1. Правки в своих ветках до слияния

### #19 (`vv00nder/ui-polish`)
1. **Обязательно:** `TestRun.output` (до 64 КБ, `backend/app/models.py:296`) грузится при каждом
   `sub.runs` — отчёт группы, снимок студента, `invalidate_task_runs`; журнал тянет вывод всех
   непройденных тестов всех студентов. → `mapped_column(Text, deferred=True)`, грузить только на
   экране работы/`get_run`.
2. При CE один `compile_output` пишется в каждый тест отправки — хранить у первого непройденного.
3. `sdo.css:286` `.grid-wrap { max-height: 75vh }` во фрейме, который растёт под содержимое, растёт
   вместе с ним (снова внутренняя прокрутка, плывут закреплённые шапка и «Среднее»). Под `.embedded`
   — фиксированная высота в px или без ограничения.

### #20 (`vv00nder/examples-on-submit`)
1. **Серьёзно — очередь встаёт навсегда.** `examples.py:59–78, 81–110`: свободные места считаются по
   `status='running'`; исключение в `run_check` кроме `SandboxUnavailable` оставляет проверку
   `running` навсегда; две такие — оба места заняты до перезапуска. → `try/except Exception` →
   `outcome="unavailable"`, `status="done"` (с логом).
2. **Нагрузка днём.** `examples.py:29–33`: `_examples` грузит `sub.task.tests` целиком (killer до
   4 МБ) в запросе сдачи и ещё раз в worker. → `select(TestCase).where(task_id=…, kind="example",
   valid=True)`, в `enqueue` достаточно `exists`.
3. Нумерация «Не проходит пример N» — по всем примерам задачи (или `label`), а не только по valid.
4. Гонка отмены в `claim_checks`: `UPDATE … WHERE status='queued'` (или `with_for_update(skip_locked=True)`).
5. `StudentTask.tsx:75`: счётчик `polls` сбрасывать при новой сдаче.

### #18 (`vv00nder/pr16-followups`) — можно отдельным PR после слияния
- `teacher.py:424–427, 475+`: в пул ушла только запись; `_check_own_answers` (дважды грузит тесты)
  и `_tests_out` всё ещё на цикле событий → тоже в `run_in_threadpool`.
- Вернуть `invalidate_task_runs` в `_check_own_answers`, если после сохранения закончился `BatchRun`.

## 2. Слияние в main
Порядок: **#16 → #18 → #17 → #19 → #20 → `ivan/jobe-and-materials`**. Сливать локально
`git merge --no-ff` и пушить `main` (без force), PR закроются сами; либо кнопкой — как удобнее.
- #16–#19 сливаются без конфликтов; #20 после #19 — один конфликт в `tests/api/test_student.py`
  (поле `examples` + формат «Python 3.12.3»).
- `ivan/jobe-and-materials` после всех — 7 механических конфликтов:
  - `teacher.py` `TaskOut`: оставить и `draft`/`draft_note`, и `reference_name`;
  - `teacher.py` `put_reference`: docstring из #16 + проверка языка песочницы из нашей ветки;
  - `main.py` lifespan: все синхронизации схемы (`sync_lang_check`, `sync_new_columns`,
    `sync_draft_columns`, `sync_generation_jobs`);
  - `queue.py` `main()`: уровень лога httpx + `asyncio.run(_main())`;
  - `test_languages`, `test_health`, `test_queue`, `sdo.css`: обе стороны.
- После разрешения падает 21 тест, механически:
  - 4 — строки названий языков из нашей ветки под формат #19 («C++17, GCC 14.2», «Python 3.13.18»,
    «Go 1.27.4»): `test_languages` ×2, `test_variant_the_sandbox_lacks_422`,
    `test_task_over_the_current_sandbox_is_422`;
  - 17 в `test_teacher.py`: у фейков `SumSandbox`/`DownSandbox` нет `languages()`, `max_time_ms`,
    `max_memory_mb` (смотри, как сделано в `tests/test_testgen.py` `FakeSandbox`).

## 3. Логика после слияния (одним коммитом «Слияние: правки совместимости»)
1. `queue._main`: `get_sandbox(settings, worker=True)` — иначе в worker второй экземпляр Jobe со
   своим шлюзом, и вместе с app выходит 5 одновременных запусков при 4 пользователях Jobe →
   «server overloaded» → `internal` в ночной проверке. Экземпляр кешируется — шлюз общий с `_loop`.
2. `examples.enqueue`: пропускать черновики (`if sub.task.draft: return None`) — преподаватель может
   сдать решение в черновик.
3. Одна `models.sync_schema(conn)` (все колонки: черновики, `test_cases.reference_output/ref_checked`,
   `test_runs.output`, `create_all` для `example_checks`, индекс генераций) с `lock_timeout` в начале
   — вызывать из lifespan app и из `queue.on_start`. Иначе worker, стартовавший раньше app, падает
   на отсутствующих колонках, а цикл примеров пишет ошибку каждую секунду.
4. **Журнал и черновики:** `report.ts:247` строит колонки по `p.tasks` (с черновиками), а backend —
   строки по `live_tasks` → баллы съезжают в чужие колонки, «Итог x / max» и «Среднее» неверные; те
   же сдвиги в `getWork` (`:391`) и `locateSubmission` (`:420`). → один раз
   `p.tasks.filter(t => !t.draft)` в `loadPractice`, `draft?` в `TaskApi`.
5. Окно «Задача по материалам курса» во фрейме, растущем по содержимому: `.modal-back`
   `position: fixed; place-items: center` центрирует окно посередине высокого фрейма — может уйти
   за экран. Во встроенном режиме `place-items: start center`, `max-height` в px.

## Готово, когда
`main` на GitHub = всё выше, backend и frontend тесты зелёные, black/ruff/prettier/сборка чистые.
Напиши Ивану — мы выкладываем на стенд и проверяем вживую (окно во фрейме, высота журнала,
проверка примеров на Jobe, генерация на GigaChat).
