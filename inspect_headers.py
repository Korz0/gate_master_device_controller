import csv

CSV_FILE = "callbox_export.csv"

with open(CSV_FILE, newline="", encoding="utf-8-sig") as f:
    reader = csv.reader(f)
    rows = list(reader)

headers = rows[1]

for i, h in enumerate(headers, start=1):
    print(i, repr(h))