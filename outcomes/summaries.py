"""
Hazır özetlerin güncel tutulması: ders × PO materialized view'ı ve cache'teki bölüm ortalamaları.

Yenileme, not kaydeden transaction COMMIT olduktan sonra ve transaction başına bir kez yapılır.
CONCURRENTLY sayesinde yenileme sırasında ısı haritası okunmaya devam eder.
"""
import logging

from django.core.cache import cache
from django.db import connection, transaction

logger = logging.getLogger(__name__)

PO_AVERAGES_KEY = 'department-po-averages'


def cached(key, compute):
    """
    Cache yalnızca hızlandırıcıdır: Redis kapalıysa değer doğrudan veritabanından hesaplanır.
    Süre kısa (settings: 60 sn) tutulur; replika gecikirse cache'e giren eski değer kalıcı olmaz.
    """
    try:
        value = cache.get(key)
    except Exception:  # Redis istemcisinin hatası (bağlantı, zaman aşımı) sayfayı düşürmesin
        logger.warning('Cache okunamadı, veritabanı kullanılacak.', exc_info=True)
        return compute()
    if value is None:
        value = compute()
        try:
            cache.set(key, value)
        except Exception:
            logger.warning('Cache yazılamadı.', exc_info=True)
    return value


def refresh_summaries():
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('REFRESH MATERIALIZED VIEW CONCURRENTLY outcomes_course_po_summary')
    try:
        cache.delete(PO_AVERAGES_KEY)
    except Exception:
        logger.warning('Cache silinemedi; eski değer en geç 60 saniyede düşer.', exc_info=True)


def refresh_summaries_on_commit():
    """Aynı transaction içinde kaç kez çağrılırsa çağrılsın tek yenileme yapar."""
    if any(callback[1] is refresh_summaries for callback in connection.run_on_commit):
        return
    # robust: yenileme hata verirse loglanır, zaten kaydedilmiş notların isteği hata almaz
    transaction.on_commit(refresh_summaries, robust=True)
