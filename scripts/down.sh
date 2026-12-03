#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

docker compose down -v --remove-orphans
echo "=== Verificação: docker ps ==="
docker ps
echo "=== Verificação: docker volume ls ==="
docker volume ls
