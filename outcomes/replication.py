"""
Okuma/yazma ayrımı: yazmalar primary'ye ('default'), panel sayfaları okuma replikasına gider.

  - @read_from_replica ile işaretli sayfa replikadan okunur. İşaretsiz her şey (not girişi,
    yönetim paneli, giriş) primary'de kalır; unutulan bir sayfa yavaş olabilir ama yanlış olamaz.
  - Kendi yazdığını okuma: yazan kullanıcıya primary'nin WAL konumu çerezle verilir. Replika
    o konuma yetişmediyse kullanıcının sayfası primary'den okunur.
  - Replika çökerse sayfa primary'den okunur ve replika bir süre denenmez.
  - Primary çökerse paneller replikadan çalışmaya devam eder; yazma denemesi 503 sayfası alır.

POSTGRES_REPLICA_HOST tanımlı değilse replika yoktur ve her şey primary'den okunur.
"""
import logging
import re
import time
from contextvars import ContextVar
from functools import wraps

from django.conf import settings
from django.db import InterfaceError, OperationalError, connections, transaction
from django.shortcuts import render

logger = logging.getLogger(__name__)

PRIMARY, REPLICA = 'default', 'replica'
LSN_COOKIE = 'waffle_wal'
LSN_COOKIE_AGE = 300        # saniye; replika normalde milisaniyeler içinde yetişir
RETRY_REPLICA_AFTER = 15    # saniye; çöken replika her istekte yeniden denenmesin
LSN_PATTERN = re.compile(r'[0-9A-F]{1,8}/[0-9A-F]{1,8}')
CONNECTION_ERRORS = (OperationalError, InterfaceError)

_reading_from_replica = ContextVar('reading_from_replica', default=False)
_replica_down_until = 0.0


class PrimaryReplicaRouter:
    """Django'nun veritabanı yönlendiricisi (settings.DATABASE_ROUTERS)."""

    def db_for_read(self, model, **hints):
        return REPLICA if _reading_from_replica.get() else PRIMARY

    def db_for_write(self, model, **hints):
        return PRIMARY

    def allow_relation(self, obj1, obj2, **hints):
        return True  # iki bağlantı aynı verinin kopyası

    def allow_migrate(self, db, app_label, **hints):
        return db == PRIMARY  # şema değişikliği replikaya WAL ile gelir


def replica_configured() -> bool:
    return REPLICA in settings.DATABASES


def _mark_replica_down():
    global _replica_down_until
    _replica_down_until = time.monotonic() + RETRY_REPLICA_AFTER


def _replica_available() -> bool:
    return replica_configured() and time.monotonic() >= _replica_down_until


def _replica_has_caught_up(request) -> bool:
    """Kullanıcının son yazması replikaya ulaştı mı? Yakında yazmadıysa kontrol gerekmez."""
    lsn = request.COOKIES.get(LSN_COOKIE, '')
    if not LSN_PATTERN.fullmatch(lsn):
        return True
    with connections[REPLICA].cursor() as cursor:
        cursor.execute('SELECT pg_last_wal_replay_lsn() >= %s::pg_lsn', [lsn])
        return bool(cursor.fetchone()[0])


def _render_from(alias, view, request, args, kwargs, require_fresh=False):
    """Sayfayı verilen veritabanında tek transaction içinde üretir; replika yetişmediyse None döner."""
    token = _reading_from_replica.set(alias == REPLICA)
    try:
        with transaction.atomic(using=alias):
            if require_fresh and not _replica_has_caught_up(request):
                return None
            response = view(request, *args, **kwargs)
    finally:
        _reading_from_replica.reset(token)
    response['X-Database'] = 'primary' if alias == PRIMARY else REPLICA
    return response


def read_from_replica(view):
    """
    Salt okunur sayfayı replikadan üretir. Replika REPEATABLE READ kullanır: sayfadaki bütün
    sorgular veritabanının aynı anını görür, tablolar birbiriyle tutar.

    Sıra: replika → (kapalı ya da gerideyse) primary → (o da kapalıysa) biraz eski olsa da replika.
    En dıştaki decorator olmalıdır (oturum ve kullanıcı da aynı yerden okunsun diye).
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if _replica_available():
            try:
                response = _render_from(REPLICA, view, request, args, kwargs, require_fresh=True)
                if response is not None:
                    return response
            except CONNECTION_ERRORS:
                logger.warning('Replika okunamadı, primary kullanılacak.', exc_info=True)
                _mark_replica_down()
        try:
            return _render_from(PRIMARY, view, request, args, kwargs)
        except CONNECTION_ERRORS:
            if not replica_configured():
                raise
            logger.warning('Primary okunamadı, son çare olarak replika deneniyor.', exc_info=True)
            return _render_from(REPLICA, view, request, args, kwargs)

    # ATOMIC_REQUESTS primary'de transaction açmasın: primary kapalıyken de sayfa açılabilsin
    return transaction.non_atomic_requests(using=PRIMARY)(wrapper)


class ReplicationMiddleware:
    """
    Yazma isteğinden sonra WAL konumunu çereze yazar; veritabanına ulaşılamayan istekte 503 döner.
    Oturum da commit edilmiş olsun diye MIDDLEWARE listesinde SessionMiddleware'den önce gelir.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.method == 'POST' and response.status_code < 500 and replica_configured():
            try:
                with connections[PRIMARY].cursor() as cursor:
                    cursor.execute('SELECT pg_current_wal_lsn()::text')
                    lsn = cursor.fetchone()[0]
            except CONNECTION_ERRORS:
                logger.warning('WAL konumu okunamadı.', exc_info=True)
            else:
                response.set_cookie(
                    LSN_COOKIE, lsn, max_age=LSN_COOKIE_AGE, httponly=True, samesite='Lax',
                    secure=request.is_secure(),
                )
        return response

    def process_exception(self, request, exception):
        if not isinstance(exception, CONNECTION_ERRORS):
            return None
        logger.error('Veritabanına ulaşılamadı: %s', request.path, exc_info=exception)
        response = render(request, '503.html', {'saving': request.method == 'POST'}, status=503)
        response['Retry-After'] = '30'
        return response
