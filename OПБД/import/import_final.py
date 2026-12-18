"""Загрузка CSV итоговых результатов в stg_final.

Заголовки CSV в UTF-8:
group_name,student_name,discipline,semester,result

Никакие итоговые записи не создаются автоматически: строки сначала
поступают в staging, затем требуют сопоставления и проверки формы.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
from pathlib import Path

import pymysql

REQUIRED = {"group_name", "student_name", "discipline", "semester", "result"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка CSV зачётки в stg_final")
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    if not args.csv_file.is_file():
        parser.error(f"Файл не найден: {args.csv_file}")

    with args.csv_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED.issubset(set(reader.fieldnames)):
            missing = sorted(REQUIRED - set(reader.fieldnames or []))
            parser.error("В CSV отсутствуют обязательные заголовки: " + ", ".join(missing))
        records = []
        source_file = str(args.csv_file.resolve())
        for row_number, row in enumerate(reader, start=2):
            raw_name = " ".join(row.get("student_name", "").split()) or None
            parts = raw_name.split() if raw_name else []
            last_name = parts[0] if parts else None
            first_name = parts[1] if len(parts) > 1 else None
            middle_name = " ".join(parts[2:]) or None if len(parts) > 2 else None
            source_key = hashlib.sha256(f"{source_file}|{row_number}".encode("utf-8")).hexdigest()
            records.append((
                source_file, None, row_number,
                row.get("group_name", "").strip() or None,
                raw_name, last_name, first_name, middle_name,
                row.get("discipline", "").strip() or None,
                row.get("semester", "").strip() or None,
                row.get("result", "").strip() or None,
            ))

    connection = pymysql.connect(
        host=os.getenv("KTK_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("KTK_DB_PORT", "3306")),
        user=os.getenv("KTK_DB_USER", "root"),
        password=os.getenv("KTK_DB_PASSWORD", ""),
        database=os.getenv("KTK_DB_NAME", "ktk_journal"),
        charset="utf8mb4",
        autocommit=False,
    )
    try:
        with connection.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO stg_final
                   (source_file, source_sheet, source_row, group_name_raw,
                    student_name_raw, last_name_raw, first_name_raw, middle_name_raw,
                    discipline_raw, semester_raw, result_raw, source_row_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       result_raw = VALUES(result_raw),
                       student_name_raw = VALUES(student_name_raw),
                       last_name_raw = VALUES(last_name_raw),
                       first_name_raw = VALUES(first_name_raw),
                       middle_name_raw = VALUES(middle_name_raw)""",
                [(*record, hashlib.sha256(f"{source_file}|{record[2]}".encode("utf-8")).hexdigest())
                 for record in records],
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Загружено строк итоговых результатов в stg_final: {len(records)}")
    print("Основная таблица final_result не изменялась.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
