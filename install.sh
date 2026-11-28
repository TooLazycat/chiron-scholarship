#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${CHIRON_INSTALL_PYTHON:-}" ]; then
    exec "$CHIRON_INSTALL_PYTHON" "$base/scripts/install.py" "$@"
fi
for candidate in python3 python3.15 python3.14 python3.13 python3.12 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3,12))' 2>/dev/null; then
        exec "$candidate" "$base/scripts/install.py" "$@"
    fi
done
echo "Python 3.12 or newer is required." >&2
exit 1
