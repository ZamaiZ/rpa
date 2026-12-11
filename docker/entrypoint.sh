#!/bin/sh
# Prepara /data na primeira execução e entrega o controle ao comando do container.
set -e

mkdir -p /data/.local /data/profile /data/xdg /data/downloads /data/input
if [ ! -f /data/config.local.json ]; then
    cp /app/config.docker.json /data/config.local.json
    echo "config.local.json criado em /data a partir do modelo do container."
fi
# Restos de uma parada brusca impedem o Xvfb de subir.
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99

exec "$@"
