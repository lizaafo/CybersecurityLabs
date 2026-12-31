#!/bin/bash
# Run the HIT assignment on this Mac. Local outputs stay in reports/ until checked.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$HOME/.docker/bin:/opt/homebrew/bin:$PATH"
mkdir -p reports exports report_assets
exec > >(tee -a reports/setup.log) 2>&1
trap 'echo "Stopped. See reports/setup.log and the last run log. Existing runs are preserved."' ERR
if [[ -f .env || -n "${DOCKER_HOST:-}" ]]; then
    echo 'Use the unmodified local settings (no .env or DOCKER_HOST).'
    exit 1
fi
uv sync --locked --extra dev
.venv/bin/python -m pytest -q
.venv/bin/python run_study.py benchmark
case "$(docker context inspect --format '{{.Endpoints.docker.Host}}')" in
    unix://*) ;;
    *) echo "Select a local Docker Desktop context first."; exit 1 ;;
esac
docker info --format 'Local Docker {{.ServerVersion}}'
docker compose up -d --no-recreate redpanda clickstack redpanda-init
docker compose ps -a
.venv/bin/python run_study.py measure
echo "ClickStack is available on http://127.0.0.1:8080/dashboards/import"
echo "Use dashboards/lab5_clickstack.json. Leave Docker running until the figures are captured."
