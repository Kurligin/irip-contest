# Стенд: копия Moodle 4.5 и Judge0

Одна ВМ (Ubuntu 24.04, 4 vCPU, 6 ГБ, диск от 19 ГБ), файлы стенда — в `/opt/irip/`.
Описание контейнеров — `compose.yaml` в корне репозитория.

| Что | Адрес |
|---|---|
| Moodle (админ — `admin`) | http://192.168.1.125:8080 |
| Judge0 CE 1.13.1 API (заголовок `X-Auth-Token`) | http://192.168.1.125:2358 |
| Приложение (сервис контеста, LTI-инструмент) | http://192.168.1.125:8000 |

## Секреты

- `/opt/irip/.env` на ВМ — пароли Moodle и токены веб-сервисов (имена — в `moodle/.env.example`).
- `/opt/irip/judge0.conf` на ВМ — пароли Postgres и Redis для Judge0 и токен API `AUTHN_TOKEN`.
  Порт 2358 открыт в сеть (бэкенд и замеры ходят с ноутбука), поэтому без токена Judge0 не отвечает;
  тот же токен лежит в `.env` как `JUDGE0_AUTH_TOKEN`.
- `moodle/.env` на ноутбуке — копия `/opt/irip/.env`, нужна `seed.py` и бэкенду; в git не попадает.

Токены веб-сервисов:
- `MOODLE_WS_TOKEN` — сервис `irip-groups`, только чтение: группы и их состав, содержимое курса
  (`core_course_get_contents`, `mod_lesson_get_pages`) и скачивание его файлов — для задач по
  материалам курса;
- `MOODLE_ADMIN_WS_TOKEN` — сервис `irip-admin`, создание курса, пользователей, групп, зачислений (для сида).

## Подъём с нуля

1. Docker Engine и плагин compose из официального репозитория Docker, пользователь в группе `docker`.
2. Judge0 1.13.1 работает только на cgroup v1: в `/etc/default/grub`
   `GRUB_CMDLINE_LINUX="systemd.unified_cgroup_hierarchy=0"`, затем `sudo update-grub && sudo reboot`.
   Проверка: `stat -fc %T /sys/fs/cgroup` даёт `tmpfs`.
3. `/etc/docker/daemon.json`:
   ```json
   {"features": {"containerd-snapshotter": false}, "registry-mirrors": ["https://mirror.gcr.io"]}
   ```
   Классическое хранилище overlay2 не держит сжатые слои рядом с распакованными (образ Judge0 — около
   3,3 ГБ в сжатом виде), зеркало нужно, потому что Docker Hub напрямую отдаёт около 100 КБ/с.
   `sudo systemctl restart docker`.
4. Файлы:
   ```sh
   sudo mkdir -p /opt/irip && sudo chown "$USER" /opt/irip && cd /opt/irip
   # сюда кладём compose.yaml из корня репозитория, в /opt/irip/moodle/ — содержимое moodle/
   curl -fsSLO https://github.com/judge0/judge0/releases/download/v1.13.1/judge0-v1.13.1.zip
   unzip judge0-v1.13.1.zip && cp judge0-v1.13.1/judge0.conf judge0.conf
   sed -i -e "s/^REDIS_HOST=.*/REDIS_HOST=judge0-redis/" \
     -e "s/^POSTGRES_HOST=.*/POSTGRES_HOST=judge0-db/" \
     -e "s/^REDIS_PASSWORD=.*/REDIS_PASSWORD=$(openssl rand -hex 16)/" \
     -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 16)/" \
     -e "s/^AUTHN_TOKEN=.*/AUTHN_TOKEN=$(openssl rand -hex 32)/" \
     -e "s/^ENABLE_NETWORK=.*/ENABLE_NETWORK=false/" \
     -e "s/^ALLOW_ENABLE_NETWORK=.*/ALLOW_ENABLE_NETWORK=false/" judge0.conf
   ```
   `.env` — по образцу `moodle/.env.example`: `MOODLE_URL=http://192.168.1.125:8080`,
   `JUDGE0_URL=http://192.168.1.125:2358`, случайные `MOODLE_ADMIN_PASSWORD` (с цифрой, заглавной и
   спецсимволом — политика паролей Moodle) и `MOODLE_DB_PASSWORD`. Токен Judge0 — из `judge0.conf`:
   ```sh
   umask 077 && echo "JUDGE0_AUTH_TOKEN=$(sed -n 's/^AUTHN_TOKEN=//p' judge0.conf)" >> .env
   chmod 600 .env judge0.conf
   ```
5. `docker compose up -d`. Первый запуск Moodle ставит базу несколько минут
   (`docker compose logs -f moodle`).
6. Веб-сервисы и токены (повторный запуск ничего не дублирует, токены те же):
   ```sh
   cd /opt/irip && sh moodle/setup_ws.sh
   ```
   Скрипт включает REST, создаёт сервисы `irip-groups` и `irip-admin` и записывает оба токена в
   `/opt/irip/.env`, не печатая их. Затем скопировать `/opt/irip/.env` в `moodle/.env` на ноутбуке
   (`scp irip-vm:/opt/irip/.env moodle/.env`).
7. Политику паролей выключить (на стенде логин = пароль):
   ```sh
   docker compose exec -T moodle php admin/cli/cfg.php --name=passwordpolicy --set=0
   ```
8. Сид курса — на ВМ (`cd /opt/irip`) или с ноутбука из корня репозитория, только stdlib:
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

Moodle и Judge0 приложение зовёт по внешним адресам (`MOODLE_URL`, `JUDGE0_URL`), а не `http://moodle:8080`:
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
   инструмент с тем же `client_id`):
   ```sh
   docker compose exec -T -e TOOL_URL=http://192.168.1.125:8000 moodle php < moodle/register_lti.php \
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
вердикты, все итоги проверки примеров, все отметки и все виды оценок; повторный запуск ничего не
дублирует:
```sh
cd /opt/irip && sh moodle/asd_full.sh
```
Работы идут через те же функции, что вызывает API (`student.submit`, `teacher.put_tests`,
`put_grade`, `publish`), проверяет их воркер в песочнице, он же строит анализ. Скрипт на несколько
секунд останавливает песочницу (Jobe или Judge0 — по `SANDBOX`): так одна работа получает «примеры
не удалось проверить». Решения студентов — `moodle/asd_full_works.py`, загрузчик — `moodle/asd_full.py`.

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

## Проверка

`python3 moodle/check.py` — токеном `irip-groups` проверяет три группы по 25 студентов (код выхода 0).
`python3 -m doctest moodle/seed.py` — тесты разбора `.env` и имён.
Вручную (токены — из `moodle/.env`, в адрес не попадают, чтобы не оседать в логах и истории):

```sh
set -a && . moodle/.env && set +a
curl -s -X POST "http://192.168.1.125:2358/submissions?base64_encoded=false&wait=true" \
  -H "X-Auth-Token: $JUDGE0_AUTH_TOKEN" -H 'Content-Type: application/json' \
  -d '{"language_id":71,"source_code":"print(\"hi\")"}'
curl -s "http://192.168.1.125:8080/webservice/rest/server.php" -d wstoken="$MOODLE_WS_TOKEN" \
  -d wsfunction=core_group_get_course_groups -d moodlewsrestformat=json -d courseid=2
```

## Перезапуск

Все контейнеры с `restart: unless-stopped` и поднимаются сами после перезагрузки ВМ.
Вручную: `cd /opt/irip && docker compose restart`.
