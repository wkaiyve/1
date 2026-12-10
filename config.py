import os


def _env(name, fallback=""):
    return os.environ.get(name, fallback)


DEBUG = _env("FLASK_DEBUG", "0") == "1"

DB_HOST = _env("DB_HOST") or _env("MYSQL_ADDRESS", "127.0.0.1:3306")
if ":" in DB_HOST:
    default_host, default_port = DB_HOST.rsplit(":", 1)
else:
    default_host, default_port = DB_HOST, "3306"

DB_PORT = int(_env("DB_PORT", default_port))
DB_NAME = _env("DB_NAME", "toulian")
DB_USER = _env("DB_USER") or _env("MYSQL_USERNAME", "")
DB_PASSWORD = _env("DB_PASSWORD") or _env("MYSQL_PASSWORD", "")

DATABASE_URL = _env("DATABASE_URL")
SQLALCHEMY_TRACK_MODIFICATIONS = False
SQLALCHEMY_ENGINE_OPTIONS = {
    "pool_pre_ping": True,
    "pool_recycle": 280,
}

ALLOW_TEST_AUTH = _env("ALLOW_TEST_AUTH", "0") == "1"
AUTO_CREATE_TABLES = _env("AUTO_CREATE_TABLES", "1") == "1"
APP_TIMEZONE = _env("APP_TIMEZONE", "Asia/Shanghai")
MAX_IMPORT_RECORDS = int(_env("MAX_IMPORT_RECORDS", "1000"))
