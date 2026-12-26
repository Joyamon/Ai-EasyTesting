"""Ai-EasyTesting 独立配置。

业务编排层采用 Django + Celery 技术栈（参考 EasyTesting 的工程实践），
平台其余各层（AI Agent、知识 RAG、执行证据、门禁、MCP）均为独立实现。
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv


def _replay_mode() -> str:
    mode = os.environ.get('AIQA_REPLAY_MODE', 'live').strip().lower()
    if mode not in {'live', 'mock', 'hybrid'}:
        raise ImproperlyConfigured(f'AIQA_REPLAY_MODE 非法: {mode}（仅支持 live/mock/hybrid）')
    return mode

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def env_bool(name, default=False):
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in {'1', 'true', 'yes', 'on'}


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def env_list(name, default=''):
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]


DEBUG = env_bool('DJANGO_DEBUG', True)
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or (
    'django-insecure-aiqa-dev-only-change-in-production' if DEBUG else None
)
if not SECRET_KEY:
    raise RuntimeError('生产环境必须通过 DJANGO_SECRET_KEY 配置密钥')

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost')


def _csrf_trusted_origins(debug: bool):
    """开发模式下 Vite 代理的浏览器 Origin 仍为前端端口，需纳入可信来源；
    生产环境（DEBUG=False）必须显式配置 DJANGO_CSRF_TRUSTED_ORIGINS。"""
    explicit = os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS')
    if explicit is not None:
        return env_list('DJANGO_CSRF_TRUSTED_ORIGINS')
    if not debug:
        return []
    return [
        f'http://{host}:{port}'
        for host in ('127.0.0.1', 'localhost')
        for port in (5173, 5174, 8000, 8001)
    ]


CSRF_TRUSTED_ORIGINS = _csrf_trusted_origins(DEBUG)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'orchestration',
    'knowledge',
    'agents',
    'execution',
    'evidence',
    'gates',
    'defects',
    'evaluation',
    'mcp_server',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'aiqa.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.debug',
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]
WSGI_APPLICATION = 'aiqa.wsgi.application'
ASGI_APPLICATION = 'aiqa.asgi.application'

# 默认 SQLite，生产可通过 AIQA_POSTGRES_DSN 切换 PostgreSQL
_postgres_dsn = os.environ.get('AIQA_POSTGRES_DSN')
if _postgres_dsn:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': _postgres_dsn}}
else:
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': Path(os.environ.get('AIQA_DB_PATH') or (BASE_DIR / 'db.sqlite3')),
        'OPTIONS': {'timeout': 30},
    }}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = '/admin/login/'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
}

# Celery：开发默认 eager（无需 Redis），生产设 AIQA_CELERY_EAGER=False 并配置 broker
CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', 'redis://127.0.0.1:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', CELERY_BROKER_URL)
CELERY_TASK_ALWAYS_EAGER = env_bool('AIQA_CELERY_EAGER', True)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE

APP_NAME = os.environ.get('APP_NAME', 'Ai-EasyTesting')
VERSION = os.environ.get('VERSION', 'v1.0.0')

# 平台五层配置
AIQA = {
    'MODEL_GATEWAY': {
        'API_KEY': os.environ.get('AIQA_MODEL_API_KEY', ''),
        'BASE_URL': os.environ.get('AIQA_MODEL_BASE_URL', 'https://api.deepseek.com/v1'),
        'MODEL': os.environ.get('AIQA_MODEL_NAME', 'deepseek-chat'),
        'TIMEOUT': env_float('AIQA_MODEL_TIMEOUT', 30.0),
        'MAX_TOKENS_PER_RUN': env_int('AIQA_MAX_TOKENS_PER_RUN', 100000),
        'SENSITIVE_KEYS': env_list('AIQA_SENSITIVE_KEYS', 'password,token,secret,api_key,authorization'),
    },
    'KNOWLEDGE': {
        'EMBEDDING_DIM': env_int('AIQA_EMBEDDING_DIM', 64),
        'TOP_K': env_int('AIQA_TOP_K', 5),
        'QDRANT_URL': os.environ.get('AIQA_QDRANT_URL', ''),
        'QDRANT_COLLECTION': os.environ.get('AIQA_QDRANT_COLLECTION', 'aiqa_knowledge'),
        'CHUNK_SIZE': env_int('AIQA_CHUNK_SIZE', 800),
    },
    'REPLAY': {
        'TIMEOUT': env_float('AIQA_REPLAY_TIMEOUT', 10.0),
        'REQUIRE_EVIDENCE': env_bool('AIQA_REQUIRE_EVIDENCE', True),
        'MODE': _replay_mode(),  # live | mock | hybrid
        'MOCK_DIR': os.environ.get('AIQA_MOCK_DIR') or str(BASE_DIR / 'mocks'),
        'AUTO_RECORD': env_bool('AIQA_AUTO_RECORD', False),
    },
    'UI': {
        'SCREENSHOT': env_bool('AIQA_UI_SCREENSHOT', False),
        'SCREENSHOT_DIR': os.environ.get('AIQA_UI_SCREENSHOT_DIR') or str(BASE_DIR / 'artifacts' / 'screenshots'),
        'ALLOW_FILE': env_bool('AIQA_UI_ALLOW_FILE', False),
    },
    'ANALYSIS': {
        'HISTORY_LIMIT': env_int('AIQA_ANALYSIS_HISTORY_LIMIT', 200),
    },
    'GATES': {
        'DEFAULT_RULES': {
            'min_pass_rate': 0.95,
            'max_unknown_rate': 0.05,
            'forbid_p0_failure': True,
            'require_evidence': True,
            'min_evidence_completeness': 0.9,
            'max_flaky_rate': 0.05,
        },
    },
}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'simple': {'format': '[%(levelname)s] %(name)s: %(message)s'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'}},
    'root': {'handlers': ['console'], 'level': os.environ.get('AIQA_LOG_LEVEL', 'INFO')},
}
