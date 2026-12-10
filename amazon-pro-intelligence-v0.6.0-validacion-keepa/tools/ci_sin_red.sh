#!/usr/bin/env bash
# Ejecuta un comando en un namespace de red NUEVO con solo loopback: no hay ruta a Internet ni DNS, pero el agente del runner conserva su red.
# Uso: tools/ci_sin_red.sh python tests/x_test.py   (requiere sudo, unshare e iproute2: ubuntu-latest los tiene)
set -euo pipefail
U=$(id -u); G=$(id -g)
exec sudo -E unshare --net -- env "PATH=$PATH" bash -c 'ip link set lo up && exec setpriv --reuid="$0" --regid="$1" --clear-groups -- "${@:2}"' "$U" "$G" "$@"
