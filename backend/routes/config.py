from flask import Blueprint, jsonify
from backend.db import get_cursor

config_bp = Blueprint("config_bp", __name__)


@config_bp.get("/api/config/access-levels")
def get_access_levels():
    sql = """
        SELECT id, name, description, is_active
        FROM access_levels
        WHERE is_active = 1
        ORDER BY name ASC
    """

    with get_cursor() as (_, cur):
        cur.execute(sql)
        rows = cur.fetchall()

    data = []
    for row in rows:
        data.append({
            "id": row[0],
            "name": row[1],
            "description": row[2],
            "is_active": bool(row[3]),
        })

    return jsonify(data), 200