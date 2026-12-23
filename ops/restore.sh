#!/bin/bash
# Yedeği YENİ bir veritabanına geri yükler; çalışan veritabanına dokunmaz.
#   docker compose exec backup /ops/restore.sh latest waffle_geri
#   docker compose exec backup /ops/restore.sh waffle-2026-12-23.dump waffle_geri
# Sonra ne yapılacağı: docs/backup.md
set -euo pipefail
DIR=${BACKUP_DIR:-/backups}
[ $# -eq 2 ] || { echo "Kullanım: restore.sh <latest | dosya adı> <yeni veritabanı adı>" >&2; exit 2; }
file=$1 target=$2
[ "$file" != latest ] || file=$(ls -1 "$DIR"/waffle-*.dump | sort | tail -n 1)
file=$DIR/$(basename "$file")
export PGHOST=${RESTORE_HOST:-db-primary} PGPORT=${RESTORE_PORT:-5432}

createdb "$target"  # aynı adda veritabanı varsa burada durur
if ! pg_restore --exit-on-error --single-transaction --no-owner --dbname="$target" "$file"; then
  dropdb "$target"
  echo 'Geri yükleme başarısız; yarım kalan veritabanı silindi.' >&2
  exit 1
fi
psql -d "$target" -qtAc "SELECT format('%s öğrenci, %s not geri yüklendi.',
  (SELECT count(*) FROM outcomes_user WHERE role = 'STUDENT'), (SELECT count(*) FROM outcomes_studentgrade))"
echo "Kaynak: $(basename "$file")   Hedef: $target"
