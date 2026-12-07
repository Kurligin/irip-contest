#!/bin/sh
# Registers the tool in Moodle and writes LTI_* to .env (README step 6), then recreates app and
# worker with them. Run from /opt/irip; safe to run again.
#   TOOL_URL=https://app.<домен> sh moodle/register_lti.sh
set -eu
: "${TOOL_URL:?set TOOL_URL, e.g. https://app.irip.kurligin.ru}"
PEM=$(docker compose exec -T app python -c "from app.lti import keys; from cryptography.hazmat.primitives import serialization as s; print(keys.tool_key().public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo).decode().strip())")
docker compose exec -T -e TOOL_URL="$TOOL_URL" -e TOOL_PUBLIC_KEY="$PEM" moodle php < moodle/register_lti.php \
  | grep '^LTI_' | while IFS= read -r line; do
      sed -i "/^${line%%=*}=/d" .env && printf '%s\n' "$line" >> .env
    done
echo "LTI lines in .env: $(grep -c '^LTI_' .env)"   # 6
docker compose up -d app worker
