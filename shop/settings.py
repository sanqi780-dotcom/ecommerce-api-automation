"""配置只面向一次性测试进程，拒绝指定任意数据库名。"""

import os
import secrets
from tempfile import TemporaryDirectory

import oscar
from oscar.defaults import *  # noqa: F403

SECRET_KEY = secrets.token_urlsafe(48)
ROOT_URLCONF = "shop.views"
INSTALLED_APPS = oscar.INSTALLED_APPS
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
SITE_ID = 1
USE_TZ = True
ALLOWED_HOSTS = ["127.0.0.1"]
HAYSTACK_SIGNAL_PROCESSOR = "haystack.signals.BaseSignalProcessor"
STATIC_URL = "/static/"
HAYSTACK_CONNECTIONS = {"default": {"ENGINE": "haystack.backends.simple_backend.SimpleEngine"}}
OSCAR_DEFAULT_CURRENCY = "CNY"
OSCAR_ORDER_STATUS_PIPELINE = {"Placed": ("Cancelled",), "Cancelled": ()}
OSCAR_INITIAL_ORDER_STATUS = "Placed"
# 测试用户在启动时创建，仍使用 Django 的默认密码校验。
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
if os.getenv("SHOP_MYSQL_PORT"):
    import pymysql

    pymysql.install_as_MySQLdb()
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": "shop_test",
            "HOST": "127.0.0.1",
            "PORT": int(os.environ["SHOP_MYSQL_PORT"]),
            "USER": "shop_runner",
            "PASSWORD": os.environ["SHOP_MYSQL_PASSWORD"],
            "OPTIONS": {"charset": "utf8mb4", "isolation_level": "read committed"},
        }
    }
else:
    _tmp = TemporaryDirectory()
    # SQLite 没有行锁。IMMEDIATE 在事务开始时申请写锁，避免读后升级死锁。
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _tmp.name + "/store.db",
            "OPTIONS": {"timeout": 15, "transaction_mode": "IMMEDIATE"},
        }
    }
