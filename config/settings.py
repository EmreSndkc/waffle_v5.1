"""
Waffle 5.1 — PO Yönetim Sistemi için Django ayarları.

Tüm ortama bağlı değerler ortam değişkenlerinden okunur (bkz. .env.example).
Hiçbiri tanımlı değilse proje tek komutla, SQLite + yerel bellek cache'i +
konsol e-postası ile çalışır; böylece demo için ek kurulum gerekmez.
"""
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# ------------------------------------------------------------------------------
# Güvenlik
# ------------------------------------------------------------------------------
DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("dev-only-insecure-key-change-me" if DEBUG else None)
if SECRET_KEY is None:
    raise ImproperlyConfigured("DJANGO_DEBUG=false iken DJANGO_SECRET_KEY zorunludur.")
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):  # Render, sitenin adresini kendisi verir
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])

# Yalnızca HTTPS'i sonlandıran ve bu başlığı kendisi yazan bir proxy (Render) arkasında açılmalı
if env_bool("DJANGO_HTTPS"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^saglik/$"]
    SECURE_HSTS_SECONDS = 24 * 60 * 60
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# ------------------------------------------------------------------------------
# Uygulamalar
# ------------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "outcomes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "outcomes.replication.ReplicationMiddleware",  # SessionMiddleware'den önce olmalı
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

if not DEBUG:
    # CSS/JS'i gunicorn'dan sunar, ayrı nginx gerekmez (geliştirmede runserver zaten sunuyor)
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Rol alanı taşıyan özel kullanıcı modeli (outcomes.models.User)
AUTH_USER_MODEL = "outcomes.User"

# Giriş / çıkış: giriş yapan kullanıcı "home" üzerinden rolüne ait panele yönlendirilir
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

# ------------------------------------------------------------------------------
# Veritabanı: DATABASE_URL ya da POSTGRES_DB tanımlıysa PostgreSQL, değilse SQLite
# ------------------------------------------------------------------------------
if os.environ.get("DATABASE_URL"):  # hosting firmaları bağlantıyı tek adres olarak verir
    _url = urlsplit(os.environ["DATABASE_URL"])
    os.environ.update({
        "POSTGRES_DB": unquote(_url.path.lstrip("/")),
        "POSTGRES_USER": unquote(_url.username or ""),
        "POSTGRES_PASSWORD": unquote(_url.password or ""),
        "POSTGRES_HOST": _url.hostname or "localhost",
        "POSTGRES_PORT": str(_url.port or 5432),
    })

if os.environ.get("POSTGRES_DB"):
    from django.db.backends.postgresql.psycopg_any import IsolationLevel

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["POSTGRES_DB"],
            "USER": os.environ.get("POSTGRES_USER", ""),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
            "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
            # Her HTTP isteği tek transaction: not kaydı + PO yeniden hesaplama
            # ya birlikte yazılır ya hiç yazılmaz.
            "ATOMIC_REQUESTS": True,
            "CONN_MAX_AGE": 60,
            # Sunucu yeniden başlarsa ölü bağlantı kullanılmaz, yenisi açılır
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {
                # Lost update, satır kilidiyle (SELECT ... FOR UPDATE) önlenir; bkz. services.py
                "isolation_level": IsolationLevel.READ_COMMITTED,
                "connect_timeout": 3,
            },
        }
    }

    # Okuma replikası (isteğe bağlı): paneller buradan okunur, bkz. outcomes/replication.py
    if os.environ.get("POSTGRES_REPLICA_HOST"):
        DATABASES["replica"] = {
            **DATABASES["default"],
            "HOST": os.environ["POSTGRES_REPLICA_HOST"],
            "PORT": os.environ.get("POSTGRES_REPLICA_PORT", "5432"),
            "ATOMIC_REQUESTS": False,
            "OPTIONS": {
                # Bir raporun bütün sorguları veritabanının aynı anını görür
                "isolation_level": IsolationLevel.REPEATABLE_READ,
                "connect_timeout": 3,
            },
            "TEST": {"MIRROR": "default"},
        }
        DATABASE_ROUTERS = ["outcomes.replication.PrimaryReplicaRouter"]
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "ATOMIC_REQUESTS": True,
        }
    }

# ------------------------------------------------------------------------------
# Cache: REDIS_URL tanımlıysa Redis, değilse süreç içi bellek
# ------------------------------------------------------------------------------
if os.environ.get("REDIS_URL"):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": os.environ["REDIS_URL"],
            "KEY_PREFIX": "waffle",
            "TIMEOUT": 60,
            "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1},
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "waffle-locmem",
            "TIMEOUT": 60,
        }
    }

# ------------------------------------------------------------------------------
# E-posta: EMAIL_HOST tanımlıysa SMTP, değilse konsola yaz
# ------------------------------------------------------------------------------
if os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "waffle@localhost")

# ------------------------------------------------------------------------------
# Parola doğrulama
# ------------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ------------------------------------------------------------------------------
# Dil ve saat
# ------------------------------------------------------------------------------
LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_I18N = True
USE_TZ = True

# ------------------------------------------------------------------------------
# Statik dosyalar ve dosya depolama (Excel/CSV not dosyaları, syllabus PDF'leri)
# ------------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))

# Not tablosu öğrenci × değerlendirme kadar alan gönderir (400 öğrenci × 5 = 2000);
# Django'nun varsayılan 1000 sınırı kalabalık derslerde kaydı reddederdi.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10_000

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
