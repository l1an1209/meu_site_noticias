"""
Django settings for portal_noticias project.
Segredos e ambiente vêm de variáveis (.env). Nada confidencial fica hardcoded.
"""
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file(path):
    if not path.exists():
        return
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _env_bool(name, default='false'):
    return os.environ.get(name, default).strip().lower() in ('1', 'true', 'yes', 'on')


def _env_list(name, default=''):
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]


# Hosts públicos da plataforma (não são tenants). Env pode acrescentar outros.
PLATFORM_HOSTS_PRODUCAO = (
    'portalnoticias.com.br',
    'www.portalnoticias.com.br',
    'meu-site-noticias.onrender.com',
)
ALLOWED_HOSTS_PRODUCAO = (
    'portalnoticias.com.br',
    '.portalnoticias.com.br',
    'www.portalnoticias.com.br',
    'meu-site-noticias.onrender.com',
)
CSRF_TRUSTED_ORIGINS_PRODUCAO = (
    'https://portalnoticias.com.br',
    'https://www.portalnoticias.com.br',
    'https://*.portalnoticias.com.br',
    'https://meu-site-noticias.onrender.com',
)


_load_env_file(BASE_DIR / '.env')

# Padrão seguro: produção nunca sobe com DEBUG ligado por esquecimento.
# Desenvolvimento local: definir DEBUG=true no .env.
DEBUG = _env_bool('DEBUG', 'false')
PRODUCTION = _env_bool('PRODUCTION', 'false')
_RODANDO_TESTES = 'test' in sys.argv

SECRET_KEY = os.environ.get('SECRET_KEY', '').strip()
if not SECRET_KEY:
    if (DEBUG or _RODANDO_TESTES) and not PRODUCTION:
        SECRET_KEY = 'django-insecure-dev-only-change-in-production'
    else:
        raise ImproperlyConfigured('SECRET_KEY é obrigatória quando DEBUG=False ou PRODUCTION=True.')

if os.environ.get('ALLOWED_HOSTS', '').strip():
    ALLOWED_HOSTS = _env_list('ALLOWED_HOSTS')
elif (DEBUG or _RODANDO_TESTES) and not PRODUCTION:
    ALLOWED_HOSTS = ['*']
else:
    ALLOWED_HOSTS = list(ALLOWED_HOSTS_PRODUCAO)

if os.environ.get('CSRF_TRUSTED_ORIGINS', '').strip():
    CSRF_TRUSTED_ORIGINS = _env_list('CSRF_TRUSTED_ORIGINS')
elif not DEBUG or PRODUCTION:
    CSRF_TRUSTED_ORIGINS = list(CSRF_TRUSTED_ORIGINS_PRODUCAO)
else:
    CSRF_TRUSTED_ORIGINS = []

EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587') or 587)
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = _env_bool('EMAIL_USE_TLS', 'true')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@portalnoticias.com.br')
RESEND_API_KEY = os.environ.get('RESEND_API_KEY', '').strip()
NOTIFY_EMAILS = _env_list('NOTIFY_EMAILS', '')

FILE_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get('FILE_UPLOAD_MAX_MEMORY_SIZE', str(52_428_800)))
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get('DATA_UPLOAD_MAX_MEMORY_SIZE', str(52_428_800)))

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'plataforma.apps.PlataformaConfig',
    'noticias.apps.NoticiasConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'plataforma.middleware.TenantMiddleware',
    'plataforma.middleware_2fa.SegundoFatorMiddleware',
    'plataforma.middleware.SecurityHeadersMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'portal_noticias.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'noticias.context_processors.site_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'portal_noticias.wsgi.application'

SITE_URL = os.environ.get('SITE_URL', '').rstrip('/')
TENANT_BASE_DOMAIN = os.environ.get('TENANT_BASE_DOMAIN', 'portalnoticias.com.br')
_platform_hosts = [
    h.lower()
    for h in _env_list(
        'PLATFORM_HOSTS',
        'localhost,127.0.0.1,testserver,' + ','.join(PLATFORM_HOSTS_PRODUCAO),
    )
]
for _host in ('localhost', '127.0.0.1', 'testserver', *PLATFORM_HOSTS_PRODUCAO):
    if _host.lower() not in _platform_hosts:
        _platform_hosts.append(_host.lower())
PLATFORM_HOSTS = tuple(_platform_hosts)
# Local: fallback legado ligado por padrão. Produção: desligado, salvo override explícito.
TENANT_COMPAT_FALLBACK = _env_bool(
    'TENANT_COMPAT_FALLBACK',
    'false' if PRODUCTION else 'true',
)

DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.config(
            default=DATABASE_URL,
            conn_max_age=600,
            ssl_require=_env_bool('DATABASE_SSL', 'true'),
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'pt-br'
USE_I18N = True
USE_TZ = True
TIME_ZONE = 'America/Porto_Velho'

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

MEDIA_URL = '/media/'
# MEDIA_ROOT por env permite ambientes locais separados (ex.: rede de demonstração).
MEDIA_ROOT = Path(os.environ['MEDIA_ROOT']) if os.environ.get('MEDIA_ROOT', '').strip() else BASE_DIR / 'media'
SERVE_MEDIA = DEBUG or _env_bool('SERVE_MEDIA', 'false')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/entrar/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'
PASSWORD_RESET_TIMEOUT = int(os.environ.get('PASSWORD_RESET_TIMEOUT', '3600'))

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_AGE = int(os.environ.get('SESSION_COOKIE_AGE', str(60 * 60 * 24 * 14)))

X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'

if PRODUCTION:
    SECURE_SSL_REDIRECT = True
    # Health check interno do Render chega por HTTP; não redirecionar.
    SECURE_REDIRECT_EXEMPT = [r'^healthz$']
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = _env_bool('SECURE_HSTS_PRELOAD', 'false')
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# PortalUP Intelligence — Google (vazio = integração desligada; nada é simulado)
# GA4_MEASUREMENT_ID: ID de medição "G-XXXX" (tag em todos os portais; uma propriedade para a rede).
# GA4_PROPERTY_ID: número da propriedade GA4 (API de relatórios).
# GSC_PROPERTY: propriedade do Search Console, ex.: "sc-domain:portalnoticias.com.br".
# GOOGLE_SERVICE_ACCOUNT_JSON: JSON da conta de serviço (texto ou base64) com acesso de leitura.
# GOOGLE_SITE_VERIFICATION: código da meta tag de verificação (opcional; DNS é o recomendado).
GA4_MEASUREMENT_ID = os.environ.get('GA4_MEASUREMENT_ID', '').strip()
GA4_PROPERTY_ID = os.environ.get('GA4_PROPERTY_ID', '').strip()
GSC_PROPERTY = os.environ.get('GSC_PROPERTY', '').strip()
GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get('GOOGLE_SERVICE_ACCOUNT_JSON', '').strip()
GOOGLE_SITE_VERIFICATION = os.environ.get('GOOGLE_SITE_VERIFICATION', '').strip()
# Nome da publicação no News Sitemap (vazio = nome de cada portal).
SEO_NOME_PUBLICACAO = os.environ.get('SEO_NOME_PUBLICACAO', '').strip()

# Placeholders comerciais (preenchidos nas etapas Kiwify / AdSense por portal)
KIWIFY_WEBHOOK_SECRET = os.environ.get('KIWIFY_WEBHOOK_SECRET', '')
# Motor Nacional: token (24+ caracteres) do agente diário que envia matérias para revisão. Vazio = porta fechada.
MOTOR_API_TOKEN = os.environ.get('MOTOR_API_TOKEN', '').strip()
MOTOR_VERIFICAR_FONTES = os.environ.get('MOTOR_VERIFICAR_FONTES', '1') != '0'
ADSENSE_PLATFORM_CLIENT_ID = os.environ.get('ADSENSE_PLATFORM_CLIENT_ID', '')
DEFAULT_STORAGE = os.environ.get('DEFAULT_FILE_STORAGE', '')
AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID', '')
AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY', '')
AWS_STORAGE_BUCKET_NAME = os.environ.get('AWS_STORAGE_BUCKET_NAME', '')

LOGIN_THROTTLE_LIMIT = int(os.environ.get('LOGIN_THROTTLE_LIMIT', '8'))
LOGIN_THROTTLE_WINDOW = int(os.environ.get('LOGIN_THROTTLE_WINDOW', '300'))
SENSITIVE_THROTTLE_LIMIT = int(os.environ.get('SENSITIVE_THROTTLE_LIMIT', '20'))
SENSITIVE_THROTTLE_WINDOW = int(os.environ.get('SENSITIVE_THROTTLE_WINDOW', '600'))

ANALYTICS_RETENTION_DAYS = int(os.environ.get('ANALYTICS_RETENTION_DAYS', '90'))
ANALYTICS_ACTIVE_MINUTES = int(os.environ.get('ANALYTICS_ACTIVE_MINUTES', '3'))

# ---------------------------------------------------------------- Infraestrutura
# Tudo abaixo é opcional por variável de ambiente. Sem a variável, o
# comportamento é o mesmo de antes.

# Cache compartilhado entre workers (throttle de login, cache da home por
# portal). Sem REDIS_URL, cada processo tem o seu cache em memória.
REDIS_URL = os.environ.get('REDIS_URL', '').strip()
if REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': REDIS_URL,
            'KEY_PREFIX': 'portalup',
            'TIMEOUT': 300,
        }
    }

