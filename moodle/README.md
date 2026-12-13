# Стенд: копия Moodle 5.3, приложение и песочница Jobe

Одна ВМ (Ubuntu 24.04, 4 vCPU, 6 ГБ, диск от 19 ГБ), файлы стенда — в `/opt/irip/`.
Описание контейнеров — `compose.yaml` в корне репозитория.

| Что | Адрес |
|---|---|
| Moodle (админ — `admin`) | http://192.168.1.125:8080 |
| Приложение (сервис контеста, LTI-инструмент) | http://192.168.1.125:8000 |

## Секреты

- `/opt/irip/.env` на ВМ — пароли Moodle и токены веб-сервисов (имена — в `moodle/.env.example`).
- `moodle/.env` на ноутбуке — копия `/opt/irip/.env`, нужна `seed.py` и бэкенду; в git не попадает.

Токены веб-сервисов:
- `MOODLE_WS_TOKEN` — сервис `irip-groups`, только чтение: группы и их состав, содержимое курса
  (`core_course_get_contents`, `mod_lesson_get_pages`) и скачивание его файлов — для задач по
  материалам курса; журнал группы (`gradereport_user_get_grade_items`) — перед выставлением оценок;
- `MOODLE_ADMIN_WS_TOKEN` — сервис `irip-admin`, создание курса, пользователей, групп, зачислений (для сида).

## Подъём с нуля

1. Docker Engine и плагин compose из официального репозитория Docker, пользователь в группе `docker`.
2. `/etc/docker/daemon.json` — зеркало реестра: Docker Hub напрямую отдаёт около 100 КБ/с:
   ```json
   {"registry-mirrors": ["https://mirror.gcr.io"]}
   ```
   `sudo systemctl restart docker`.
3. Файлы:
   ```sh
   sudo mkdir -p /opt/irip && sudo chown "$USER" /opt/irip && cd /opt/irip
   # сюда кладём compose.yaml из корня репозитория, в /opt/irip/moodle/ — содержимое moodle/,
   # в /opt/irip/sandbox/jobe/ — образ песочницы
   ```
   `.env` — по образцу `moodle/.env.example`: `MOODLE_URL=http://192.168.1.125:8080`, случайные
   `MOODLE_ADMIN_PASSWORD` (с цифрой, заглавной и спецсимволом — политика паролей Moodle) и
   `MOODLE_DB_PASSWORD`; `chmod 600 .env`.
4. `docker compose up -d`. Первый запуск Moodle ставит базу несколько минут
   (`docker compose logs -f moodle`).
5. Веб-сервисы и токены (повторный запуск ничего не дублирует, токены те же):
   ```sh
   cd /opt/irip && sh moodle/setup_ws.sh
   ```
   Скрипт включает REST, создаёт сервисы `irip-groups` и `irip-admin` и записывает оба токена в
   `/opt/irip/.env`, не печатая их. Затем скопировать `/opt/irip/.env` в `moodle/.env` на ноутбуке
   (`scp irip-vm:/opt/irip/.env moodle/.env`).
6. Политику паролей выключить (на стенде логин = пароль):
   ```sh
   docker compose exec -T moodle php admin/cli/cfg.php --name=passwordpolicy --set=0
   ```
7. Сид курса — на ВМ (`cd /opt/irip`) или с ноутбука из корня репозитория, только stdlib:
   ```sh
   python3 moodle/seed.py
   ```
   `seed.py` читает `moodle/.env`, а если его нет — `.env` уровнем выше (так на ВМ).
   Курс «Информатика (демо)» (`inf-demo`), группы ИКБО-01-26…ИКБО-03-26 по 25 студентов
   (`student01`…`student75`), преподаватель `teacher1`. Пароль каждого демо-аккаунта равен логину
   (`teacher1` / `teacher1`), у администратора тоже `admin` / `admin` — только для стенда в домашней сети,
   перед выкладкой наружу сменить. Повторный запуск ничего не дублирует.
   На уже созданном стенде пароли приводятся к логинам скриптом:
   `docker compose exec -T moodle php < moodle/demo_passwords.php`.

