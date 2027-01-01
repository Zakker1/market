#!/bin/sh
# Our own map of Kazakhstan for /map (ADR-0025): one PMTiles file cut out of the free daily Protomaps build of
# OpenStreetMap. Visitors then ask no outside tile server. Only the needed part is downloaded.
#   sh deploy/get-map.sh           # first time; deploy.sh runs it by itself when the file is missing
#   sh deploy/get-map.sh           # again once or twice a year to refresh the streets
set -eu
cd "$(dirname "$0")"
mkdir -p maps
chmod 755 maps
image=ghcr.io/protomaps/go-pmtiles:latest
rm -f maps/new.pmtiles
# Builds are kept for about a week, and today's may not be ready yet.
for back in 1 2 3 4 5 6; do
  day=$(date -u -d "@$(( $(date +%s) - back * 86400 ))" +%Y%m%d)
  echo "Карта: пробуем сборку $day…"
  if docker run --rm -v "$PWD/maps:/maps" "$image" extract "https://build.protomaps.com/$day.pmtiles" \
      /maps/new.pmtiles --bbox=46.4,40.5,87.4,55.5 --maxzoom=12; then
    docker run --rm -v "$PWD/maps:/maps" "$image" verify /maps/new.pmtiles
    docker run --rm --entrypoint sh -v "$PWD/maps:/maps" caddy:2-alpine \
      -c "chmod 644 /maps/new.pmtiles && mv /maps/new.pmtiles /maps/kazakhstan.pmtiles"  # the file belongs to root
    ls -lh maps/kazakhstan.pmtiles
    echo "Карта готова: /tiles/kazakhstan.pmtiles"
    exit 0
  fi
done
echo "Не удалось скачать карту. Сайт работает, но /map будет без подложки. Повторите: sh deploy/get-map.sh"
exit 1
