import csv
import mariadb

DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "",
    "database": "gate_master_device_controller"
}

CSV_FILE = "callbox_export.csv"


def connect_db():
    return mariadb.connect(**DB_CONFIG)


def clear_tables(cur):
    cur.execute("SET FOREIGN_KEY_CHECKS=0")
    cur.execute("TRUNCATE TABLE resident_cards")
    cur.execute("TRUNCATE TABLE import_linear_te_tmp")
    cur.execute("DELETE FROM access_levels")
    cur.execute("TRUNCATE TABLE residents")
    cur.execute("SET FOREIGN_KEY_CHECKS=1")


def normalize_key(value: str) -> str:
    return " ".join(str(value or "").strip().split()).lower()


def build_record(headers, row):
    record = {}
    for h, v in zip(headers, row):
        record[normalize_key(h)] = v.strip() if isinstance(v, str) else v
    return record


def get_value(record, *possible_keys):
    for key in possible_keys:
        normalized = normalize_key(key)
        if normalized in record:
            return record[normalized]
    return None


def insert_row(cur, row_number, row):
    sql = """
    INSERT INTO import_linear_te_tmp
    (source_row_number, source_resident_id, first_name_raw, last_name_raw, phone_raw, email_raw, directory_listed_raw, directory_code_raw, entry_code_raw, entry_code_access_level_raw, card_number_raw, access_level_raw)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    source_resident_id = get_value(row, "Id")
    first_name = get_value(row, "First Name")
    last_name = get_value(row, "Last Name")
    phone = get_value(row, "Phone Number") or get_value(row, "Cell Phone")
    email = get_value(row, "E-mail", "Email")
    directory_listed = get_value(row, "Directory Listed")
    directory_code = get_value(row, "Directory Code")
    entry_code = get_value(row, "Entry Code")
    entry_code_access_level = get_value(row, "EntryCode access level", "Entry Code access level")
    card_number = get_value(row, "Card Number")
    card_access_level = get_value(row, "Access Level")

    cur.execute(sql, (
        row_number,
        source_resident_id,
        first_name,
        last_name,
        phone,
        email,
        directory_listed,
        directory_code,
        entry_code,
        entry_code_access_level,
        card_number,
        card_access_level
    ))


def load_csv_to_staging(conn):
    cur = conn.cursor()

    with open(CSV_FILE, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        rows = list(reader)

        if len(rows) < 3:
            raise ValueError("The CSV file does not contain enough rows.")

        headers = rows[1]
        data_rows = rows[2:]

        for i, row in enumerate(data_rows, start=3):
            if not any(str(cell).strip() for cell in row):
                continue
            record = build_record(headers, row)
            insert_row(cur, i, record)

    conn.commit()
    cur.close()


def transform_to_residents(conn):
    cur = conn.cursor()

    sql = """
    INSERT INTO residents
    (source_resident_id, first_name, last_name, phone, email, directory_code, entry_code, directory_listed, entry_code_access_level)
    SELECT
        t.source_resident_id,
        MAX(NULLIF(TRIM(t.first_name_raw), '')),
        MAX(NULLIF(TRIM(t.last_name_raw), '')),
        MAX(NULLIF(TRIM(t.phone_raw), '')),
        MAX(NULLIF(TRIM(t.email_raw), '')),
        MAX(CASE WHEN TRIM(IFNULL(t.directory_code_raw,'')) REGEXP '^[0-9]{4}$' THEN TRIM(t.directory_code_raw) ELSE NULL END),
        MAX(CASE WHEN TRIM(IFNULL(t.entry_code_raw,'')) REGEXP '^[0-9]{4,7}$' THEN TRIM(t.entry_code_raw) ELSE NULL END),
        MAX(CASE WHEN UPPER(TRIM(IFNULL(t.directory_listed_raw,''))) IN ('1','TRUE','YES','Y') THEN 1 ELSE 0 END),
        MAX(NULLIF(TRIM(t.entry_code_access_level_raw),''))
    FROM import_linear_te_tmp t
    WHERE t.source_resident_id IS NOT NULL AND TRIM(t.source_resident_id) <> ''
    GROUP BY t.source_resident_id
    ON DUPLICATE KEY UPDATE
        first_name = VALUES(first_name),
        last_name = VALUES(last_name),
        phone = VALUES(phone),
        email = VALUES(email),
        directory_code = VALUES(directory_code),
        entry_code = VALUES(entry_code),
        directory_listed = VALUES(directory_listed),
        entry_code_access_level = VALUES(entry_code_access_level),
        updated_at = CURRENT_TIMESTAMP
    """

    cur.execute(sql)
    conn.commit()
    cur.close()


def transform_to_access_levels(conn):
    cur = conn.cursor()

    sql = """
    INSERT INTO access_levels (name, description, is_active)
    SELECT DISTINCT level_name, CONCAT('Imported from Linear TE Server: ', level_name), 1
    FROM (
        SELECT NULLIF(TRIM(access_level_raw), '') AS level_name
        FROM import_linear_te_tmp
        UNION
        SELECT NULLIF(TRIM(entry_code_access_level_raw), '') AS level_name
        FROM import_linear_te_tmp
    ) x
    WHERE level_name IS NOT NULL AND level_name <> ''
    ORDER BY level_name
    """

    cur.execute(sql)
    conn.commit()
    cur.close()


def transform_to_cards(conn):
    cur = conn.cursor()

    sql = """
    INSERT INTO resident_cards (resident_id, card_number, access_level_name)
    SELECT
        r.id,
        TRIM(t.card_number_raw),
        NULLIF(TRIM(t.access_level_raw), '')
    FROM import_linear_te_tmp t
    INNER JOIN residents r ON r.source_resident_id = t.source_resident_id
    WHERE t.card_number_raw IS NOT NULL
      AND TRIM(t.card_number_raw) <> ''
      AND TRIM(t.card_number_raw) <> '0'
    GROUP BY
        r.id,
        TRIM(t.card_number_raw),
        NULLIF(TRIM(t.access_level_raw), '')
    ON DUPLICATE KEY UPDATE
        resident_id = VALUES(resident_id),
        access_level_name = VALUES(access_level_name),
        updated_at = CURRENT_TIMESTAMP
    """

    cur.execute(sql)
    conn.commit()
    cur.close()


def show_counts(conn):
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM import_linear_te_tmp")
    staging_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM residents")
    residents_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM residents WHERE directory_code IS NOT NULL AND TRIM(directory_code) <> ''")
    directory_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM residents WHERE entry_code IS NOT NULL AND TRIM(entry_code) <> ''")
    entry_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM residents WHERE entry_code_access_level IS NOT NULL AND TRIM(entry_code_access_level) <> ''")
    entry_access_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM access_levels")
    access_levels_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM resident_cards")
    cards_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM resident_cards WHERE access_level_name IS NOT NULL AND TRIM(access_level_name) <> ''")
    card_access_count = cur.fetchone()[0]

    cur.close()

    print(f"Rows loaded into staging: {staging_count}")
    print(f"Residents in final table: {residents_count}")
    print(f"Residents with directory code: {directory_count}")
    print(f"Residents with entry code: {entry_count}")
    print(f"Residents with entry code access level: {entry_access_count}")
    print(f"Imported access levels: {access_levels_count}")
    print(f"Imported cards: {cards_count}")
    print(f"Cards with access level: {card_access_count}")


def main():
    conn = connect_db()
    cur = conn.cursor()

    print("Clearing old import data...")
    clear_tables(cur)
    conn.commit()
    cur.close()

    print("Loading CSV into staging table...")
    load_csv_to_staging(conn)

    print("Transforming staging data to residents...")
    transform_to_residents(conn)

    print("Replacing system access levels with imported access levels...")
    transform_to_access_levels(conn)

    print("Importing resident cards...")
    transform_to_cards(conn)

    show_counts(conn)

    conn.close()
    print("Import completed.")


if __name__ == "__main__":
    main()