## Приложение

Сервис контеста — контейнер `app` (образ собирается из `Dockerfile` в корне: фронтенд + бэкенд) и его база
`app-db`. Стоит на той же ВМ, что и Moodle: кука входа по LTI ставится на хост `192.168.1.125`, на другом
хосте она не дойдёт.

Moodle приложение зовёт по внешнему адресу (`MOODLE_URL`), а не `http://moodle:8080`:
`iss` в токене запуска и адресат токена AGS (`aud` = `…/mod/lti/token.php`) Moodle сверяет со своим
`wwwroot`, то есть с `http://192.168.1.125:8080`. Из контейнера этот адрес доступен через опубликованный порт.
Ключ подписи инструмента бэкенд создаёт сам при первом старте в томе `app-keys` (`/data/lti_private.pem`),
открытая часть — на `/lti/jwks`; при пересборке образа ключ не меняется.

1. С ноутбука, из корня репозитория — исходники на ВМ (`.env` и сборочный мусор не копируются):
   ```sh
   rsync -a compose.yaml Dockerfile .dockerignore irip-vm:/opt/irip/
   rsync -a --exclude .env --exclude node_modules --exclude dist --exclude .venv --exclude __pycache__ \
     --exclude .pytest_cache --exclude .ruff_cache backend frontend moodle irip-vm:/opt/irip/
   ```
2. Дальше на ВМ (`ssh irip-vm`). Секреты приложения — в `.env`, не печатаются:
   ```sh
   cd /opt/irip && umask 077
   grep -q '^APP_DB_PASSWORD=' .env || echo "APP_DB_PASSWORD=$(openssl rand -hex 16)" >> .env
   grep -q '^SECRET_KEY=' .env || echo "SECRET_KEY=$(openssl rand -hex 32)" >> .env
   ```
3. Сборка и запуск (нужно около 1 ГБ свободного места на время сборки, `df -h /`):
   ```sh
   docker compose build app
   docker compose up -d app-db app
   curl -fsS http://192.168.1.125:8000/api/health      # {"ok":true}
   ```
4. Синтаксис скриптов Moodle — внутри контейнера Moodle (там тот же PHP, что их исполнит):
   ```sh
   docker compose exec -T moodle php -l < moodle/setup_ws.php
   docker compose exec -T moodle php -l < moodle/register_lti.php
   ```
   Оба — `No syntax errors detected`.
5. Веб-сервисы (идемпотентно; токены пишутся в `.env`, не печатаются):
   ```sh
   sh moodle/setup_ws.sh
   ```
6. Регистрация инструмента в Moodle и запись `LTI_*` в `.env` (идемпотентно: повторный запуск обновит тот же
   инструмент с тем же `client_id`). Открытый ключ инструмента вставляется в Moodle как PEM
   (`TOOL_PUBLIC_KEY`): скачивать его по адресу `/lti/jwks` Moodle не станет — частный адрес и порт не
   80/443 он по умолчанию блокирует, и без PEM не выдаст токен для передачи оценок (`token.php` → 404):
   ```sh
   PEM=$(docker compose exec -T app python -c "from app.lti import keys; from cryptography.hazmat.primitives \
   import serialization as s; print(keys.tool_key().public_key().public_bytes(s.Encoding.PEM, \
   s.PublicFormat.SubjectPublicKeyInfo).decode().strip())")
   docker compose exec -T -e TOOL_URL=http://192.168.1.125:8000 -e TOOL_PUBLIC_KEY="$PEM" \
       moodle php < moodle/register_lti.php \
     | grep '^LTI_' | while IFS= read -r line; do
         sed -i "/^${line%%=*}=/d" .env && printf '%s\n' "$line" >> .env
       done
   grep -c '^LTI_' .env      # 6
   ```
