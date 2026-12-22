import os
import ssl
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

# =========================================================
# PROJECT PATHS
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

ENV_PATH = BASE_DIR / "tidb_config.env"


# =========================================================
# LOAD LOCAL ENVIRONMENT VARIABLES
# =========================================================

# Existing environment variables take precedence.
# Render variables are not overwritten by the local file.

if ENV_PATH.is_file():
    load_dotenv(ENV_PATH, override=False)


# =========================================================
# APPLICATION ENVIRONMENT
# =========================================================

APP_ENV = os.getenv(
    "APP_ENV",
    "development"
).strip().lower()

IS_PRODUCTION = APP_ENV == "production"


# =========================================================
# SECRET KEY
# =========================================================

SECRET_KEY = os.getenv("SECRET_KEY")

if not SECRET_KEY:

    if IS_PRODUCTION:
        raise RuntimeError(
            "SECRET_KEY must be configured in production."
        )

    SECRET_KEY = "martoquinz-local-development-secret"


# =========================================================
# DATABASE CONFIGURATION
# =========================================================

TIDB_VARIABLES = [
    "TIDB_USERNAME",
    "TIDB_PASSWORD",
    "TIDB_HOST",
    "TIDB_PORT",
    "TIDB_DATABASE",
    "TIDB_CA_PATH",
]

present_variables = {
    name: os.getenv(name)
    for name in TIDB_VARIABLES
}

configured_variables = [
    name
    for name, value in present_variables.items()
    if value
]

DATABASE_URL = os.getenv("DATABASE_URL")


# =========================================================
# OPTION 1: TIDB CLOUD
# =========================================================

if configured_variables:

    missing_variables = [
        name
        for name, value in present_variables.items()
        if not value
    ]

    if missing_variables:
        raise RuntimeError(
            "Incomplete TiDB configuration. Missing: "
            + ", ".join(missing_variables)
        )

    try:
        port_number = int(present_variables["TIDB_PORT"])

    except ValueError:
        raise RuntimeError(
            "TIDB_PORT must be a valid integer."
        )

    if not 1 <= port_number <= 65535:
        raise RuntimeError(
            "TIDB_PORT must be between 1 and 65535."
        )

    # Build the connection URL safely.
    tidb_url = URL.create(
        drivername="mysql+pymysql",
        username=present_variables["TIDB_USERNAME"],
        password=present_variables["TIDB_PASSWORD"],
        host=present_variables["TIDB_HOST"],
        port=port_number,
        database=present_variables["TIDB_DATABASE"],
    )

    SQLALCHEMY_DATABASE_URI = tidb_url.render_as_string(
        hide_password=False
    )

    # Locate the CA certificate.
    certificate_path = Path(
        present_variables["TIDB_CA_PATH"]
    ).expanduser()

    if not certificate_path.is_file():
        raise FileNotFoundError(
            f"TiDB CA certificate not found: {certificate_path}"
        )

    # Enforce certificate and hostname verification.
    ssl_context = ssl.create_default_context(
        cafile=str(certificate_path)
    )

    ssl_context.check_hostname = True
    ssl_context.verify_mode = ssl.CERT_REQUIRED

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "connect_args": {
            "ssl": ssl_context
        }
    }

    DATABASE_TYPE = "TiDB"

    # Never automatically create production tables.
    AUTO_CREATE_DB = False


# =========================================================
# OPTION 2: EXTERNAL DATABASE URL
# =========================================================

elif DATABASE_URL:

    if IS_PRODUCTION:
        raise RuntimeError(
            "For production TiDB connections, configure the "
            "TIDB_* variables so SSL verification is enforced."
        )

    SQLALCHEMY_DATABASE_URI = DATABASE_URL

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }

    DATABASE_TYPE = "External database"

    AUTO_CREATE_DB = False


# =========================================================
# OPTION 3: LOCAL SQLITE DEVELOPMENT
# =========================================================

else:

    if IS_PRODUCTION:
        raise RuntimeError(
            "Production database configuration is missing."
        )

    SQLITE_PATH = (
        BASE_DIR / "instance" / "martoquinz_bank.db"
    )

    SQLITE_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    SQLALCHEMY_DATABASE_URI = (
        f"sqlite:///{SQLITE_PATH.as_posix()}"
    )

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
    }

    DATABASE_TYPE = "SQLite"

    AUTO_CREATE_DB = True


# =========================================================
# FLASK CONFIGURATION
# =========================================================

class Config:

    SECRET_KEY = SECRET_KEY

    DATABASE_TYPE = DATABASE_TYPE

    SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SQLALCHEMY_ENGINE_OPTIONS = SQLALCHEMY_ENGINE_OPTIONS

    AUTO_CREATE_DB = AUTO_CREATE_DB

    DEBUG = not IS_PRODUCTION

    # =====================================================
    # LARGE TRANSACTION DOCUMENT STORAGE
    # =====================================================

    TRANSACTION_DOCUMENT_DIR = os.getenv(
        "TRANSACTION_DOCUMENT_DIR",
        str(BASE_DIR / "instance" / "transaction_documents")
    )

    MAX_CONTENT_LENGTH = 5 * 1024 * 1024

    TRANSACTION_DOCUMENT_ALLOWED_EXTENSIONS = {
        "pdf",
        "jpg",
        "jpeg",
        "png"
    }