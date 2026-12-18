"""Переносит сверенный список студентов в основную таблицу student.

Читает data/csv/student_reconciliation.csv, созданный import/reconcile_students.py.
Требует, чтобы справочники specialty/student_group уже были загружены
(sql/10_reference.sql). Скрипт идемпотентен.

Запуск:
    python import/promote_students.py
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data/csv/student_reconciliation.csv"
SOURCE_FILES = {
    "op02": ROOT / "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx",
    "os": ROOT / "ОПБД/Оценки/операционные системы и среды.xlsx",
    "op08": ROOT / "ОПБД/Оценки/ОП.08 ОПБД.xlsx",
    "op04": ROOT / "ОПБД/Оценки/оап.xlsx",
}


def pick_source(source_rows: str) -> tuple[str, str, int] | None:
    """Берёт первую ссылку вида op02:0907-51:4 для трассировки происхождения."""
    for token in (part.strip() for part in source_rows.split("|")):
        pieces = token.split(":")
        if len(pieces) != 3:
            continue
        kind, sheet, row = pieces
        if kind in SOURCE_FILES and row.isdigit():
            return str(SOURCE_FILES[kind].resolve()), sheet, int(row)
    return None


def main() -> int:
    if not CSV_PATH.is_file():
        raise SystemExit(f"Не найден CSV: {CSV_PATH}. Сначала запустите import/reconcile_students.py")
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    connection = pymysql.connect(
        host=os.getenv("KTK_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("KTK_DB_PORT", "3306")),
        user=os.getenv("KTK_DB_USER", "root"),
        password=os.getenv("KTK_DB_PASSWORD", ""),
        database=os.getenv("KTK_DB_NAME", "ktk_journal"),
        charset="utf8mb4",
        autocommit=False,
    )
    inserted = updated = skipped = 0
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT group_name, student_group_id FROM student_group")
            groups = dict(cursor.fetchall())
            for row in rows:
                group = row["group_name"]
                if group not in groups:
                    print(f"Пропуск: группа {group} отсутствует в student_group")
                    skipped += 1
                    continue
                last = row["canonical_last_name"]
                first = row["canonical_first_name"] or None
                middle = row["canonical_middle_name"] or None
                norm = " ".join(part for part in (last, first, middle) if part).casefold()
                source = pick_source(row["source_rows"])
                source_file, source_sheet, source_row = source if source else (None, None, None)

                cursor.execute(
                    """SELECT student_id FROM student
                       WHERE student_group_id = %s AND last_name = %s
                         AND COALESCE(first_name, '') = COALESCE(%s, '')
                         AND COALESCE(middle_name, '') = COALESCE(%s, '')""",
                    (groups[group], last, first, middle),
                )
                existing = cursor.fetchone()
                if existing:
                    cursor.execute(
                        """UPDATE student SET name_norm = %s,
                               source_file = COALESCE(source_file, %s),
                               source_sheet = COALESCE(source_sheet, %s),
                               source_row = COALESCE(source_row, %s)
                           WHERE student_id = %s""",
                        (norm, source_file, source_sheet, source_row, existing[0]),
                    )
                    updated += 1
                else:
                    cursor.execute(
                        """INSERT INTO student
                           (student_group_id, last_name, first_name, middle_name, name_norm,
                            source_file, source_sheet, source_row)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                        (groups[group], last, first, middle, norm,
                         source_file, source_sheet, source_row),
                    )
                    inserted += 1

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"student: добавлено {inserted}, обновлено {updated}, пропущено {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
