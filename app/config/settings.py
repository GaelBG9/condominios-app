"""Django settings for condominios-app.

Values that change between machines (secret key, debug, database) come from
environment variables. Locally they are read from the `.env` file at the
repository root (copy `.env.example` to create it). Variables already set in
the environment, as in the CI, take precedence over `.env`.
"""

from pathlib import Path

import environ

# Repository root (the folder that contains manage.py).
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env")

# Required: Django refuses to start without it, so production can never run
# with a default key.
SECRET_KEY = env.str("DJANGO_SECRET_KEY")

# Off unless explicitly turned on: a forgotten variable never exposes debug pages.
DEBUG = env.bool("DJANGO_DEBUG", default=False)

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Project apps (one per module of the modular monolith).
    "app.administradoras",
    "app.condominios",
    "app.cobranza",
    "app.comunicacion",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page requires a logged-in user unless its view is marked with
    # @login_not_required (public pages). Forgetting to protect a page is
    # therefore impossible: it fails closed (task 0.4).
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # "Cache-Control: private, no-store" on every /panel/ page.
    "app.config.middleware.panel_sin_cache",
]

ROOT_URLCONF = "app.config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "app" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # The administradora of the address, for the public header.
                "app.administradoras.sitio.marca_del_sitio",
            ],
        },
    },
]

WSGI_APPLICATION = "app.config.wsgi.application"


# Database: PostgreSQL, described by a single URL such as
# postgres://user:password@127.0.0.1:5432/condominios
#
# CONN_MAX_AGE keeps the connection open between requests for a minute
# instead of opening a new one for every page; CONN_HEALTH_CHECKS replaces
# it if the database restarted meanwhile.

DATABASES = {
    "default": env.db("DATABASE_URL") | {"CONN_MAX_AGE": 60, "CONN_HEALTH_CHECKS": True}
}


# Users: our own model, with Administradora and role (task 0.3).

AUTH_USER_MODEL = "administradoras.Usuario"

# Login of the administration staff (task 0.4).
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "panel_inicio"
LOGOUT_REDIRECT_URL = "login"


# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalization: Spanish (Mexico), Mexico City time.

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, images)

STATIC_URL = "static/"

# The common style sheet and its font (Inter) live in app/static (task 1.14b).
STATICFILES_DIRS = [BASE_DIR / "app" / "static"]

# `collectstatic` gathers every static file here for production, where the
# web server (Caddy) serves them. The folder is in .gitignore.
STATIC_ROOT = env.path("DJANGO_STATIC_ROOT", default=BASE_DIR / "staticfiles")


# Uploaded files (payment proofs). They hold bank data, so they are private:
# no MEDIA_URL is published, and only protected staff views will show them.
# The folder is in .gitignore.

MEDIA_ROOT = env.path("DJANGO_MEDIA_ROOT", default=BASE_DIR / "media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