7. Перезапуск `app` с новыми переменными (`restart` переменные не перечитывает, `up -d` пересоздаёт контейнер):
   ```sh
   docker compose up -d app
   docker compose exec -T app python -c \
     "import urllib.request as u; print(u.urlopen('http://192.168.1.125:8080/mod/lti/certs.php').status)"  # 200
   ```
8. Активность в курсе — через интерфейс (сайт на английском). Готового CLI для создания экземпляра
   `mod_lti` в Moodle нет, а свой PHP-скрипт с `create_module` пришлось бы отдельно проверять; форма
   интерфейса сама создаёт элемент журнала оценок под AGS. Под `admin`: курс «Информатика (демо)» →
   **Edit mode** → в разделе **Add an activity or resource** → **IRIP Contest** (инструмент виден в выборе
   активностей, так его регистрирует `register_lti.php`) → **Activity name** `🧩 Практика. Массивы` →
   **Save and return to course**.
9. Проверка входа — в двух приватных окнах браузера (у каждого своя сессия):
   `teacher1` / `teacher1` → курс → «🧩 Практика. Массивы» → в новом окне открывается экран преподавателя
   приложения; `student01` / `student01` → та же активность → экран студента. Ошибки запуска —
   `docker compose logs --tail 50 app`.

## Публичный сервер (HTTPS)

То же, что «Подъём с нуля», с отличиями:

- Два поддомена одного домена, например `sdo.<домен>` (Moodle) и `app.<домен>` (приложение):
  сессионная кука приложения `SameSite=Lax` доходит до встроенного окна, только если сайты
  совпадают (поддомены одного домена — один сайт). DNS-записи A на сервер, без прокси Cloudflare.
- TLS снимает системный Caddy, порты контейнеров слушают только `127.0.0.1`:
  ```
  sdo.<домен> {
      reverse_proxy 127.0.0.1:8080
  }
  app.<домен> {
      reverse_proxy 127.0.0.1:8000
  }
  ```
- В `.env`: `MOODLE_URL=https://sdo.<домен>`, `PUBLISH_ADDR=127.0.0.1`, `MOODLE_SSLPROXY=true`,
  `COOKIE_SECURE=true`, `FORWARDED_ALLOW_IPS=*`; LTI-адреса — от `https://sdo.<домен>`,
  `TOOL_URL=https://app.<домен>` для `register_lti.php`.
- `JOBE_USERS` — по числу ядер сервера.
- Политику паролей Moodle не выключать и `demo_passwords.php` не запускать: демо-аккаунтам —
  случайные пароли.

## Оценки, поставленные вручную

Проверено на Moodle 5.3.1 (13.12.2026). Балл, пришедший по LTI AGS студенту, у которого оценка в
журнале поставлена вручную (`grade_grades.overridden > 0`), Moodle принимает с кодом 200, но меняет
только `rawgrade`: `finalgrade` и отзыв остаются ручными (`grade_item::update_raw_grade`). По ответу
AGS этого не видно, поэтому приложение перед отправкой читает журнал группы
(`gradereport_user_get_grade_items`, поле `gradeisoverridden`), такие оценки не отправляет и
показывает их число. Если СДО на этот запрос не ответило, оценки отправляются — ручные защищает сам
Moodle, а в итоге будет «ручные оценки в СДО проверить не удалось».

Повторная отправка того же балла добавляет строку в историю оценок Moodle, поэтому то, что в журнале
уже стоит, второй раз не отправляется. Защита действует для оценок активности «Внешний инструмент»;
у ручной колонки журнала признака `overridden` нет.

## Демо-курс «Алгоритмы и структуры данных (часть 3/3)»

Курс `ASD-3` по образцу курса СДО: разделы «Балльно-рейтинговая система», «О чём курс», «Материалы»,
«Задания текущего контроля», «Задания для самостоятельной работы», «Зачёт (экзамен)» и три темы по
графам. В темах — практики нашим инструментом (встроенный вид без блоков), в текущем контроле —
«Контрольная работа №1», в журнале — категории «Текущий контроль», «Самостоятельная работа»,
«Семестровый контроль» (там ручная колонка «Зачёт»). Группы УИБО-01-25…УИБО-03-25 по 4 студента
(`asd01`…`asd12`, пароль = логин) и `teacher1`.

