"""
Configuration Django du projet.

Les paramètres sensibles, l'identité de la plateforme et les réglages dépendant
de l'environnement sont lus depuis les variables d'environnement. Les valeurs
par défaut sont adaptées uniquement au développement local.
"""

import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Fonctions utilitaires
# ---------------------------------------------------------------------------


def env_str(name: str, default: str = "") -> str:
    """Retourne une variable d'environnement nettoyée."""
    return os.environ.get(name, default).strip()


def env_bool(name: str, default: bool = False) -> bool:
    """Convertit une variable d'environnement en booléen."""
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default

    normalized_value = raw_value.strip().lower()
    truthy_values = {"1", "true", "yes", "on"}
    falsy_values = {"0", "false", "no", "off"}

    if normalized_value in truthy_values:
        return True
    if normalized_value in falsy_values:
        return False

    raise RuntimeError(
        f"La variable d'environnement {name} doit être un booléen "
        "(1/0, true/false, yes/no ou on/off)."
    )


def env_int(name: str, default: int) -> int:
    """Convertit une variable d'environnement en entier."""
    raw_value = os.environ.get(name)
    if raw_value is None or not raw_value.strip():
        return default

    try:
        return int(raw_value)
    except ValueError as exc:
        raise RuntimeError(
            f"La variable d'environnement {name} doit être un entier."
        ) from exc


def env_list(
    name: str,
    default: str = "",
    separator: str = ",",
) -> list[str]:
    """Convertit une variable séparée par un séparateur en liste."""
    raw_value = os.environ.get(name, default)
    return [
        item.strip()
        for item in raw_value.split(separator)
        if item.strip()
    ]


def env_admins(name: str = "DJANGO_ADMINS") -> list[tuple[str, str]]:
    """
    Lit une liste d'administrateurs au format :

        Nom|email@example.com,Autre nom|autre@example.com
    """
    admins: list[tuple[str, str]] = []

    for item in env_list(name):
        if "|" not in item:
            raise RuntimeError(
                f"{name} doit utiliser le format Nom|email@example.com."
            )

        display_name, email = (part.strip() for part in item.split("|", 1))
        if not display_name or "@" not in email:
            raise RuntimeError(f"Entrée invalide dans {name}: {item!r}.")

        admins.append((display_name, email))

    return admins


# ---------------------------------------------------------------------------
# Identité de la plateforme
# ---------------------------------------------------------------------------

# Ces valeurs identifient le produit lui-même. Le nom affiché d'une organisation
# ou d'un club doit rester dynamique et provenir du tenant actif.
PLATFORM_NAME = env_str(
    "PLATFORM_NAME",
    "Plateforme de gestion associative",
)
PLATFORM_SHORT_NAME = env_str(
    "PLATFORM_SHORT_NAME",
    "PGA",
)
PLATFORM_TAGLINE = env_str(
    "PLATFORM_TAGLINE",
    "Gestion des organisations et des activités",
)
PLATFORM_VERSION = env_str(
    "PLATFORM_VERSION",
    "1.0",
)


# ---------------------------------------------------------------------------
# Paramètres généraux
# ---------------------------------------------------------------------------

DEVELOPMENT_SECRET_KEY = "django-insecure-local-dev-key-change-me"

SECRET_KEY = env_str(
    "DJANGO_SECRET_KEY",
    DEVELOPMENT_SECRET_KEY,
)

DEBUG = env_bool("DJANGO_DEBUG", True)

ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    "127.0.0.1,localhost",
)

CSRF_TRUSTED_ORIGINS = env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    "http://127.0.0.1:8000,http://localhost:8000",
)

ADMINS = env_admins()
MANAGERS = ADMINS

if not DEBUG:
    if SECRET_KEY == DEVELOPMENT_SECRET_KEY:
        raise RuntimeError(
            "DJANGO_SECRET_KEY doit être défini avec une valeur forte "
            "en production."
        )

    if not ALLOWED_HOSTS:
        raise RuntimeError(
            "DJANGO_ALLOWED_HOSTS doit contenir au moins un domaine "
            "en production."
        )


