import os
import re
import uuid
import base64
from flask import Blueprint, jsonify, request
from backend.db import get_cursor

residents_bp = Blueprint("residents_bp", __name__)

BASE_DIR = r"C:\gate_master_device_controller"
UPLOAD_BASE = os.path.join(BASE_DIR, "uploads")
LICENSES_DIR = os.path.join(UPLOAD_BASE, "licenses")
REGISTRATIONS_DIR = os.path.join(UPLOAD_BASE, "registrations")

os.makedirs(LICENSES_DIR, exist_ok=True)
os.makedirs(REGISTRATIONS_DIR, exist_ok=True)


def file_url_from_path(path_value):
    if not path_value:
        return None
    normalized = path_value.replace("\\", "/")
    return f"file:///{normalized}"


def save_data_url_image(data_url: str, folder: str, prefix: str) -> str | None:
    if not data_url or not isinstance(data_url, str):
        return None

    match = re.match(r"^data:image/([a-zA-Z0-9+]+);base64,(.+)$", data_url)
    if not match:
        return None

    ext = match.group(1).lower()
    raw_b64 = match.group(2)

    if ext == "jpeg":
        ext = "jpg"

    filename = f"{prefix}_{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(folder, filename)

    with open(filepath, "wb") as f:
        f.write(base64.b64decode(raw_b64))

    return filepath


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
        "driver_license_image_path": row[10],
        "license_image_url": file_url_from_path(row[10]),
        "created_at": str(row[11]) if row[11] else None,
        "updated_at": str(row[12]) if row[12] else None,
        "cards_count": row[13] if row[13] is not None else 0,
        "vehicles_count": row[14] if row[14] is not None else 0,
    }


def normalize_cards(cards):
    result = []
    for card in cards or []:
        card_id = card.get("id")
        number = str(card.get("number") or "").strip()
        access_level = str(card.get("access_level") or "").strip()

        if not number:
            continue

        result.append({
            "id": int(card_id) if card_id not in (None, "", "null") else None,
            "number": number,
            "access_level": access_level or None,
        })
    return result

def normalize_vehicles(vehicles):
    result = []
    for vehicle in vehicles or []:
        vehicle_id = vehicle.get("id")
        plate = str(vehicle.get("plate") or "").strip().upper()
        make = str(vehicle.get("make") or "").strip()
        model = str(vehicle.get("model") or "").strip()
        color = str(vehicle.get("color") or "").strip()
        registration_image_data = vehicle.get("registration_image_data")

        if not plate and not make and not model and not color and not registration_image_data:
            continue

        result.append({
            "id": int(vehicle_id) if vehicle_id not in (None, "", "null") else None,
            "plate": plate,
            "make": make,
            "model": model,
            "color": color,
            "registration_image_data": registration_image_data,
        })
    return result

def sync_resident_cards(cur, resident_id: int, cards_payload):
    cards = normalize_cards(cards_payload)

    cur.execute("SELECT id FROM resident_cards WHERE resident_id = ?", (resident_id,))
    existing_ids = {row[0] for row in cur.fetchall()}

    payload_ids = {card["id"] for card in cards if card["id"] is not None}
    ids_to_delete = existing_ids - payload_ids

    for delete_id in ids_to_delete:
        cur.execute("DELETE FROM resident_cards WHERE id = ? AND resident_id = ?", (delete_id, resident_id))

    for card in cards:
        if card["id"] is not None:
            cur.execute(
                """
                UPDATE resident_cards
                SET card_number = ?, access_level_name = ?
                WHERE id = ? AND resident_id = ?
                """,
                (card["number"], card["access_level"], card["id"], resident_id),
            )
        else:
            cur.execute(
                """
                INSERT INTO resident_cards (resident_id, card_number, access_level_name)
                VALUES (?, ?, ?)
                """,
                (resident_id, card["number"], card["access_level"]),
            )