# Arquivos estáticos comprimidos (gzip/brotli) pelo WhiteNoise. As URLs de CSS
# e JS já levam ?v=<hash> (tag static_v), então o cache longo é seguro para elas.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
WHITENOISE_MAX_AGE = int(os.environ.get('WHITENOISE_MAX_AGE', str(60 * 60 * 24)))

# Mídia em armazenamento de objetos compatível com S3 (AWS S3, Cloudflare R2,
# Backblaze B2...). Sem bucket, a mídia fica no disco local (MEDIA_ROOT).
if AWS_STORAGE_BUCKET_NAME:
    STORAGES['default'] = {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'bucket_name': AWS_STORAGE_BUCKET_NAME,
            'access_key': AWS_ACCESS_KEY_ID,
            'secret_key': AWS_SECRET_ACCESS_KEY,
            'endpoint_url': os.environ.get('AWS_S3_ENDPOINT_URL', '') or None,
            'region_name': os.environ.get('AWS_S3_REGION_NAME', '') or None,
            'custom_domain': os.environ.get('AWS_S3_CUSTOM_DOMAIN', '') or None,
            'default_acl': None,
            'querystring_auth': _env_bool('AWS_QUERYSTRING_AUTH', 'false'),
            'file_overwrite': False,
            'object_parameters': {'CacheControl': 'public, max-age=2592000'},
        },
    }

# Mídia no Cloudinary (plano gratuito, sem cartão). Basta definir CLOUDINARY_URL
# (cloudinary://<api_key>:<api_secret>@<cloud_name>). Bucket S3 tem prioridade.
# Nos testes nunca é usado: os testes não podem enviar arquivos para a nuvem.
CLOUDINARY_URL = os.environ.get('CLOUDINARY_URL', '').strip()
CLOUDINARY_PREFIXO = os.environ.get('CLOUDINARY_PREFIXO', 'portalup').strip().strip('/') or 'portalup'
MIDIA_NA_NUVEM = bool(AWS_STORAGE_BUCKET_NAME)
if CLOUDINARY_URL and not AWS_STORAGE_BUCKET_NAME and not _RODANDO_TESTES:
    STORAGES['default'] = {
        'BACKEND': 'portal_noticias.storage_cloudinary.CloudinaryStorage',
        'OPTIONS': {'prefixo': CLOUDINARY_PREFIXO},
    }
    MIDIA_NA_NUVEM = True

# Logs estruturados no stdout (o Render coleta). Nível por LOG_LEVEL.
LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO').upper()
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'padrao': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'padrao'},
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
    'loggers': {
        'django.request': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
        'django.security': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
    },
}

# Monitoramento de erros (Sentry). Só liga com SENTRY_DSN e o pacote instalado.
SENTRY_DSN = os.environ.get('SENTRY_DSN', '').strip()
if SENTRY_DSN and not _RODANDO_TESTES:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration

        sentry_sdk.init(
            dsn=SENTRY_DSN,
            integrations=[DjangoIntegration()],
            traces_sample_rate=float(os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0.05')),
            send_default_pii=False,
            environment='production' if PRODUCTION else 'development',
        )
    except ImportError:  # pragma: no cover - pacote opcional
        pass

# 2FA: com true, superuser sem 2FA precisa ativar antes de usar o Master.
MASTER_2FA_OBRIGATORIO = _env_bool('MASTER_2FA_OBRIGATORIO', 'false')

# Backups lógicos (manage.py backup_dados).
BACKUP_DIR = os.environ.get('BACKUP_DIR', str(BASE_DIR.parent / 'backups' / 'dados'))

# Contato público exibido nos portais da própria rede (o mesmo do site principal).
EMAIL_CONTATO_REDE = os.environ.get('EMAIL_CONTATO_REDE', 'Lup4357@gmail.com')