# ---------------------------------------------------------------------------
# Applications et middleware
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "bootstrap.apps.BootstrapConfig",
    "organizations.apps.OrganizationsConfig",
    "club.apps.ClubConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Doit rester après AuthenticationMiddleware afin que request.user soit
    # disponible, et avant les vues utilisant request.organization.
    "organizations.middleware.CurrentOrganizationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "club.context_processors.permissions_menu",
            ],
        },
    },
]


# ---------------------------------------------------------------------------
# Base de données
# ---------------------------------------------------------------------------

DATABASE_ENGINE = env_str(
    "DJANGO_DB_ENGINE",
    "django.db.backends.sqlite3",
)

DATABASES = {
    "default": {
        "ENGINE": DATABASE_ENGINE,
        "NAME": env_str(
            "DJANGO_DB_NAME",
            str(BASE_DIR / "db.sqlite3"),
        ),
        "USER": env_str("DJANGO_DB_USER"),
        "PASSWORD": env_str("DJANGO_DB_PASSWORD"),
        "HOST": env_str("DJANGO_DB_HOST"),
        "PORT": env_str("DJANGO_DB_PORT"),
        "CONN_MAX_AGE": env_int(
            "DJANGO_DB_CONN_MAX_AGE",
            0 if DEBUG else 60,
        ),
        "CONN_HEALTH_CHECKS": env_bool(
            "DJANGO_DB_CONN_HEALTH_CHECKS",
            not DEBUG,
        ),
        "OPTIONS": {},
    }
}

if DATABASE_ENGINE == "django.db.backends.sqlite3":
    DATABASES["default"].update(
        {
            "USER": "",
            "PASSWORD": "",
            "HOST": "",
            "PORT": "",
            "CONN_MAX_AGE": 0,
            "CONN_HEALTH_CHECKS": False,
        }
    )
else:
    database_ssl_mode = env_str("DJANGO_DB_SSLMODE")
    if database_ssl_mode:
        DATABASES["default"]["OPTIONS"]["sslmode"] = database_ssl_mode


# ---------------------------------------------------------------------------
# Authentification et mots de passe
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
        "OPTIONS": {
            "min_length": env_int("DJANGO_PASSWORD_MIN_LENGTH", 10),
        },
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]

LOGIN_URL = env_str("DJANGO_LOGIN_URL", "/admin/login/")
LOGIN_REDIRECT_URL = env_str("DJANGO_LOGIN_REDIRECT_URL", "/club/")
LOGOUT_REDIRECT_URL = env_str("DJANGO_LOGOUT_REDIRECT_URL", LOGIN_URL)


# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------

LANGUAGE_CODE = env_str("DJANGO_LANGUAGE_CODE", "fr-fr")
TIME_ZONE = env_str("DJANGO_TIME_ZONE", "Europe/Paris")
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Fichiers statiques et médias
# ---------------------------------------------------------------------------

STATIC_URL = env_str("DJANGO_STATIC_URL", "/static/")
STATIC_ROOT = BASE_DIR / env_str("DJANGO_STATIC_ROOT", "staticfiles")

