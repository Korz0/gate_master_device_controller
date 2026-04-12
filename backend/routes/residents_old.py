from flask import Blueprint, jsonify, request
from backend.db import get_cursor

residents_bp = Blueprint("residents_bp", __name__)


def row_to_dict(row):
    return {
        "id": row[0],
        "source_resident_id": row[1],
        "first_name": row[2],
        "last_name": row[3],
        "phone": row[4],
        "email": row[5],
        "directory_code": row[6],
        "entry_code": row[7],
        "directory_listed": bool(row[8]),
        "entry_code_access_level": row[9],
        "created_at": str(row[10]) if row[10] else None,
        "updated_at": str(row[11]) if row[11] else None,
        "vehicles_count": 0,
        "cards_count": row[12] if row[12] is not None else 0,
    }


@residents_bp.get("/api/residents")
def get_residents():
    search = request.args.get("search", "").strip()

    sql = """
        SELECT
            r.id,
            r.source_resident_id,
            r.first_name,
            r.last_name,
            r.phone,
            r.email,
            r.directory_code,
            r.entry_code,
            r.directory_listed,
            r.entry_code_access_level,
            r.created_at,
            r.updated_at,
            COUNT(rc.id) AS cards_count
        FROM residents r
        LEFT JOIN resident_cards rc ON rc.resident_id = r.id
    """

    params = []

    if search:
        sql += """
            WHERE
                r.first_name LIKE ?
                OR r.last_name LIKE ?
                OR r.phone LIKE ?
                OR r.email LIKE ?
                OR r.directory_code LIKE ?
                OR r.entry_code LIKE ?
        """
        like = f"%{search}%"
        params.extend([like, like, like, like, like, like])

    sql += """
        GROUP BY
            r.id,
            r.source_resident_id,
            r.first_name,
            r.last_name,
            r.phone,
            r.email,
            r.directory_code,
            r.entry_code,
            r.directory_listed,
            r.entry_code_access_level,
            r.created_at,
            r.updated_at
        ORDER BY r.last_name ASC, r.first_name ASC
    """

    with get_cursor() as (_, cur):
        cur.execute(sql, params)
        rows = cur.fetchall()

    return jsonify([row_to_dict(row) for row in rows]), 200


@residents_bp.get("/api/residents/<int:resident_id>")
def get_resident(resident_id: int):
    sql = """
        SELECT
            r.id,
            r.source_resident_id,
            r.first_name,
            r.last_name,
            r.phone,
            r.email,
            r.directory_code,
            r.entry_code,
            r.directory_listed,
            r.entry_code_access_level,
            r.created_at,
            r.updated_at
        FROM residents r
        WHERE r.id = ?
    """

    with get_cursor() as (_, cur):
        cur.execute(sql, (resident_id,))
        row = cur.fetchone()

        if not row:
            return jsonify({"error": "Resident not found"}), 404

        resident = {
            "id": row[0],
            "source_resident_id": row[1],
            "first_name": row[2],
            "last_name": row[3],
            "phone": row[4],
            "email": row[5],
            "directory_code": row[6],
            "entry_code": row[7],
            "directory_listed": bool(row[8]),
            "entry_code_access_level": row[9],
            "created_at": str(row[10]) if row[10] else None,
            "updated_at": str(row[11]) if row[11] else None,
        }

        cur.execute(
            """
            SELECT id, card_number, access_level_name
            FROM resident_cards
            WHERE resident_id = ?
            ORDER BY card_number ASC
            """,
            (resident_id,)
        )
        cards_rows = cur.fetchall()

    resident["vehicles"] = []
    resident["cards"] = [
        {
            "id": c[0],
            "number": c[1],
            "facility_code": "",
            "access_level": c[2],
        }
        for c in cards_rows
    ]

    return jsonify(resident), 200


