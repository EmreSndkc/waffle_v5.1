#!/bin/bash
# Yedeği gerçekten dener: notları siler, yedekten geri getirir, sayfayı yeniden açar.
#   docker compose up --build --wait && ops/backup_test.sh
# Yalnızca deneme kurulumunda çalıştırın: notları siler ve sonunda veritabanlarını değiştirir.
set -euo pipefail
sql() { docker compose exec -T db-primary psql -U waffle -d "$1" -v ON_ERROR_STOP=1 -qtAc "$2"; }
check() { if [ "$2" = "$3" ]; then echo "  TAMAM  $1  [$2]"; else echo "  HATA   $1: beklenen $3, gelen $2"; exit 1; fi; }
SUMMARY="SELECT count(*) || ' not, toplam ' || sum(score) FROM outcomes_studentgrade"

docker compose exec -T web python manage.py seed_demo > /dev/null
before=$(sql waffle "$SUMMARY")
docker compose exec -T backup /ops/backup.sh once

echo 'Bütün notlar yanlışlıkla siliniyor'
sql waffle 'DELETE FROM outcomes_studentgrade'
check 'Primary boş' "$(sql waffle 'SELECT count(*) FROM outcomes_studentgrade')" 0
for _ in $(seq 50); do
  replica=$(docker compose exec -T db-replica psql -U waffle -d waffle -qtAc 'SELECT count(*) FROM outcomes_studentgrade')
  [ "$replica" = 0 ] && break || sleep 0.2
done
check 'Silme replikaya da gitti: replika yedek değildir' "$replica" 0

echo 'Yedekten dönülüyor'
docker compose exec -T backup /ops/restore.sh latest waffle_geri
check 'Notlar yedekte duruyor' "$(sql waffle_geri "$SUMMARY")" "$before"
docker compose stop web
sql postgres 'ALTER DATABASE waffle RENAME TO waffle_bozuk'
sql postgres 'ALTER DATABASE waffle_geri RENAME TO waffle'
docker compose up --wait web
check 'Uygulama geri yüklenen veriyle çalışıyor' "$(sql waffle "$SUMMARY")" "$before"
docker compose exec -T web python manage.py migrate --check
sql postgres 'DROP DATABASE waffle_bozuk'
echo 'Yedekleme denemesi geçti.'
