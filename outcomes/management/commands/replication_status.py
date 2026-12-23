"""Replikasyon durumu: demo ve bakım için. Bir sunucu kapalı olsa da diğerini gösterir."""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connections

from outcomes.replication import CONNECTION_ERRORS, PRIMARY, REPLICA, replica_configured


class Command(BaseCommand):
    help = 'Primary ve replikanın durumunu ve replikanın ne kadar geride olduğunu gösterir (PostgreSQL).'

    def handle(self, *args, **options):
        if not replica_configured():
            self.stdout.write('Replika tanımlı değil (POSTGRES_REPLICA_HOST boş); her şey primary\'den okunuyor.')
            return
        self._show('Primary', PRIMARY, """
            SELECT COALESCE(string_agg(format('%s bağlı (%s, %s), %s bayt geride', application_name, state,
                                              sync_state, pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)), '; '),
                            'bağlı replika yok')
            FROM pg_stat_replication""")
        self._show('Replika', REPLICA, f"""
            SELECT format('%s, WAL konumu %s, son uygulanan transaction %s',
                          CASE WHEN pg_is_in_recovery() THEN 'salt okunur' ELSE 'YAZILABİLİR (primary olmuş)' END,
                          pg_last_wal_replay_lsn(),
                          COALESCE(to_char(pg_last_xact_replay_timestamp() AT TIME ZONE '{settings.TIME_ZONE}',
                                           'DD.MM.YYYY HH24:MI:SS'), 'yok'))""")

    def _show(self, label, alias, sql):
        try:
            with connections[alias].cursor() as cursor:
                cursor.execute(sql)
                self.stdout.write(f'{label}: çalışıyor, {cursor.fetchone()[0]}')
        except CONNECTION_ERRORS:
            self.stdout.write(self.style.ERROR(f'{label}: ulaşılamıyor'))
