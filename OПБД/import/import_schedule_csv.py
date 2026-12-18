"""Загрузка CSV, полученного из PDF-парсера, в stg_schedule.

CSV должен содержать заголовки, созданные import_schedule_pdf.py. Он может
быть вручную исправлен перед загрузкой. Основная таблица lesson не меняется.
"""
from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path

import pymysql

FIELDS = [
    "source_file", "source_sheet", "source_row", "source_page", "source_x", "source_y",
    "lesson_date_raw", "pair_number_raw", "time_start_raw", "time_end_raw",
    "group_names_raw", "subgroup_raw", "discipline_raw", "teacher_raw", "room_raw",
    "source_text", "source_row_key",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка правленного расписания CSV в staging")
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    if not args.csv_file.is_file():
        parser.error(f"Файл не найден: {args.csv_file}")

    with args.csv_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = set(FIELDS) - set(reader.fieldnames or [])
        if missing:
            parser.error("Не хватает колонок: " + ", ".join(sorted(missing)))
        rows = []
        for row in reader:
            rows.append(tuple(row.get(field, "").strip() or None for field in FIELDS))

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
                """INSERT INTO stg_schedule
                   (source_file, source_sheet, source_row, source_page, source_x, source_y,
                    lesson_date_raw, pair_number_raw, time_start_raw, time_end_raw,
                    group_names_raw, subgroup_raw, discipline_raw, teacher_raw, room_raw,
                    source_text, source_row_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       source_file = VALUES(source_file),
                       lesson_date_raw = VALUES(lesson_date_raw),
                       pair_number_raw = VALUES(pair_number_raw),
                       time_start_raw = VALUES(time_start_raw),
                       time_end_raw = VALUES(time_end_raw),
                       group_names_raw = VALUES(group_names_raw),
                       discipline_raw = VALUES(discipline_raw),
                       teacher_raw = VALUES(teacher_raw),
                       room_raw = VALUES(room_raw),
                       source_text = VALUES(source_text)""",
                rows,
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Загружено/обновлено строк в stg_schedule: {len(rows)}")
    print("lesson и lesson_group не изменялись.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
