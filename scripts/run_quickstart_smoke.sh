#!/usr/bin/env bash
# CI: run the documented one-command install against the images just published
# for this commit or release tag, then check a new user can reach and use it.
#
# Required: EXPECTED_IMAGE_TAG, the tag (or bash pattern, e.g. sha-*) quickstart.sh
# must choose for this checkout.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env.docker"
FRONTEND_PORT="${FRONTEND_PORT:-18082}"
BASE_URL="http://127.0.0.1:${FRONTEND_PORT}"
COOKIE_JAR="$(mktemp)"
COMPOSE=(
  "$ROOT_DIR/scripts/docker-compose-enabled-markets.sh" --env-file "$ENV_FILE"
  -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.release.yml
)
: "${EXPECTED_IMAGE_TAG:?set EXPECTED_IMAGE_TAG}"

cleanup() {
  cd "$ROOT_DIR"
  if [[ -f "$ENV_FILE" ]]; then
    "${COMPOSE[@]}" ps -a || true
    "${COMPOSE[@]}" logs --tail=80 || true
    "${COMPOSE[@]}" down -v >/dev/null 2>&1 || true
  fi
  rm -f "$COOKIE_JAR"
}
trap cleanup EXIT

[[ ! -f "$ENV_FILE" ]] || { echo "Refusing to run: $ENV_FILE already exists." >&2; exit 1; }

FRONTEND_PORT="$FRONTEND_PORT" bash "$ROOT_DIR/scripts/quickstart.sh"

env_value() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1; }

chosen="$(env_value APP_IMAGE_TAG)"
# Unquoted on purpose: EXPECTED_IMAGE_TAG may be a pattern such as sha-*.
# shellcheck disable=SC2053
[[ "$chosen" == $EXPECTED_IMAGE_TAG ]] || {
  echo "quickstart chose image tag '$chosen', expected '$EXPECTED_IMAGE_TAG'" >&2
  exit 1
}

index_html="$(curl -fsS "$BASE_URL/")" || { echo "Frontend did not respond" >&2; exit 1; }
[[ "$index_html" == *'<div id="root">'* ]] || { echo "Frontend did not serve the app" >&2; exit 1; }

BOOTSTRAP_BODY="$(python3 -c 'import json,sys; print(json.dumps({
    "server_password":sys.argv[1],
    "email":"quickstart-smoke@example.invalid",
    "password":"quickstart-smoke-account-password",
}))' "$(env_value SERVER_AUTH_PASSWORD)")"
BOOTSTRAP_PAYLOAD="$(curl -fsS -H 'Content-Type: application/json' \
  -d "$BOOTSTRAP_BODY" "$BASE_URL/api/v1/auth/bootstrap")" \
  || { echo "Initial administrator setup failed" >&2; exit 1; }
ENROLLMENT_TOKEN="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["enrollment_token"])' "$BOOTSTRAP_PAYLOAD")"
TOTP_SECRET="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["secret"])' "$BOOTSTRAP_PAYLOAD")"
MFA_CODE="$(python3 -c '
import base64,hashlib,hmac,sys,time
secret=sys.argv[1]
key=base64.b32decode(secret + "=" * (-len(secret) % 8))
counter=int(time.time() // 30)
digest=hmac.new(key,counter.to_bytes(8,"big"),hashlib.sha1).digest()
offset=digest[-1] & 15
value=int.from_bytes(digest[offset:offset+4],"big") & 0x7fffffff
print(f"{value % 1000000:06d}")
' "$TOTP_SECRET")"
ENROLLMENT_BODY="$(python3 -c 'import json,sys; print(json.dumps({
    "enrollment_token":sys.argv[1],
    "code":sys.argv[2],
}))' "$ENROLLMENT_TOKEN" "$MFA_CODE")"
curl -fsS -c "$COOKIE_JAR" -H 'Content-Type: application/json' \
  -d "$ENROLLMENT_BODY" \
  "$BASE_URL/api/v1/auth/mfa/enrollment/complete" >/dev/null \
  || { echo "Initial administrator MFA setup failed" >&2; exit 1; }

curl -fsS -b "$COOKIE_JAR" "$BASE_URL/api/v1/runtime/bootstrap-status" \
  | python3 -c 'import json, sys; p = json.load(sys.stdin); assert p["bootstrap_required"] is True and p["enabled_markets"] == ["US"], p' \
  || { echo "A fresh install did not offer the first-run bootstrap for US" >&2; exit 1; }

echo "Quickstart smoke passed ($chosen)."
