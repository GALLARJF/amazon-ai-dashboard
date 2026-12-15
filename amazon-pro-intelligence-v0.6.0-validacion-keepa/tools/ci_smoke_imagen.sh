#!/usr/bin/env bash
# AHT-PRO-ONBOARDING-006 · build REAL de la imagen y smoke test SINTÉTICO. NO publica la imagen. NO usa secretos reales: todo se genera aquí, se enmascara y se descarta.
# Uso (desde el directorio de la aplicación):  tools/ci_smoke_imagen.sh
set -euo pipefail
IMG=amazon-pro:ci-006
mask() { [ -n "${GITHUB_ACTIONS:-}" ] && echo "::add-mask::$1" || true; }
cleanup() { docker rm -f aht-smoke aht-smoke-nokey >/dev/null 2>&1 || true; docker volume rm -f aht-smoke-vol >/dev/null 2>&1 || true; docker rmi -f "$IMG" >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "== 1. docker build (hash-pinned, solo ruedas) =="
docker build --pull=false -t "$IMG" .

echo "== 2. usuario no root y dependencias de ejecución =="
test "$(docker run --rm --entrypoint id "$IMG" -u)" = 10001
docker run --rm --entrypoint python "$IMG" -c "
import cryptography, segno, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
assert cryptography.__version__ == '51.0.1', cryptography.__version__
assert segno.__version__ == '1.6.6', segno.__version__
import backend.identidad, backend.store, server
print('deps runtime OK', sys.version.split()[0])"
docker run --rm --entrypoint python "$IMG" -m pip check
docker run --rm --entrypoint sh "$IMG" -c 'test -w /data && test -w /app/data; if touch /etc/aht_no 2>/dev/null; then echo "ERROR: escribe en /etc"; exit 1; fi; echo "usuario app: escribe solo en /data y /app/data"'

echo "== 3. secretos SINTÉTICOS de un solo uso =="
SEED=$(python3 - <<'PY'
import base64, os
print("v1:" + base64.b64encode(os.urandom(32)).decode())
PY
)
ADMINPW="Sint-7!Aa-$(python3 -c 'import secrets;print(secrets.token_urlsafe(18))')"
MFA=$(python3 -c 'import base64,json,os;print(json.dumps({"admin":base64.b32encode(os.urandom(20)).decode()}))')
mask "$SEED"; mask "$ADMINPW"; mask "$MFA"

echo "== 4. arranca con ONBOARDING sintético y responde a /healthz =="
# disco compartido simulado (volumen con una BD «anterior» sintética): la demo usa su propio subdirectorio creado por el servidor como uid 10001
docker volume create aht-smoke-vol >/dev/null
docker run --rm -v aht-smoke-vol:/data --entrypoint python "$IMG" -c "
import sys; sys.path.insert(0,'/app')
from backend.store import Store
s=Store('/data/amazon_pro.db', require_mfa=False); s.create_account('cuenta-anterior','anterior','x'); s.db.commit(); s.db.close()"
OLDSHA=$(docker run --rm -v aht-smoke-vol:/data --entrypoint sha256sum "$IMG" /data/amazon_pro.db)
docker run -d --name aht-smoke -v aht-smoke-vol:/data -p 10000:10000 -e PORT=10000 -e AMAZON_PRO_PUBLIC_HOST=smoke.example.com -e AMAZON_PRO_STAGING=1 \
  -e AMAZON_PRO_ONBOARDING=1 -e AMAZON_PRO_SEED_KEY="$SEED" -e AMAZON_PRO_MFA_CONFIG="$MFA" -e AMAZON_PRO_ADMIN_PASSWORD="$ADMINPW" \
  -e AMAZON_PRO_DB=/data/demo/amazon_pro.db -e AMAZON_PRO_BACKUP_DIR=/data/demo/backups "$IMG" >/dev/null
ok=0; code=000
for i in $(seq 1 40); do
  code=$(curl -s -o /tmp/h.txt -w '%{http_code}' -H "Host: smoke.example.com" http://127.0.0.1:10000/healthz || true)
  [ "$code" = 200 ] && { ok=1; break; }; sleep 1
done
[ "$ok" = 1 ] || { echo "::error::healthz=$code"; docker logs aht-smoke 2>&1 | sed -e "s|$SEED|***|g" -e "s|$ADMINPW|***|g" | tail -30; exit 1; }
echo "healthz 200"
test "$(docker exec aht-smoke id -u)" = 10001
echo "-- /alta sirve la página pública y no revela datos; sin sesión /api/admin/usuarios no entrega nada"
test "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: smoke.example.com' -H 'X-Forwarded-Proto: https' http://127.0.0.1:10000/alta)" = 200
c=$(curl -s -o /tmp/u.txt -w '%{http_code}' -H 'Host: smoke.example.com' -H 'X-Forwarded-Proto: https' http://127.0.0.1:10000/api/admin/usuarios); test "$c" != 200
! grep -qF "$SEED" /tmp/u.txt
echo "-- la clave sintética y la contraseña no aparecen en los logs del contenedor"
! docker logs aht-smoke 2>&1 | grep -qF -e "$SEED" -e "$ADMINPW"
test "$(docker exec aht-smoke stat -c '%u:%a' /data/demo)" = "10001:700"
docker exec aht-smoke test -f /data/demo/amazon_pro.db
docker rm -f aht-smoke >/dev/null
NEWSHA=$(docker run --rm -v aht-smoke-vol:/data --entrypoint sha256sum "$IMG" /data/amazon_pro.db)
test "$OLDSHA" = "$NEWSHA" || { echo "::error::la BD anterior del volumen cambió"; exit 1; }
test "$(docker run --rm -v aht-smoke-vol:/data --entrypoint sh "$IMG" -c 'ls /data | tr "\n" " "')" = "amazon_pro.db demo " || { echo "::error::ficheros inesperados junto a la BD anterior"; exit 1; }
echo "BD anterior del volumen intacta; la demo vive en /data/demo (uid 10001, modo 700)"

echo "== 5. fail-closed: ONBOARDING sin clave maestra NO arranca =="
set +e
docker run --name aht-smoke-nokey -e PORT=10000 -e AMAZON_PRO_PUBLIC_HOST=smoke.example.com -e AMAZON_PRO_STAGING=1 -e AMAZON_PRO_ONBOARDING=1 \
  -e AMAZON_PRO_MFA_CONFIG="$MFA" -e AMAZON_PRO_ADMIN_PASSWORD="$ADMINPW" -e AMAZON_PRO_DB=/data/s.db "$IMG" >/tmp/nokey.txt 2>&1
rc=$?; set -e
test "$rc" != 0 || { echo "::error::arrancó sin clave maestra"; exit 1; }
grep -q SEED_KEY_AUSENTE /tmp/nokey.txt || { echo "::error::no se informó SEED_KEY_AUSENTE"; tail -5 /tmp/nokey.txt; exit 1; }
echo "fail-closed OK (rc=$rc, SEED_KEY_AUSENTE)"
echo "SMOKE IMAGEN OK · imagen descartada, sin publicar"
