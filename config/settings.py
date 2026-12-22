import os
import secrets
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
MODE = os.getenv('SV_MODE','local')
if MODE not in {'local','ci','private'}:
    raise ImproperlyConfigured('Set SV_MODE to local, ci or private.')
SECRET_KEY = os.getenv('SV_SECRET_KEY') or (secrets.token_urlsafe(64) if MODE!='private' else '')
if MODE=='private' and len(SECRET_KEY)<50:
    raise ImproperlyConfigured('Private environments require SV_SECRET_KEY.')
DEBUG = False
ALLOWED_HOSTS = ['localhost','127.0.0.1','[::1]','testserver'] if MODE!='private' else [h.strip() for h in os.environ['SV_HOSTS'].split(',') if h.strip() and '*' not in h]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured('Configure an exact host.')
INSTALLED_APPS = ['django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','django.contrib.messages','django.contrib.staticfiles','stock','ledger']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware','config.security.BrowserHeaders','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django.contrib.messages.middleware.MessageMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware']
ROOT_URLCONF = 'config.urls'
DATABASES = {'default': {'ENGINE':'django.db.backends.postgresql','NAME':os.environ['PGDATABASE'],'USER':os.environ['PGUSER'],'PASSWORD':os.getenv('PGPASSWORD',''),'HOST':os.getenv('PGHOST','127.0.0.1'),'PORT':os.getenv('PGPORT','5432'),'CONN_MAX_AGE':30 if MODE=='private' else 0,
                         'OPTIONS':{'sslmode':'verify-full','sslrootcert':os.environ['PGSSLROOTCERT']} if MODE=='private' else {}}} if os.getenv('PGDATABASE') else {'default':{'ENGINE':'django.db.backends.sqlite3','NAME':BASE_DIR/'demo-foundation.sqlite3'}}
if MODE=='private' and DATABASES['default']['ENGINE']!='django.db.backends.postgresql':
    raise ImproperlyConfigured('A configured PostgreSQL connection is required.')
TEMPLATES = [{'BACKEND':'django.template.backends.django.DjangoTemplates','APP_DIRS':True,'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth','django.contrib.messages.context_processors.messages']}}]
LANGUAGE_CODE = 'ar'
TIME_ZONE = 'Asia/Damascus'
USE_TZ = True
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR/'static-build'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'stock'
LOGOUT_REDIRECT_URL = 'login'
AUTH_PASSWORD_VALIDATORS = [{'NAME':'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},{'NAME':'django.contrib.auth.password_validation.MinimumLengthValidator','OPTIONS':{'min_length':12}},{'NAME':'django.contrib.auth.password_validation.CommonPasswordValidator'},{'NAME':'django.contrib.auth.password_validation.NumericPasswordValidator'}]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Strict'
CSRF_COOKIE_SAMESITE = 'Strict'
SESSION_COOKIE_AGE = 8*3600
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = MODE=='private'
SECURE_HSTS_SECONDS = 31536000 if MODE=='private' else 0
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