def sync_resident_vehicles(cur, resident_id: int, vehicles_payload):
    vehicles = normalize_vehicles(vehicles_payload)

    cur.execute("SELECT id, registration_image_path FROM resident_vehicles WHERE resident_id = ?", (resident_id,))
    existing_rows = cur.fetchall()
    existing_ids = {row[0] for row in existing_rows}
    existing_map = {row[0]: row[1] for row in existing_rows}

    payload_ids = {vehicle["id"] for vehicle in vehicles if vehicle["id"] is not None}
    ids_to_delete = existing_ids - payload_ids

    for delete_id in ids_to_delete:
        cur.execute("DELETE FROM resident_vehicles WHERE id = ? AND resident_id = ?", (delete_id, resident_id))

    for vehicle in vehicles:
        registration_path = None

        if vehicle["registration_image_data"]:
            registration_path = save_data_url_image(
                vehicle["registration_image_data"],
                REGISTRATIONS_DIR,
                f"resident_{resident_id}_registration"
            )

        if vehicle["id"] is not None:
            if registration_path is None:
                registration_path = existing_map.get(vehicle["id"])

            cur.execute(
                """
                UPDATE resident_vehicles
                SET plate = ?, make = ?, model = ?, color = ?, registration_image_path = ?
                WHERE id = ? AND resident_id = ?
                """,
                (vehicle["plate"], vehicle["make"], vehicle["model"], vehicle["color"], registration_path, vehicle["id"], resident_id),
            )
        else:
            cur.execute(
                """
                INSERT INTO resident_vehicles (resident_id, plate, make, model, color, registration_image_path)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (resident_id, vehicle["plate"], vehicle["make"], vehicle["model"], vehicle["color"], registration_path),
            )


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
            r.driver_license_image_path,
            r.created_at,
            r.updated_at,
            COUNT(DISTINCT rc.id) AS cards_count,
            COUNT(DISTINCT rv.id) AS vehicles_count
        FROM residents r
        LEFT JOIN resident_cards rc ON rc.resident_id = r.id
        LEFT JOIN resident_vehicles rv ON rv.resident_id = r.id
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
            r.driver_license_image_path,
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
            r.driver_license_image_path,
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
            "driver_license_image_path": row[10],
            "license_image_url": file_url_from_path(row[10]),
            "created_at": str(row[11]) if row[11] else None,
            "updated_at": str(row[12]) if row[12] else None,
        }

        cur.execute(
            """
            SELECT id, card_number, access_level_name
            FROM resident_cards
            WHERE resident_id = ?
            ORDER BY card_number ASC
            """,
            (resident_id,),
        )
        cards_rows = cur.fetchall()

        cur.execute(
            """
            SELECT id, plate, make, model, color, registration_image_path
            FROM resident_vehicles
            WHERE resident_id = ?
            ORDER BY id ASC
            """,
            (resident_id,),
        )
        vehicle_rows = cur.fetchall()

    resident["cards"] = [
        {
            "id": c[0],
            "number": c[1],
            "access_level": c[2],
        }
        for c in cards_rows
    ]

    resident["vehicles"] = [
        {
            "id": v[0],
            "plate": v[1],
            "make": v[2],
            "model": v[3],
            "color": v[4],
            "registration_image_path": v[5],
            "registration_image_url": file_url_from_path(v[5]),
        }
        for v in vehicle_rows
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
    if not source_resident_id:
        source_resident_id = f"manual_{data.get('first_name', '')}_{data.get('last_name', '')}".strip("_")

    driver_license_path = None
    if data.get("driver_license_image_data"):
        driver_license_path = save_data_url_image(
            data["driver_license_image_data"],
            LICENSES_DIR,
            f"resident_license_{source_resident_id or 'manual'}"
        )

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
            entry_code_access_level,
            driver_license_image_path
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    try:
        with get_cursor() as (_, cur):
            cur.execute(
                sql,
                (
                    source_resident_id,
                    data.get("first_name"),
                    data.get("last_name"),
                    data.get("phone"),
                    data.get("email"),
                    data.get("directory_code"),
                    data.get("entry_code"),
                    1 if data.get("directory_listed") else 0,
                    data.get("entry_code_access_level"),
                    driver_license_path,
                ),
            )
            new_id = cur.lastrowid
            sync_resident_cards(cur, new_id, data.get("cards", []))
            sync_resident_vehicles(cur, new_id, data.get("vehicles", []))
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    return jsonify({"message": "Resident created", "id": new_id}), 201


@residents_bp.put("/api/residents/<int:resident_id>")
def update_resident(resident_id: int):
    data = request.get_json(silent=True) or {}

    check_sql = "SELECT id, driver_license_image_path FROM residents WHERE id = ? LIMIT 1"

    update_sql = """
        UPDATE residents
        SET
            first_name = ?,
            last_name = ?,
            phone = ?,
            email = ?,
            directory_code = ?,
            entry_code = ?,
            directory_listed = ?,
            entry_code_access_level = ?,
            driver_license_image_path = ?
        WHERE id = ?
    """

    try:
        with get_cursor() as (_, cur):
            cur.execute(check_sql, (resident_id,))
            existing = cur.fetchone()

            if not existing:
                return jsonify({"error": "Resident not found"}), 404

            current_license_path = existing[1]
            new_license_path = current_license_path

            if data.get("driver_license_image_data"):
                new_license_path = save_data_url_image(
                    data["driver_license_image_data"],
                    LICENSES_DIR,
                    f"resident_license_{resident_id}"
                )

            cur.execute(
                update_sql,
                (
                    data.get("first_name"),
                    data.get("last_name"),
                    data.get("phone"),
                    data.get("email"),
                    data.get("directory_code"),
                    data.get("entry_code"),
                    1 if data.get("directory_listed") else 0,
                    data.get("entry_code_access_level"),
                    new_license_path,
                    resident_id,
                ),
            )

            sync_resident_cards(cur, resident_id, data.get("cards", []))
            sync_resident_vehicles(cur, resident_id, data.get("vehicles", []))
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