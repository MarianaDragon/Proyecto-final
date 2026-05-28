"""
Django settings for core project.

Configuración preparada para:
1. Desarrollo local.
2. Laboratorio de auditoría web en red local.
3. Futuro despliegue con variables de entorno.
"""

from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
import os


# ============================================================
# RUTAS BASE
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent


# ============================================================
# FUNCIONES AUXILIARES PARA VARIABLES DE ENTORNO
# ============================================================

def env_bool(name, default=False):
    """
    Convierte variables de entorno tipo texto a booleano.
    Ejemplos aceptados como True:
    1, true, yes, y, on
    """
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in ("1", "true", "yes", "y", "on")


def env_list(name, default=None):
    """
    Convierte una variable de entorno separada por comas en lista.
    Ejemplo:
    ALLOWED_HOSTS=127.0.0.1,localhost,192.168.1.50
    """
    value = os.getenv(name)

    if not value:
        return default or []

    return [item.strip() for item in value.split(",") if item.strip()]


# ============================================================
# ENTORNO DEL PROYECTO
# ============================================================

DJANGO_ENV = os.getenv("DJANGO_ENV", "lab").lower()
IS_PRODUCTION = DJANGO_ENV == "production"


# ============================================================
# SEGURIDAD CRÍTICA
# ============================================================

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-cambiar-esta-clave-en-variables-de-entorno"
)

if IS_PRODUCTION and SECRET_KEY.startswith("django-insecure"):
    raise ImproperlyConfigured(
        "En producción debes definir DJANGO_SECRET_KEY con una clave segura."
    )

DEBUG = env_bool("DEBUG", default=not IS_PRODUCTION)

ALLOWED_HOSTS = env_list(
    "ALLOWED_HOSTS",
    default=[
        "127.0.0.1",
        "localhost",

        # Cambia esta IP por la IP real de tu host Windows.
        # Ejemplo para laboratorio con Kali:
        "192.168.1.50",
    ]
)

if IS_PRODUCTION and "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "No uses ALLOWED_HOSTS=['*'] en producción."
    )


# ============================================================
# APLICACIONES INSTALADAS
# ============================================================

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
]

LOCAL_APPS = [
    "usuarios",
    "catalogos",
    "ventas",
    "reportes",
    "dashboard",
    "crm",
    "asistente",
]

INSTALLED_APPS = DJANGO_APPS + LOCAL_APPS


# ============================================================
# MIDDLEWARE
# ============================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",

    "django.middleware.csrf.CsrfViewMiddleware",

    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",

    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ============================================================
# URLS Y WSGI
# ============================================================

ROOT_URLCONF = "core.urls"

WSGI_APPLICATION = "core.wsgi.application"


# ============================================================
# PLANTILLAS
# ============================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",

        # Carpeta global de templates:
        # BASE_DIR/templates/
        "DIRS": [BASE_DIR / "templates"],

        # Permite que cada app tenga su propia carpeta templates/
        "APP_DIRS": True,

        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",

                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ============================================================
# BASE DE DATOS
# ============================================================

DB_MODE = os.getenv("DB_MODE", "postgres").lower()

if DB_MODE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",

            "NAME": os.getenv("POSTGRES_DB", "si_ejecutivo_db"),
            "USER": os.getenv("POSTGRES_USER", "postgres"),
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", "root"),

            # En Windows/PostgreSQL local normalmente será localhost.
            "HOST": os.getenv("POSTGRES_HOST", "localhost"),
            "PORT": os.getenv("POSTGRES_PORT", "5432"),

            # Mantiene conexiones abiertas un tiempo.
            # Útil en producción o sistemas con muchas consultas.
            "CONN_MAX_AGE": int(os.getenv("POSTGRES_CONN_MAX_AGE", "60")),
        }
    }


# ============================================================
# VALIDADORES DE CONTRASEÑA
# ============================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"
    },
]


# ============================================================
# INTERNACIONALIZACIÓN
# ============================================================

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True


# ============================================================
# ARCHIVOS ESTÁTICOS Y MEDIA
# ============================================================

STATIC_URL = "/static/"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

# Necesario cuando más adelante uses:
# python manage.py collectstatic
STATIC_ROOT = BASE_DIR / "staticfiles"


MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"


# ============================================================
# CONFIGURACIÓN GENERAL DE DJANGO
# ============================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ============================================================
# CONFIGURACIÓN DE NEGOCIO DEL PROYECTO
# ============================================================

TIPO_CAMBIO_USD = float(os.getenv("TIPO_CAMBIO_USD", "17.20"))
TIPO_CAMBIO_EUR = float(os.getenv("TIPO_CAMBIO_EUR", "18.50"))
MONEDA_LOCAL = os.getenv("MONEDA_LOCAL", "MXN")


# ============================================================
# AUTENTICACIÓN
# ============================================================

LOGIN_URL = "/usuarios/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/usuarios/login/"


# ============================================================
# SEGURIDAD PARA LABORATORIO HTTP
# ============================================================

# Protege contra clickjacking.
X_FRAME_OPTIONS = "DENY"

# Evita que el navegador interprete archivos como un tipo distinto.
SECURE_CONTENT_TYPE_NOSNIFF = True

# Política de referencia.
SECURE_REFERRER_POLICY = "same-origin"

# Cookie de sesión inaccesible desde JavaScript.
SESSION_COOKIE_HTTPONLY = True

# Lax permite navegación normal y reduce riesgo CSRF en varios escenarios.
SESSION_COOKIE_SAMESITE = "Lax"

# Para tu proyecto con dashboard/chatbot/AJAX conviene dejarlo en False.
# Si no usas JavaScript para leer el token CSRF, puedes cambiarlo a True.
CSRF_COOKIE_HTTPONLY = env_bool("CSRF_COOKIE_HTTPONLY", default=False)

CSRF_COOKIE_SAMESITE = "Lax"


# ============================================================
# SEGURIDAD PARA HTTPS REAL
# ============================================================

# En laboratorio HTTP deben quedar en False.
# En producción HTTPS deben quedar en True.

SECURE_SSL_REDIRECT = env_bool(
    "SECURE_SSL_REDIRECT",
    default=IS_PRODUCTION
)

SESSION_COOKIE_SECURE = env_bool(
    "SESSION_COOKIE_SECURE",
    default=IS_PRODUCTION
)

CSRF_COOKIE_SECURE = env_bool(
    "CSRF_COOKIE_SECURE",
    default=IS_PRODUCTION
)

SECURE_HSTS_SECONDS = int(
    os.getenv(
        "SECURE_HSTS_SECONDS",
        "31536000" if IS_PRODUCTION else "0"
    )
)

SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    default=IS_PRODUCTION
)

SECURE_HSTS_PRELOAD = env_bool(
    "SECURE_HSTS_PRELOAD",
    default=IS_PRODUCTION
)

# ============================================================
# CONFIGURACIÓN PARA LABORATORIO LOCAL
# ============================================================

INTERNAL_IPS = [
    "127.0.0.1",
]