В приложении у каждой практики 2–3 задачи (условия, эталоны на Python и C++, по 8 тестов; ответы
тестов считает эталон в песочнице) и 9 работ студентов разного качества: их прогоняет воркер, оценки
публикуются в журнал Moodle. Данные задач и работ — `moodle/asd_tasks.py`.

На ВМ, после `register_lti.php`, повторный запуск ничего не дублирует:
```sh
cd /opt/irip && sh moodle/asd_seed.sh
```
`asd_course.php` строит курс в контейнере Moodle и печатает JSON с id элементов, `asd_app.py` в
контейнере `app` привязывает практики к элементам курса (как это делает первый LTI-запуск) и
заводит задачи и работы. Эталоны и примеры сверяются локально: `python3 moodle/asd_tasks.py`
(нужны `python3` и `g++`).

### Все результаты сервиса на одной практике

После `asd_seed.sh` практика «Обходы графа (BFS/DFS)» заполняется так, чтобы были видны все
вердикты, все итоги проверки примеров, все отметки и все виды оценок. Повторный запуск пропускает
всё, что уже есть, кроме сдач «после выставления» (asd02, asd03): каждый запуск добавляет их заново:
```sh
cd /opt/irip && sh moodle/asd_full.sh
```
Работы идут через те же функции, что вызывает API (`student.submit`, `teacher.put_tests`,
`put_grade`, `publish`), проверяет их воркер в песочнице, он же строит анализ. Скрипт на несколько
секунд останавливает Jobe: так одна работа получает «примеры не удалось проверить». Решения
студентов — `moodle/asd_full_works.py`, загрузчик — `moodle/asd_full.py`.

| Группа | Настройки |
|---|---|
| УИБО-01-25 | дедлайн через 5 дней; оценки выставлены в журнал Moodle |
| УИБО-02-25 | дедлайн прошёл: новые сдачи — с опозданием |
| УИБО-03-25 | строгая проверка: оформление считается |

| Студент | Что видно |
|---|---|
| asd01 | всё решено, 30 / 30, отзыв, выставлено; похожая работа в задаче 2 |
| asd02 | задача 2: WA, «не проходит пример 2»; после выставления пересдал — ждёт проверки |
| asd03 | задача 1: сильное подозрение на ИИ (U+200B в имени переменной, C++); задача 3 ждёт проверки |
| asd04 | задача 1: ответы примеров вписаны — «проходит только примеры», ручной балл 0 ✎ |
| asd05 | задача 1: RE на больших; задача 3: запрещённая рекурсия, с опозданием |
| asd06 | задача 1: TLE на больших, с опозданием (засчитана сдача до дедлайна); итог +2 вручную |
| asd07 | задача 2: слабое подозрение на ИИ; задача 3: примеры не удалось проверить |
| asd08 | задача 1: MLE (матрица смежности), с опозданием; ручной балл 8 ✎ |
| asd09 | задача 1: ошибка компиляции C++ |
| asd10 | задача 1: WA и OLE (отладочный вывод); задача 2: оформление; итог 24 выставлен очно 🔒 |
| asd11 | задача 3: тема «классы» ещё не пройдена |
| asd12 | ничего не сдал |

Ещё: задача 4 «Двудольный граф (BFS)» — черновик (студенты её не видят), в задаче 2 свой тест
«мой: два куска графа» с неверным ответом — эталон с ним не согласен.

## Обновление Moodle 4.5 → 5.3

