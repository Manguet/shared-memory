#!/usr/bin/env bash
# Lance un script Python du plugin avec le bon interpréteur (python3, python ou py -3), sur
# Linux, macOS et Windows (Git Bash). Utilisé par les hooks et le serveur MCP.
HERE="$(cd "${BASH_SOURCE[0]%/*}" && pwd)"   # sans dirname (outil externe)
# shellcheck source=lib.sh
source "$HERE/lib.sh"
python3 "$@"
