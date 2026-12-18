"""Загрузка расписания CSV в stg_schedule.

Поддерживаются как общие CSV, так и файлы из import_schedule_pdf.py.
Повторный импорт PDF-CSV идемпотентен по source_row_key.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
from pathlib import Path

import pymysql

PDF_FIELDS = {
    "source_file", "source_sheet", "source_row", "source_page", "source_x", "source_y",
    "lesson_date_raw", "pair_number_raw", "time_start_raw", "time_end_raw",
    "group_names_raw", "lesson_group_key", "subgroup_raw", "discipline_raw", "teacher_raw", "room_raw",
    "source_text", "source_row_key",
}
GENERIC_FIELDS = {
    "lesson_date", "pair_number", "time_start", "time_end", "group_names",
    "subgroup", "discipline", "teacher", "room",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка CSV расписания в stg_schedule")
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    if not args.csv_file.is_file():
        parser.error(f"Файл не найден: {args.csv_file}")

    source_path = str(args.csv_file.resolve())
    file_hash = hashlib.sha256(args.csv_file.read_bytes()).hexdigest()
    error_file = args.csv_file.with_name(args.csv_file.stem + "_errors.csv")
    source_errors = []
    if error_file.exists():
        with error_file.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                source_errors.append((
                    row.get("error_code", "BAD_DATE").strip() or "BAD_DATE",
                    row.get("source_file", "").strip() or None,
                    row.get("source_sheet", "").strip() or None,
                    row.get("source_page", "").strip() or None,
                    row.get("source_value", "").strip() or None,
                    row.get("error_message", "").strip() or "Не удалось распознать дату PDF",
                ))
    with args.csv_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        if PDF_FIELDS.issubset(fields):
            records = []
            for row_no, row in enumerate(reader, start=2):
                values = [row.get(field, "").strip() or None for field in (
                    "source_file", "source_sheet", "source_row", "source_page", "source_x", "source_y",
                    "lesson_date_raw", "pair_number_raw", "time_start_raw", "time_end_raw",
                    "group_names_raw", "lesson_group_key", "subgroup_raw", "discipline_raw", "teacher_raw", "room_raw", "source_text",
                )]
                values.append(row.get("source_row_key", "").strip() or hashlib.sha256(
                    f"{file_hash}|{row_no}".encode("utf-8")
                ).hexdigest())
                records.append(tuple(values))
        elif GENERIC_FIELDS.issubset(fields):
            records = []
            for row_no, row in enumerate(reader, start=2):
                key = hashlib.sha256(f"{file_hash}|{row_no}".encode("utf-8")).hexdigest()
                records.append((
                    source_path, "CSV", row_no, None, None, None,
                    row.get("lesson_date", "").strip() or None,
                    row.get("pair_number", "").strip() or None,
                    row.get("time_start", "").strip() or None,
                    row.get("time_end", "").strip() or None,
                    row.get("group_names", "").strip() or None,
                    row.get("subgroup", "").strip() or None,
                    row.get("discipline", "").strip() or None,
                    row.get("teacher", "").strip() or None,
                    row.get("room", "").strip() or None,
                    None, key,
                ))
        else:
            parser.error("Заголовки CSV не соответствуют ни общему шаблону, ни PDF-экспорту")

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
                    group_names_raw, lesson_group_key, subgroup_raw, discipline_raw, teacher_raw, room_raw,
                    source_text, source_row_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       source_file = VALUES(source_file),
                       lesson_date_raw = VALUES(lesson_date_raw),
                       pair_number_raw = VALUES(pair_number_raw),
                       time_start_raw = VALUES(time_start_raw),
                       time_end_raw = VALUES(time_end_raw),
                       group_names_raw = VALUES(group_names_raw),
                       lesson_group_key = VALUES(lesson_group_key),
                       discipline_raw = VALUES(discipline_raw),
                       teacher_raw = VALUES(teacher_raw),
                       room_raw = VALUES(room_raw),
                       source_text = VALUES(source_text)""",
                records,
            )
            if source_errors:
                cursor.executemany(
                    """INSERT INTO import_error
                       (error_code, source_file, source_sheet, source_row, source_value, error_message)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    source_errors,
                )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Загружено/обновлено строк в stg_schedule: {len(records)}")
    print("lesson и lesson_group не изменялись.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
