#!/bin/sh
# Enables Moodle web services and writes both tokens into ./.env (run from the root of the repository).
# Idempotent: existing services and tokens are reused. Tokens are not printed.
set -eu
umask 077
out=$(docker compose exec -T moodle php < moodle/setup_ws.php)
for key in MOODLE_WS_TOKEN MOODLE_ADMIN_WS_TOKEN; do
    value=$(printf '%s\n' "$out" | sed -n "s/^$key=\([0-9a-f]\{32\}\)$/\1/p")
    [ -n "$value" ] || { echo "no $key in setup_ws.php output" >&2; exit 1; }
    if grep -q "^$key=" .env; then
        sed -i "s|^$key=.*|$key=$value|" .env
    else
        echo "$key=$value" >> .env
    fi
done
echo "tokens written to .env"
