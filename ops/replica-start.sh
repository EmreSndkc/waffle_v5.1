#!/bin/bash
# Replika: ilk açılışta primary'nin kopyasını alır, sonra WAL akışını izleyerek salt okunur çalışır.
# Sıfırdan kurmak için: docker compose rm -sf db-replica && docker volume rm waffle_replica-data
set -euo pipefail
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  until pg_isready -q -h "$PRIMARY_HOST" -p "${PRIMARY_PORT:-5432}"; do sleep 1; done
  # -R: standby.signal ve bağlantı bilgisini yazar; -X stream: kopya sırasındaki yazmaları da alır
  PGPASSWORD="$REPLICATION_PASSWORD" pg_basebackup -R -X stream -c fast -D "$PGDATA" \
    -d "host=$PRIMARY_HOST port=${PRIMARY_PORT:-5432} user=replicator application_name=replica1"
fi
chmod 0700 "$PGDATA"
exec postgres -c hot_standby_feedback=on "$@"
