import mariadb
from contextlib import contextmanager

DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "Andr0m3da.94*",
    "database": "gate_master_device_controller",
}


def get_connection():
    return mariadb.connect(**DB_CONFIG)


@contextmanager
def get_cursor():
    conn = None
    cur = None
    try:
        conn = get_connection()
        cur = conn.cursor()
        yield conn, cur
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()