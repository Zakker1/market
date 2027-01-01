#!/bin/sh
# Update and start production on the server (run as "sauda" from anywhere inside the repository):
#   sh deploy/deploy.sh            # pull master, build, start, wait for /health/ready
#   sh deploy/deploy.sh <commit>   # deploy a specific commit or tag (also the way back after a bad release)
# Monitoring (GlitchTip, Prometheus, Alertmanager) starts too when deploy/monitoring/alertmanager.yml exists.
set -eu
cd "$(dirname "$0")/.."
test -f deploy/.env || { echo "Нет deploy/.env: скопируйте deploy/env.example и заполните"; exit 1; }
ref=${1:-origin/master}
git fetch --quiet origin
git checkout --quiet --detach "$ref"
export SAUDA_RELEASE=$(git rev-parse --short HEAD)

files="-f deploy/docker-compose.prod.yml"
if [ -f deploy/monitoring/alertmanager.yml ]; then
  files="$files -f deploy/docker-compose.monitoring.yml"
  # secrets for Prometheus and Alertmanager come from deploy/.env, files are readable only by their containers
  umask 077
  grep -E '^SAUDA_METRICS_TOKEN=' deploy/.env | cut -d= -f2- | tr -d '\r\n' > deploy/monitoring/metrics_token
  grep -E '^ALERT_TELEGRAM_TOKEN=' deploy/.env | cut -d= -f2- | tr -d '\r\n' > deploy/monitoring/telegram_token
  chmod 644 deploy/monitoring/metrics_token deploy/monitoring/telegram_token  # containers run as other users
fi
DC="docker compose $files --env-file deploy/.env"

if [ ! -f deploy/maps/kazakhstan.pmtiles ]; then
  sh deploy/get-map.sh || true   # no map is not a reason to stop the release
fi

$DC build --pull app
# The new version changes the database when it starts: a fresh copy first, otherwise a failed release costs up to a day
# of data. A failed copy stops the deploy. Nothing to copy on the very first start.
if [ -n "$($DC ps -q --status running backup)" ]; then
  $DC exec -T backup sh /backup.sh
fi
$DC up -d --remove-orphans
echo "Ждём готовности приложения ($SAUDA_RELEASE)…"
for i in $(seq 1 60); do
  if $DC exec -T app python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8010/api/v1/health/ready')" 2>/dev/null; then
    echo "Готово: версия $SAUDA_RELEASE работает."
    docker image prune -f >/dev/null
    exit 0
  fi
  sleep 3
done
echo "Приложение не поднялось за 3 минуты. Последние строки лога:"
$DC logs --tail 60 app
echo "Откат: sh deploy/deploy.sh <предыдущий коммит>; если испорчены данные: sh deploy/restore.sh (копия снята перед этим обновлением)"
exit 1
