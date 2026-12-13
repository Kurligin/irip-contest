#!/bin/sh
# The whole stand with one command: Moodle, the service, the sandbox and a demo course.
#   sh start.sh 192.168.0.10     # the address of this machine, as browsers will open it
# Safe to run again: .env, accounts and data already there are kept. Other ports, first run only:
#   MOODLE_PORT=18080 APP_PORT=18000 sh start.sh 192.168.0.10
set -eu
cd "$(dirname "$0")"

die() {
    echo "start.sh: $*" >&2
    exit 1
}
step() { printf '\n== %s  %s\n' "$(date +%H:%M:%S)" "$*"; }
# wait_for <seconds> <what> <command...>
wait_for() {
    limit=$1 what=$2 waited=0
    shift 2
    until "$@" > /dev/null 2>&1 < /dev/null; do
        waited=$((waited + 5))
        [ "$waited" -le "$limit" ] || die "$what: нет ответа за $((limit / 60)) мин. Журнал: docker compose logs --tail 50"
        sleep 5
    done
}
random() { od -An -tx1 -N "$1" /dev/urandom | tr -d ' \n'; }
from_env() { sed -n "s/^$1=//p" .env | tail -n 1; }
in_moodle() { docker compose exec -T moodle php "$@"; }
app_opens() { docker compose exec -T app python -c "import sys, urllib.request as u; u.urlopen(sys.argv[1], timeout=20)" "$1"; }

host=${1:-}
case $host in
    '' | localhost | 127.* | 0.0.0.0 | *[!A-Za-z0-9.-]*)
        cat >&2 << HELP
Укажите адрес этой машины в сети, без http:// и порта:
    sh start.sh 192.168.0.10
Адреса этой машины: $(hostname -I 2> /dev/null || echo 'команда «ip -4 addr»')
localhost и 127.0.0.1 не подходят: по этому же адресу в Moodle ходит приложение из своего контейнера.
HELP
        exit 2
        ;;
esac

command -v docker > /dev/null || die "не найден docker: https://docs.docker.com/engine/install/"
docker compose version > /dev/null 2>&1 || die "не найден плагин docker compose: https://docs.docker.com/compose/install/linux/"
docker info > /dev/null 2>&1 || die "docker не отвечает: служба не запущена или пользователь не в группе docker"
sed --version > /dev/null 2>&1 || die "нужен GNU sed: скрипт рассчитан на Linux"

started=$(date +%s)

if [ ! -f .env ]; then
    step "Создаю .env со случайными секретами"
    # why: compose.yaml, REVERSEPROXY
    proxy=false
    [ "${MOODLE_PORT:-8080}" = 8080 ] || proxy=true
    (
        umask 077
        # the admin password gets a tail for Moodle's password policy
        cat > .env << ENV
MOODLE_PORT=${MOODLE_PORT:-8080}
APP_PORT=${APP_PORT:-8000}
MOODLE_URL=http://$host:${MOODLE_PORT:-8080}
MOODLE_REVERSEPROXY=$proxy
MOODLE_ADMIN_PASSWORD=$(random 8)Kx-7
MOODLE_DB_PASSWORD=$(random 16)
APP_DB_PASSWORD=$(random 16)
SECRET_KEY=$(random 32)
LLM_PROVIDER=gigachat
LLM_MODEL=GigaChat-2-Max
GIGACHAT_AUTH_KEY=
ENV
    )
fi
# the shell's variables win over .env in compose: take the ones the stand was made with
MOODLE_PORT=$(from_env MOODLE_PORT) APP_PORT=$(from_env APP_PORT)
export MOODLE_PORT="${MOODLE_PORT:-8080}" APP_PORT="${APP_PORT:-8000}"
moodle_url=http://$host:$MOODLE_PORT
app_url=http://$host:$APP_PORT
[ "$(from_env MOODLE_URL)" = "$moodle_url" ] \
    || die "в .env другой адрес: MOODLE_URL=$(from_env MOODLE_URL), а не $moodle_url. Запустите с тем же адресом"

step "Собираю образы (в первый раз — несколько минут)"
docker compose build
step "Запускаю контейнеры"
docker compose up -d
step "Жду Moodle: в первый раз он ставит базу несколько минут"
wait_for 1800 Moodle docker compose exec -T moodle curl -fsS http://127.0.0.1:8080/login/index.php
wait_for 120 "Приложение" app_opens http://localhost:8000/api/health
app_opens "$moodle_url/mod/lti/certs.php" > /dev/null 2>&1 \
    || die "приложение не достаёт до Moodle по адресу $moodle_url: проверьте адрес и межсетевой экран"

step "Веб-сервисы Moodle и регистрация инструмента"
sh moodle/setup_ws.sh
TOOL_URL=$app_url sh moodle/register_lti.sh
wait_for 120 "Приложение" app_opens http://localhost:8000/api/health

# the mark lives in Moodle's database: it goes away together with the demo course
seeded=$(in_moodle admin/cli/cfg.php --name=irip_demo 2> /dev/null < /dev/null || true)
if [ "$seeded" != 1 ]; then
    step "Вид СДО"
    docker compose cp moodle/mirea-gerb.png moodle:/tmp/mirea-gerb.png
    in_moodle < moodle/sdo_look.php
    step "Демо-курс: задачи, студенты и работы"
    # the course makes its accounts with password = login; they are replaced right below
    in_moodle admin/cli/cfg.php --name=passwordpolicy --set=0 < /dev/null
    sh moodle/asd_seed.sh
fi
if [ "$seeded" != 1 ] || [ ! -s demo-accounts.txt ]; then
    step "Случайные пароли демо-аккаунтов"
    rm -f demo-accounts.txt
    (umask 077 && in_moodle < moodle/public_passwords.php > demo-accounts.txt)
fi
if [ "$seeded" != 1 ]; then
    step "Практика со всеми видами результатов"
    sh moodle/asd_full.sh
    in_moodle admin/cli/cfg.php --name=irip_demo --set=1 < /dev/null
fi

spent=$(($(date +%s) - started))
cat << DONE

Готово за $((spent / 60)) мин $((spent % 60)) с.
  Moodle:    $moodle_url
  Аккаунты:  $(pwd)/demo-accounts.txt (логин и пароль в строке; преподаватель — teacher1, студенты — asd01…asd12)
  Куда идти: войти → «Алгоритмы и структуры данных (часть 3/3)» → «Практика. Обходы графа (BFS/DFS)»
DONE
