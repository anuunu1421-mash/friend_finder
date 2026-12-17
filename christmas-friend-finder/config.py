"""Application and database configuration for Christmas Friend Finder."""

import os
from urllib.parse import parse_qs, unquote, urlparse

from dotenv import load_dotenv


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _get_env(*names: str) -> str | None:
    """Return the first defined non-empty environment variable among names."""
    for name in names:
        val = os.environ.get(name)
        if val is not None and val != "":
            return val
    return None


def _load_mysql_settings() -> dict[str, object]:
    """Resolve external MySQL connection settings from environment variables."""
    mysql_url = _get_env("MYSQL_URL", "DATABASE_URL")
    if mysql_url:
        parsed = urlparse(mysql_url)
        query = parse_qs(parsed.query)
        ssl_mode = _get_env("MYSQL_SSL_MODE") or (
            query.get("ssl-mode", query.get("ssl_mode", query.get("ssl", [None])))[0]
        )
        return {
            "host": parsed.hostname or "",
            "port": int(parsed.port or 3306),
            "user": unquote(parsed.username or ""),
            "password": unquote(parsed.password or ""),
            "database": (parsed.path or "").lstrip("/"),
            "ssl_mode": ssl_mode or "",
            "ssl_ca": _get_env("MYSQL_SSL_CA") or "",
        }

    host = _get_env("MYSQL_HOST", "MYSQLHOST")
    port_raw = _get_env("MYSQL_PORT", "MYSQLPORT") or "3306"
    user = _get_env("MYSQL_USER", "MYSQLUSER")
    password = os.environ.get("MYSQL_PASSWORD")
    if password is None:
        password = os.environ.get("MYSQLPASSWORD", "")
    database = _get_env("MYSQL_DATABASE", "MYSQLDATABASE")

    missing = [
        name
        for name, val in (
            ("MYSQL_HOST", host),
            ("MYSQL_USER", user),
            ("MYSQL_DATABASE", database),
        )
        if not val
    ]
    if missing:
        raise RuntimeError(
            "Missing required MySQL environment variables: "
            + ", ".join(missing)
            + ". Set MYSQL_URL / DATABASE_URL or MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, and MYSQL_DATABASE."
        )

    return {
        "host": host,
        "port": int(port_raw),
        "user": user,
        "password": password,
        "database": database,
        "ssl_mode": _get_env("MYSQL_SSL_MODE") or "",
        "ssl_ca": _get_env("MYSQL_SSL_CA") or "",
    }


def _load_secret_key() -> str:
    """Load Flask secret key strictly from environment variables."""
    secret = _get_env("FLASK_SECRET_KEY", "SECRET_KEY")
    if not secret:
        raise RuntimeError(
            "FLASK_SECRET_KEY (or SECRET_KEY) environment variable must be set."
        )
    return secret


_MYSQL = _load_mysql_settings()


class Config:
    """Centralized configuration loaded strictly from environment variables."""

    IS_PRODUCTION = bool(
        os.environ.get("VERCEL_ENV") in ("production", "preview")
        or (
            os.environ.get("VERCEL") == "1"
            and os.environ.get("VERCEL_ENV") != "development"
        )
        or os.environ.get("FLASK_ENV") == "production"
    )

    SECRET_KEY = _load_secret_key()

    # External MySQL / MariaDB connection settings
    DB_HOST = str(_MYSQL["host"])
    DB_PORT = int(_MYSQL["port"])
    DB_USER = str(_MYSQL["user"])
    DB_PASSWORD = str(_MYSQL["password"])
    DB_NAME = str(_MYSQL["database"])
    DB_SSL_MODE = str(_MYSQL["ssl_mode"])
    DB_SSL_CA = str(_MYSQL["ssl_ca"])

    # Organizer passcode loaded from environment (never hardcoded)
    ORGANIZER_PIN = os.environ.get("ORGANIZER_PIN", "")

    # Default participants seeded when the database is brand new
    DEFAULT_PARTICIPANTS = [
        "Ratheesh Sir",
        "Sunil Sir",
        "Kiran Sir",
        "Anjoom",
        "Ashtami",
        "Diya",
        "Emil",
        "Renvin",
        "Ihsaan",
        "Pranay",
        "Hare Krishna",
        "Adithyan",
        "Amrutha (Outreach)",
        "Chinchina",
        "Alan",
        "Arya",
        "Kavitha",
        "Aswin",
        "Razi",
        "Nashid",
        "Hathim",
        "Sadee",
        "Vyshnav",
        "Hashim",
        "Aravind",
        "Keerthana",
        "Saniya",
        "Davis",
        "Vinayak",
        "Izzet",
        "Amrutha (Event)",
        "Sreehari",
        "Anto",
        "Miqdad",
        "Ann Mariya",
    ]
