import os
from urllib.parse import urlparse

import pymysql

DEFAULT_MYSQL_URL = os.environ.get("TESSERA_MYSQL_URL", "mysql://tessera@127.0.0.1:3306/tessera_v1")


def connect(url=None):
    parsed = urlparse(url or DEFAULT_MYSQL_URL)
    if parsed.scheme != "mysql":
        raise ValueError("MySQL URL must start with mysql://")
    return pymysql.connect(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 3306,
        user=parsed.username or "tessera",
        password=(parsed.password or ""),
        database=(parsed.path or "/tessera_v1").lstrip("/"),
        charset="utf8mb4",
        autocommit=False,
    )
