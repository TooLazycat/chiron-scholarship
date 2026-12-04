#!/bin/bash
set -euo pipefail

# CHIRON remains on loopback. Use only behind the builder's managed HTTPS ingress.
chiron-remote-mcp --data-dir /opt/chiron/public-data --host 127.0.0.1 --port 8787 &
backend=$!
nginx -e stderr -c /opt/chiron/nginx.conf -g 'daemon off;' &
frontend=$!

stop() {
    trap - EXIT
    kill -TERM "$backend" 2>/dev/null || true
    kill -QUIT "$frontend" 2>/dev/null || true
    wait "$backend" "$frontend" 2>/dev/null || true
}
trap stop EXIT
trap 'exit 0' INT TERM

wait -n "$backend" "$frontend" || true
exit 1
