"""
Hazır özetlerin güncel tutulması: ders × PO materialized view'ı ve cache'teki bölüm ortalamaları.

Yenileme, not kaydeden transaction COMMIT olduktan sonra ve transaction başına bir kez yapılır.
CONCURRENTLY sayesinde yenileme sırasında ısı haritası okunmaya devam eder.
"""
from django.core.cache import cache
from django.db import connection, transaction

PO_AVERAGES_KEY = 'department-po-averages'


def refresh_summaries():
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('REFRESH MATERIALIZED VIEW CONCURRENTLY outcomes_course_po_summary')
    cache.delete(PO_AVERAGES_KEY)


def refresh_summaries_on_commit():
    """Aynı transaction içinde kaç kez çağrılırsa çağrılsın tek yenileme yapar."""
    if any(callback[1] is refresh_summaries for callback in connection.run_on_commit):
        return
    # robust: yenileme hata verirse loglanır, zaten kaydedilmiş notların isteği hata almaz
    transaction.on_commit(refresh_summaries, robust=True)