Moodle 5.3 ставится поверх 4.4 и новее, с 4.5.16 — сразу, без промежуточной версии. Ему нужны
PostgreSQL 17 (у 4.5 был 16) и PHP 8.3+ (в образе 8.4). Файлы базы между мажорными версиями
PostgreSQL не переносятся, поэтому база Moodle переезжает в новый том `moodle-db-17` через
`pg_dump`/`pg_restore`, а старый том `moodle-db` остаётся как был — на нём откат. Схему Moodle образ
обновляет сам при старте (`admin/cli/upgrade.php --non-interactive`); на 5.1+ он при каждом старте ещё
делает `composer install`, ему нужен доступ к `repo.packagist.org`. Moodle недоступен минут 10.

1. Бэкап при остановленном Moodle (так дамп и `moodledata` согласованы):
   ```sh
   cd /opt/irip && mkdir -p backup
   P=$(docker compose config | sed -n 's/^name: //p'); echo "$P"   # тома: ${P}_moodle-db, ${P}_moodledata
   docker compose stop moodle
   docker compose exec -T moodle-db pg_dump -U moodle -Fc moodle > backup/moodle-db-4.5.dump
   docker run --rm -v "${P}_moodledata":/data:ro -v "$PWD/backup":/backup alpine \
       tar czf /backup/moodledata-4.5.tgz -C /data .
   cp compose.yaml backup/compose-4.5.yaml
   docker compose exec -T moodle-db pg_restore -l < backup/moodle-db-4.5.dump | grep -c 'TABLE DATA'  # сотни, не 0
   ```
2. Новые `compose.yaml` и `moodle/` — как в «Приложение», шаг 1.
3. База Moodle на PostgreSQL 17:
   ```sh
   docker compose up -d moodle-db               # postgres:17, пустой том ${P}_moodle-db-17
   until docker compose exec -T moodle-db pg_isready -U moodle; do sleep 2; done
   docker compose exec -T moodle-db pg_restore -U moodle -d moodle --exit-on-error < backup/moodle-db-4.5.dump
   docker compose exec -T moodle-db psql -U moodle -d moodle -tAc \
       "select version(); select value from mdl_config where name='release'"   # PostgreSQL 17…; 4.5.16 (…)
   ```
4. Moodle 5.3.1 — базу обновит образ:
   ```sh
   docker compose pull moodle && docker compose up -d moodle
   docker compose logs -f moodle   # до «…upgrade from 4.5.16 … to 5.3.1 … completed successfully»
                                   # (на русском сайте «Обновление из командной строки … успешно завершено»), Ctrl+C
   docker compose exec -T moodle-db psql -U moodle -d moodle -tAc \
       "select value from mdl_config where name='release'"                     # 5.3.1 (…)
   ```
   **Если в логе `cannotdownloadzipfile` для `ru`** и Moodle перезапускается по кругу (так было на
   стенде 03.12: download.moodle.org отдавал ему 20 КБ за 2,5 мин): перед обновлением базы Moodle
   качает свежий языковой пакет. Пакет скачать там, где он качается, положить руками и выключить
   эту загрузку при обновлениях:
   ```sh
   curl -L -o ru.zip https://download.moodle.org/download.php/direct/langpack/5.3/ru.zip  # на ноутбуке, ~3,5 МБ; scp на ВМ в /tmp/ru.zip
   docker compose stop moodle
   docker run --rm -v "${P}_moodledata":/data -v /tmp/ru.zip:/ru.zip:ro alpine \
       sh -c 'cd /data/lang && rm -rf ru && unzip -q /ru.zip && chown -R 65534:65534 ru'
   docker compose exec -T moodle-db psql -U moodle -d moodle -c \
       "insert into mdl_config(name,value) values ('skiplangupgrade','1')
        on conflict (name) do update set value='1'"
   docker compose start moodle      # обновление ~7 мин, до healthy
   ```
