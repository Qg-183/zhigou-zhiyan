# -*- coding: utf-8 -*-
"""Django 版后端设置。复用 zhgou_zhiyan/core/config.py 的 .env 解析，
数据库后端沿用 DB_BACKEND（sqlite 单文件交付 / mysql 在线协作），
表结构与 FastAPI 版 sql/init.sql 逐列同名（models.py 为唯一事实源）。
"""
import os
from pathlib import Path

from zhgou_zhiyan.core.config import settings as _s

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "django-…ange"
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "api.apps.ApiConfig",
]

MIDDLEWARE = [
    "django.middleware.common.CommonMiddleware",
]
# 前端 vite proxy 同源转发，无需 CORS；如独立部署另加 corsheaders
ROOT_URLCONF = "zhgou_zhiyan.urls"
WSGI_APPLICATION = "zhgou_zhiyan.wsgi.application"

# ---------- 数据库：与 FastAPI 版共用同一套 .env 开关 ----------
if _s.DB_BACKEND == "sqlite":
    _sqlite_abs = os.path.join(BASE_DIR, _s.SQLITE_FILE)
    os.makedirs(os.path.dirname(_sqlite_abs), exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _sqlite_abs,
            "OPTIONS": {"timeout": 30},   # busy_timeout：多worker写排队
            "CONN_MAX_AGE": None,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": _s.MYSQL_DB,
            "USER": _s.MYSQL_USER,
            "PASSWORD": _s.MYSQL_PASSWORD,
            "HOST": _s.MYSQL_HOST,
            "PORT": _s.MYSQL_PORT,
            "OPTIONS": {"charset": "utf8mb4"},
            "CONN_MAX_AGE": 3600,
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# SQLite 需要单连接串行写；Django 默认线程本地连接即可（每请求独立）
USE_TZ = False
TIME_ZONE = "Asia/Shanghai"
LANGUAGE_CODE = "zh-hans"
STATIC_URL = "/static/"
DATA_ROOT = os.path.join(BASE_DIR, _s.DATA_ROOT)   # 绝对化，避免 cwd 依赖

# 视频分片上传：前端单片 5MB，必须高于 Django 默认的 2.5MB，
# 否则会抛 RequestDataTooBig（/api/assets/video/chunk 400）
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024      # 20MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
