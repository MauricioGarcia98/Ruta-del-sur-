#!/usr/bin/env bash
# Envoltorio de cada paso del workflow plataforma: corre el script del paso con -eo pipefail y deja su salida en
# estado/plataforma.log (que el último paso filtra y commitea para poder diagnosticar sin acceso a los logs de Actions).
set -o pipefail
mkdir -p "$GITHUB_WORKSPACE/estado"
echo "=== ${GITHUB_ACTION:-paso}" >> "$GITHUB_WORKSPACE/estado/plataforma.log"
bash --noprofile --norc -eo pipefail "$1" 2>&1 | tee -a "$GITHUB_WORKSPACE/estado/plataforma.log"
