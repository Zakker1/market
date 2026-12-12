#!/bin/sh
# Nightly backup: database dump + photos, kept KEEP_DAYS days. Every dump is checked by reading its table of contents.
# Copy /backups to a second place in Kazakhstan (another data centre or S3 storage in KZ):
# one copy on the same disk is not a backup. A test restore once a month: docs/DEPLOY.md.
set -eu
stamp=$(date -u +%Y%m%d-%H%M)
dir=/backups
mkdir -p "$dir"
pg_dump -h db -U sauda -d sauda -Fc -f "$dir/db-$stamp.dump"
pg_restore --list "$dir/db-$stamp.dump" > /dev/null   # a broken dump fails today, not on the day of restore
tar -czf "$dir/media-$stamp.tgz" -C /media .
find "$dir" -type f -mtime +"${KEEP_DAYS:-14}" -delete
date -u +%s > "$dir/last_success"
echo "backup ok $stamp $(du -sh "$dir" | cut -f1)"
