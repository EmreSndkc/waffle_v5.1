#!/bin/bash
# Her gece 03:00'te veritabanı yedeği alır ve son 7 günü saklar.
#   docker compose exec backup /ops/backup.sh once      # şimdi yedek al (bugünkünün yerine geçer)
#
# Yedek replikadan alınır, primary yavaşlamaz. Replika kapalıysa ya da primary'yi izlemiyorsa
# (verisi eski olabilir) primary'den alınır; primary de kapalıysa replikadaki son hâl saklanır.
set -uo pipefail
DIR=${BACKUP_DIR:-/backups}
KEEP=${BACKUP_KEEP:-7}
SERVERS=${BACKUP_SERVERS:-"db-replica:5432 db-primary:5432"}

log() { echo "$(date '+%d.%m.%Y %H:%M:%S') $*"; }

is_current() {
  [ "$(psql -h "$1" -p "$2" -qtAc "SELECT NOT pg_is_in_recovery()
      OR EXISTS (SELECT FROM pg_stat_wal_receiver WHERE status = 'streaming')" 2>/dev/null)" = t ]
}

backup_once() {
  local file="$DIR/waffle-$(date +%F).dump" any server host port
  mkdir -p "$DIR"
  for any in no yes; do
    for server in $SERVERS; do
      host=${server%:*} port=${server#*:}
      [ "$any" = yes ] || is_current "$host" "$port" || continue
      # Dosya ancak tam ve okunabilirse eskisinin yerine geçer
      if pg_dump -h "$host" -p "$port" --format=custom --file="$file.partial" \
          && pg_restore --list "$file.partial" > /dev/null; then
        chmod 600 "$file.partial" && mv "$file.partial" "$file"
        ls -1 "$DIR"/waffle-*.dump | sort -r | tail -n +$((KEEP + 1)) | xargs -r rm --
        log "Yedek alındı: $(basename "$file"), $(du -h "$file" | cut -f1), kaynak $host"
        return 0
      fi
      rm -f "$file.partial"
    done
  done
  log 'HATA: yedek alınamadı, hiçbir sunucuya ulaşılamadı. Eski yedekler duruyor.' >&2
  return 1
}

if [ "${1:-}" = once ]; then
  backup_once
  exit
fi

trap 'exit 0' TERM INT
[ -s "$DIR/waffle-$(date +%F).dump" ] || next=now
while true; do
  if [ "${next:-}" != now ]; then
    seconds=$(($(date -d '03:00' +%s) - $(date +%s)))
    [ $seconds -gt 0 ] || seconds=$(($(date -d 'tomorrow 03:00' +%s) - $(date +%s)))
    log "Sıradaki yedek $((seconds / 3600)) saat $((seconds % 3600 / 60)) dakika sonra."
    sleep $seconds & wait $!
  fi
  until backup_once; do sleep 600 & wait $!; done  # başarısızsa 10 dakikada bir yeniden dene
  next=
done
