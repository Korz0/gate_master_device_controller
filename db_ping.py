import mysql.connector

DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "Andr0m3da.94*",
}

try:
    conn = mysql.connector.connect(**DB_CONFIG)
    print("CONNECTED OK")
    conn.close()
except Exception as e:
    print("ERROR:", repr(e))