@residents_bp.get("/api/residents/check-directory-code")
def check_directory_code():
    value = (request.args.get("value") or "").strip()
    resident_id = request.args.get("id")

    if not value:
        return jsonify({"valid": False, "exists": False, "message": "Empty value"}), 200

    if not value.isdigit() or len(value) != 4:
        return jsonify({"valid": False, "exists": False, "message": "Directory code must be exactly 4 digits"}), 200

    sql = "SELECT id FROM residents WHERE directory_code = ?"
    params = [value]

    if resident_id:
        sql += " AND id <> ?"
        params.append(resident_id)

    sql += " LIMIT 1"

    with get_cursor() as (_, cur):
        cur.execute(sql, tuple(params))
        row = cur.fetchone()

    exists = row is not None

    return jsonify({
        "valid": True,
        "exists": exists,
        "duplicated": exists,
        "message": "Duplicated" if exists else "Available"
    }), 200


@residents_bp.get("/api/residents/check-entry-code")
def check_entry_code():
    value = (request.args.get("value") or "").strip()
    resident_id = request.args.get("id")

    if not value:
        return jsonify({"valid": False, "exists": False, "message": "Empty value"}), 200

    if not value.isdigit() or not (4 <= len(value) <= 7):
        return jsonify({"valid": False, "exists": False, "message": "Entry code must be 4 to 7 digits"}), 200

    sql = "SELECT id FROM residents WHERE entry_code = ?"
    params = [value]

    if resident_id:
        sql += " AND id <> ?"
        params.append(resident_id)

    sql += " LIMIT 1"

    with get_cursor() as (_, cur):
        cur.execute(sql, tuple(params))
        row = cur.fetchone()

    exists = row is not None

    return jsonify({
        "valid": True,
        "exists": exists,
        "duplicated": exists,
        "message": "Duplicated" if exists else "Available"
    }), 200


@residents_bp.post("/api/residents")
def create_resident():
    data = request.get_json(silent=True) or {}

    source_resident_id = data.get("source_resident_id")
    first_name = data.get("first_name")
    last_name = data.get("last_name")
    phone = data.get("phone")
    email = data.get("email")
    directory_code = data.get("directory_code")
    entry_code = data.get("entry_code")
    directory_listed = 1 if data.get("directory_listed") else 0
    entry_code_access_level = data.get("entry_code_access_level")

    if not source_resident_id:
        return jsonify({"error": "source_resident_id is required"}), 400

    sql = """
        INSERT INTO residents
        (
            source_resident_id,
            first_name,
            last_name,
            phone,
            email,
            directory_code,
            entry_code,
            directory_listed,
            entry_code_access_level
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    try:
        with get_cursor() as (_, cur):
            cur.execute(
                sql,
                (
                    source_resident_id,
                    first_name,
                    last_name,
                    phone,
                    email,
                    directory_code,
                    entry_code,
                    directory_listed,
                    entry_code_access_level,
                ),
            )
            new_id = cur.lastrowid
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    return jsonify({"message": "Resident created", "id": new_id}), 201


@residents_bp.put("/api/residents/<int:resident_id>")
def update_resident(resident_id: int):
    data = request.get_json(silent=True) or {}

    sql = """
        UPDATE residents
        SET
            first_name = ?,
            last_name = ?,
            phone = ?,
            email = ?,
            directory_code = ?,
            entry_code = ?,
            directory_listed = ?,
            entry_code_access_level = ?
        WHERE id = ?
    """

    try:
        with get_cursor() as (_, cur):
            cur.execute(
                sql,
                (
                    data.get("first_name"),
                    data.get("last_name"),
                    data.get("phone"),
                    data.get("email"),
                    data.get("directory_code"),
                    data.get("entry_code"),
                    1 if data.get("directory_listed") else 0,
                    data.get("entry_code_access_level"),
                    resident_id,
                ),
            )

            if cur.rowcount == 0:
                return jsonify({"error": "Resident not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    return jsonify({"message": "Resident updated"}), 200


@residents_bp.delete("/api/residents/<int:resident_id>")
def delete_resident(resident_id: int):
    with get_cursor() as (_, cur):
        cur.execute("DELETE FROM residents WHERE id = ?", (resident_id,))
        if cur.rowcount == 0:
            return jsonify({"error": "Resident not found"}), 404

    return jsonify({"message": "Resident deleted"}), 200