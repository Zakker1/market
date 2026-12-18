#!/bin/sh
# Nightly backup: database dump + photos, kept KEEP_DAYS days. Every dump is checked by reading its table of contents.
# The offsite container copies /backups to a second place in Kazakhstan (BACKUP_REMOTE in deploy/.env):
# one copy on the same disk is not a backup. Test restore once a month: deploy/restore.sh, docs/LAUNCH.md.
set -eu
stamp=$(date -u +%Y%m%d-%H%M)
dir=/backups
mkdir -p "$dir" "$dir/metrics"
pg_dump -h db -U sauda -d sauda -Fc -f "$dir/db-$stamp.dump.part"
pg_restore --list "$dir/db-$stamp.dump.part" > /dev/null   # a broken dump fails today, not on the day of restore
mv "$dir/db-$stamp.dump.part" "$dir/db-$stamp.dump"
tar -czf "$dir/media-$stamp.tgz.part" -C /media . && mv "$dir/media-$stamp.tgz.part" "$dir/media-$stamp.tgz"
( cd "$dir" && sha256sum "db-$stamp.dump" "media-$stamp.tgz" > "sha256-$stamp.txt" )
find "$dir" -maxdepth 1 -type f -mtime +"${KEEP_DAYS:-14}" -delete
now=$(date -u +%s)
echo "$now" > "$dir/last_success"
# for Prometheus (node-exporter textfile collector): alert SaudaBackupOld
printf '# TYPE sauda_backup_last_success_seconds gauge\nsauda_backup_last_success_seconds %s\n' "$now" \
  > "$dir/metrics/backup.prom.tmp" && mv "$dir/metrics/backup.prom.tmp" "$dir/metrics/backup.prom"
echo "backup ok $stamp $(du -sh "$dir" | cut -f1)"
