from flask import Blueprint, jsonify, request
from backend.db import get_cursor

cards_bp = Blueprint("cards_bp", __name__)

@cards_bp.get("/api/cards/check-card-number")
def check_card_number():
    value = (request.args.get("value") or "").strip()
    card_id = request.args.get("card_id")

    if not value:
        return jsonify({"valid": False, "exists": False, "message": "Empty value"}), 200

    if not value.isdigit() or not (5 <= len(value) <= 11):
        return jsonify({"valid": False, "exists": False, "message": "Card number must be 5 to 11 digits"}), 200

    sql = "SELECT id FROM resident_cards WHERE card_number = ?"
    params = [value]

    if card_id:
        sql += " AND id <> ?"
        params.append(card_id)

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