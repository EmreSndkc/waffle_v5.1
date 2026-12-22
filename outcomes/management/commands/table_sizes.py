"""CSE 321 raporu, bölüm 3: her tablonun satır sayısı, sütun sayısı ve ham boyutu."""
from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = 'Her tablonun satır, sütun ve disk boyutunu Markdown tablosu olarak yazar (PostgreSQL).'

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('Boyutlar PostgreSQL katalogundan okunur; POSTGRES_DB tanımlayın.')
        self.stdout.write('| Tablo | Satır | Sütun | Veri (KB) | Index (KB) |')
        self.stdout.write('|---|--:|--:|--:|--:|')
        total_data = total_index = 0
        with connection.cursor() as cursor:
            for model in apps.get_app_config('outcomes').get_models():
                table = connection.ops.quote_name(model._meta.db_table)
                cursor.execute(
                    f'SELECT COUNT(*), pg_table_size(%s::regclass), pg_indexes_size(%s::regclass) FROM {table}',
                    [table, table],
                )
                rows, data, index = cursor.fetchone()
                total_data, total_index = total_data + data, total_index + index
                self.stdout.write(
                    f'| {model._meta.db_table} | {rows} | {len(model._meta.concrete_fields)} '
                    f'| {data // 1024} | {index // 1024} |'
                )
        self.stdout.write(f'| **Toplam** | | | **{total_data // 1024}** | **{total_index // 1024}** |')
