#!/bin/sh
# Restore from a backup made by backup.sh. Run on the server from the repository root:
#   sh deploy/restore.sh                 # list available copies
#   sh deploy/restore.sh 20261218-0300   # restore the database and photos of that copy (asks to confirm)
#   sh deploy/restore.sh 20261218-0300 --check   # monthly test: restore into a scratch database, count rows, drop it
# A real restore stops the app for the time of the restore and replaces the current data.
set -eu
cd "$(dirname "$0")"
DC="docker compose -f docker-compose.prod.yml --env-file .env"
stamp=${1:-}
if [ -z "$stamp" ]; then
  $DC exec -T backup sh -c 'ls -1 /backups | grep -E "^db-.*\.dump$" | sed "s/^db-//; s/\.dump$//"'
  exit 0
fi
$DC exec -T backup sh -c "cd /backups && sha256sum -c sha256-$stamp.txt"
if [ "${2:-}" = "--check" ]; then
  $DC exec -T backup sh -c "
    set -e
    dropdb -h db -U sauda --if-exists sauda_restore_check
    createdb -h db -U sauda sauda_restore_check
    pg_restore -h db -U sauda -d sauda_restore_check --no-owner /backups/db-$stamp.dump
    psql -h db -U sauda -d sauda_restore_check -tAc \"select 'accounts', count(*) from accounts union all select 'listings', count(*) from listings\"
    dropdb -h db -U sauda sauda_restore_check
    tar -tzf /backups/media-$stamp.tgz | wc -l | sed 's/^/photos files: /'"
  echo "Проверка копии $stamp прошла. Запишите результат в docs/JOURNAL.md."
  exit 0
fi
printf "Восстановить копию %s поверх текущих данных? Введите yes: " "$stamp"
read -r answer
[ "$answer" = "yes" ] || { echo "Отменено"; exit 1; }
$DC stop app
$DC exec -T backup sh -c "pg_restore -h db -U sauda -d sauda --clean --if-exists --no-owner /backups/db-$stamp.dump"
$DC run --rm --no-deps --entrypoint sh -v sauda_media:/media-rw backup -c \
  "find /media-rw -mindepth 1 -delete && tar -xzf /backups/media-$stamp.tgz -C /media-rw"
$DC start app
echo "Восстановлено из $stamp. Проверьте сайт: объявления и фото."
