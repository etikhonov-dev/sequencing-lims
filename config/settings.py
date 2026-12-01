import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.getenv("DJANGO_DEBUG") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.messages", "django.contrib.staticfiles", "tracking",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql", "NAME": os.getenv("PGDATABASE", "lims"),
    "USER": os.getenv("PGUSER", "lims"), "PASSWORD": os.getenv("PGPASSWORD", ""),
    "HOST": os.getenv("PGHOST", "127.0.0.1"), "PORT": os.getenv("PGPORT", "5432"),
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Only the publicly documented, seeded Compose account gets a sign-in shortcut.
SHOW_DEMO_LOGIN = os.getenv("DEMO_STAFF_PASSWORD") == "local-demo"
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = LOGIN_URL
TIME_ZONE = "UTC"
USE_TZ = True
STATIC_URL = "/static/"
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
CELERY_TASK_DEFAULT_QUEUE = os.getenv("CELERY_QUEUE", "sequencing-lims")
CELERY_TASK_IGNORE_RESULT = True
MANIFEST_BUCKET = os.getenv("MANIFEST_BUCKET", "sequence-deliveries")
S3_ENDPOINT_URL = os.environ["S3_ENDPOINT_URL"]
MANIFEST_RETRY_DELAY = int(os.getenv("MANIFEST_RETRY_DELAY", "5"))
RECEIVER_URL = os.getenv("RECEIVER_URL", "http://127.0.0.1:8080/datasets")
