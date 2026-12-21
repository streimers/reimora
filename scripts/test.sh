#!/bin/sh
# Tests im Hermes-Add-on (Dev-Libs liegen in /config/.hermes/cache/devlibs, openpyxl in mietwohnung/pylibs)
cd "$(dirname "$0")/.." || exit 1
PYTHONPATH=/config/.hermes/cache/devlibs:/config/.hermes/mietwohnung/pylibs exec python3 -m pytest -q -p no:cacheprovider "$@"