MEDIA_URL = env_str("DJANGO_MEDIA_URL", "/media/")
MEDIA_ROOT = BASE_DIR / env_str("DJANGO_MEDIA_ROOT", "media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Messages, sessions et cookies
# ---------------------------------------------------------------------------

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = env_str(
    "DJANGO_SESSION_COOKIE_SAMESITE",
    "Lax",
)
SESSION_COOKIE_AGE = env_int(
    "DJANGO_SESSION_COOKIE_AGE",
    60 * 60 * 8,
)
SESSION_EXPIRE_AT_BROWSER_CLOSE = env_bool(
    "DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE",
    False,
)
SESSION_SAVE_EVERY_REQUEST = env_bool(
    "DJANGO_SESSION_SAVE_EVERY_REQUEST",
    False,
)

# Le cookie CSRF reste accessible au JavaScript si les requêtes AJAX lisent le
# jeton depuis le cookie.
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = env_str(
    "DJANGO_CSRF_COOKIE_SAMESITE",
    "Lax",
)


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

# LocMem convient à un seul processus. En production distribuée, configurez
# DJANGO_CACHE_BACKEND vers un backend partagé, par exemple Redis.
CACHE_BACKEND = env_str(
    "DJANGO_CACHE_BACKEND",
    "django.core.cache.backends.locmem.LocMemCache",
)

CACHES = {
    "default": {
        "BACKEND": CACHE_BACKEND,
        "LOCATION": env_str(
            "DJANGO_CACHE_LOCATION",
            "application-cache",
        ),
        "TIMEOUT": env_int("DJANGO_CACHE_TIMEOUT", 300),
        "OPTIONS": {
            "MAX_ENTRIES": env_int(
                "DJANGO_CACHE_MAX_ENTRIES",
                1_000,
            ),
        },
    }
}


# ---------------------------------------------------------------------------
# Courriel
# ---------------------------------------------------------------------------

EMAIL_BACKEND = env_str(
    "DJANGO_EMAIL_BACKEND",
    (
        "django.core.mail.backends.console.EmailBackend"
        if DEBUG
        else "django.core.mail.backends.smtp.EmailBackend"
    ),
)

EMAIL_HOST = env_str("DJANGO_EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("DJANGO_EMAIL_PORT", 587)
EMAIL_HOST_USER = env_str("DJANGO_EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env_str("DJANGO_EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_USE_TLS", not DEBUG)
EMAIL_USE_SSL = env_bool("DJANGO_EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = env_int("DJANGO_EMAIL_TIMEOUT", 20)

if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise RuntimeError(
        "DJANGO_EMAIL_USE_TLS et DJANGO_EMAIL_USE_SSL "
        "ne peuvent pas être activés simultanément."
    )

DEFAULT_FROM_EMAIL = env_str(
    "DJANGO_DEFAULT_FROM_EMAIL",
    f"{PLATFORM_NAME} <noreply@localhost>",
)
SERVER_EMAIL = env_str(
    "DJANGO_SERVER_EMAIL",
    DEFAULT_FROM_EMAIL,
)


# ---------------------------------------------------------------------------
# Reverse proxy et sécurité HTTP
# ---------------------------------------------------------------------------

USE_X_FORWARDED_HOST = env_bool(
    "DJANGO_USE_X_FORWARDED_HOST",
    False,
)

# À activer uniquement si le proxy frontal contrôle et remplace lui-même
# l'en-tête X-Forwarded-Proto.
if env_bool("DJANGO_TRUST_X_FORWARDED_PROTO", not DEBUG):
    SECURE_PROXY_SSL_HEADER = (
        "HTTP_X_FORWARDED_PROTO",
        "https",
    )
else:
    SECURE_PROXY_SSL_HEADER = None

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool(
        "DJANGO_SECURE_SSL_REDIRECT",
        True,
    )
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env_int(
        "DJANGO_SECURE_HSTS_SECONDS",
        31_536_000,
    )
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
        "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
        True,
    )
    SECURE_HSTS_PRELOAD = env_bool(
        "DJANGO_SECURE_HSTS_PRELOAD",
        True,
    )
else:
    SECURE_SSL_REDIRECT = False
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False
    SECURE_HSTS_SECONDS = 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False


# ---------------------------------------------------------------------------
# Journalisation
# ---------------------------------------------------------------------------

LOG_LEVEL = env_str(
    "DJANGO_LOG_LEVEL",
    "DEBUG" if DEBUG else "INFO",
).upper()

DJANGO_LOG_LEVEL = env_str(
    "DJANGO_FRAMEWORK_LOG_LEVEL",
    "INFO",
).upper()

SECURITY_LOG_LEVEL = env_str(
    "DJANGO_SECURITY_LOG_LEVEL",
    "WARNING",
).upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "{asctime} {levelname} {name}: {message}",
            "style": "{",
        },
        "verbose": {
            "format": (
                "{asctime} {levelname} {name} "
                "process={process:d} thread={thread:d}: {message}"
            ),
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard" if DEBUG else "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": DJANGO_LOG_LEVEL,
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "django.security": {
            "handlers": ["console"],
            "level": SECURITY_LOG_LEVEL,
            "propagate": False,
        },
        "club": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "organizations": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}