5. Вид СДО заново (на 5.x верхнее меню другое, и здесь же ответ окнам приложения о видимой высоте)
   и функции веб-сервисов (идемпотентно, токены те же: на случай, если сервис заводили до задач по
   материалам). Регистрация инструмента и курсы лежат в базе — их не повторять (если всё же
   `register_lti.php`, то с `TOOL_PUBLIC_KEY`, см. «Приложение», шаг 6, иначе оценки не уйдут):
   ```sh
   docker compose cp moodle/mirea-gerb.png moodle:/tmp/mirea-gerb.png
   docker compose exec -T moodle php < moodle/sdo_look.php            # ok: lang=ru site=…
   sh moodle/setup_ws.sh                                              # tokens written to .env
   ```
6. Приложение с правками для 5.3 (окна во фрейме, перенос в таблице отправок):
   ```sh
   docker compose build app && docker compose up -d app worker
   ```
7. Проверка:
   ```sh
   curl -fsS http://192.168.1.125:8000/api/health                                          # {"ok":true}
   curl -fsS -o /dev/null -w '%{http_code}\n' http://192.168.1.125:8080/login/index.php    # 200
   docker compose exec -T app python -c "from app.lti.ags import access_token; print(len(access_token()))"
   # число: Moodle выдаёт токен для передачи оценок
   ```
   Руками, преподаватель и студент в двух окнах: отчёт практики во фрейме → «Выставить в журнал» →
   «Отправлено: N», в «Оценках» курса Moodle те же баллы; «Группы и прогон» → «Обновить из СДО» без
   ошибки; «Задачи» → «+» → «Задача по материалам курса» — дерево материалов, окно целиком на экране;
   студент → задача → «Отправить» → «Примеры пройдены…».
8. Через неделю без проблем — удалить старое: `docker volume rm ${P}_moodle-db` и `backup/`. До этого
   том `${P}_moodle-db` не упомянут в `compose.yaml`: `docker volume prune -a` удалит его вместе с
   возможностью отката, не запускать.

Откат на 4.5 — только на старый том: на базе, уже обновлённой до 5.3, Moodle 4.5 не запустится.
**Всё, что сделано в Moodle после обновления, пропадёт**: оценки, выставленные кнопкой «Выставить в
журнал», новые пользователи, правки курсов. База приложения при этом не откатывается и будет считать
эти оценки выставленными — после отката выставить их заново. Поэтому откатываться сразу, пока на 5.3
никто не работал.
```sh
cd /opt/irip && P=$(docker compose config | sed -n 's/^name: //p')
docker compose stop moodle moodle-db
docker run --rm -v "${P}_moodledata":/data -v "$PWD/backup":/backup alpine \
    sh -c 'find /data -mindepth 1 -delete && tar xzf /backup/moodledata-4.5.tgz -C /data'
# 4.5.16 и postgres:16 на нетронутом ${P}_moodle-db; compose.yaml не меняется
export COMPOSE_FILE=compose.yaml:moodle/compose.rollback-4.5.yaml   # и для всех следующих команд compose
docker compose up -d moodle-db moodle
docker compose exec -T moodle-db psql -U moodle -d moodle -tAc \
    "select value from mdl_config where name='release'"                          # 4.5.16 (…)
```
Пока стенд на 4.5, `COMPOSE_FILE` должен быть выставлен в каждой сессии, иначе `docker compose up`
вернёт 5.3. Том `${P}_moodle-db-17` после отката не нужен: `docker volume rm ${P}_moodle-db-17`.

## Проверка

`python3 moodle/check.py` — токеном `irip-groups` проверяет три группы по 25 студентов (код выхода 0).
`python3 -m doctest moodle/seed.py` — тесты разбора `.env` и имён.
Вручную (токены — из `moodle/.env`, в адрес не попадают, чтобы не оседать в логах и истории):

```sh
set -a && . moodle/.env && set +a
curl -s "http://192.168.1.125:8080/webservice/rest/server.php" -d wstoken="$MOODLE_WS_TOKEN" \
  -d wsfunction=core_group_get_course_groups -d moodlewsrestformat=json -d courseid=2
```

## Перезапуск

Все контейнеры с `restart: unless-stopped` и поднимаются сами после перезагрузки ВМ.
Вручную: `cd /opt/irip && docker compose restart`.
