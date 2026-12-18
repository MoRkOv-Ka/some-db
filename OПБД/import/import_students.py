"""Импорт XLSX списков студентов в staging и, отдельно, в основную таблицу.

По умолчанию загружает только stg_student. Повторяющиеся фамилии не объединяются.
После проверки staging запуск с --promote переносит строки в student и сохраняет
фамилию, а имя/отчество только если они есть в исходном документе.

Примеры:
  python import/import_students.py "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx"
  python import/import_students.py "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx" --promote

Зависимости: openpyxl, pymysql. Параметры MySQL задаются KTK_DB_*.
"""
from __future__ import annotations

import argparse
import os
import re
import unicodedata
from pathlib import Path

import pymysql
from openpyxl import load_workbook

ALLOWED_GROUPS = {f"0907-{number}" for number in range(51, 57)}
# Итоговые строки дашборда на листах журналов не являются студентами.
NON_STUDENT_LABELS = {
    "студентов в группе", "средний балл", "средний балл группы", "посещаемость группы",
    "студентов с оценками", "по состоянию на", "осталось пар", "вид занятий",
    "лекции", "практика", "правила расчёта", "правила расчета", "итоговая оценка",
    "всего пар", "тема", "дата", "часы и проведение", "фамилия", "фио", "№",
}


def clean(value: object) -> str:
    text = unicodedata.normalize("NFC", str(value or "")).replace("\u00a0", " ").replace("\u200b", "")
    return " ".join(text.split()).strip(" .;,")


def split_name(value: str) -> tuple[str, str | None, str | None] | None:
    parts = value.split()
    if not parts or any(re.search(r"\d", part) for part in parts):
        return None
    return parts[0], parts[1] if len(parts) > 1 else None, " ".join(parts[2:]) or None


def is_student_name(value: str) -> bool:
    """Отсекает заголовки и итоговые строки дашборда от ФИО."""
    text = clean(value)
    if not text or text.casefold() in NON_STUDENT_LABELS:
        return False
    compact = re.sub(r"[^a-zа-яё]", "", text.casefold())
    if compact.startswith((
        "студентов", "средний", "посещаемость", "осталось", "посостоянию",
        "правила", "видзанят", "лекции", "практика", "всего", "изних",
        "итоговая", "часы", "тема", "дата", "преподаватель",
    )):
        return False
    if any(ch.isdigit() for ch in text):
        return False
    parts = text.split()
    if not 1 <= len(parts) <= 4:
        return False
    if len(parts) == 1:
        return len(parts[0]) > 1 and parts[0][0].isupper()
    return all(len(part) > 1 and part[0].isupper() for part in parts)


def name_from_row(row: tuple[object, ...]) -> str:
    if row and clean(row[0]).casefold() in {
        "дата", "тема", "часы и проведение", "№", "фио", "фамилия"
    }:
        return ""
    surname = clean(row[1]) if len(row) > 1 else ""
    first_name = clean(row[2]) if len(row) > 2 else ""
    row_number = clean(row[0]) if row else ""
    if re.fullmatch(r"\d+(?:\.0+)?", row_number) and is_student_name(surname):
        if is_student_name(first_name):
            return f"{surname} {first_name}"
        return surname
    for index in (1, 0):
        if index < len(row):
            candidate = clean(row[index])
            if is_student_name(candidate) and len(candidate.split()) >= 2:
                return candidate
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка списков студентов XLSX")
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--promote", action="store_true", help="После staging перенести записи в student")
    args = parser.parse_args()
    if not args.workbook.is_file():
        parser.error(f"Файл не найден: {args.workbook}")

    workbook = load_workbook(args.workbook, read_only=True, data_only=True)
    records: list[tuple] = []
    for sheet in workbook.worksheets:
        group_name = sheet.title.strip()
        if group_name not in ALLOWED_GROUPS:
            continue
        seen_names: set[str] = set()
        for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            raw_name = name_from_row(row)
            parts = split_name(raw_name) if raw_name else None
            if not parts:
                continue
            normalized = " ".join(raw_name.casefold().split())
            if normalized in seen_names:
                continue
            seen_names.add(normalized)
            records.append((group_name, row_number, raw_name, *parts))
    workbook.close()
    if not records:
        parser.error("Не найдены строки студентов на листах 0907-51...0907-56")

    source_file = str(args.workbook.resolve())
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
                """INSERT INTO stg_student
                   (source_file, source_sheet, source_row, group_name_raw, full_name_raw,
                    last_name_raw, first_name_raw, middle_name_raw)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       full_name_raw = VALUES(full_name_raw),
                       last_name_raw = VALUES(last_name_raw),
                       first_name_raw = VALUES(first_name_raw),
                       middle_name_raw = VALUES(middle_name_raw)""",
                [(source_file, group, row_no, group, raw, last, first, middle)
                 for group, row_no, raw, last, first, middle in records],
            )
            if args.promote:
                cursor.execute(
                    """INSERT INTO student
                       (student_group_id, last_name, first_name, middle_name, name_norm,
                        source_file, source_sheet, source_row)
                       SELECT sg.student_group_id, st.last_name_raw, st.first_name_raw,
                              st.middle_name_raw,
                              LOWER(TRIM(CONCAT_WS(' ', st.last_name_raw,
                                                   st.first_name_raw, st.middle_name_raw))),
                              st.source_file, st.source_sheet, st.source_row
                       FROM stg_student AS st
                       JOIN student_group AS sg ON sg.group_name = st.group_name_raw
                       WHERE st.source_file = %s
                       ON DUPLICATE KEY UPDATE
                           last_name = VALUES(last_name),
                           first_name = VALUES(first_name),
                           middle_name = VALUES(middle_name),
                           name_norm = VALUES(name_norm)""",
                    (source_file,),
                )
                cursor.execute(
                    """INSERT INTO import_error
                       (error_code, source_file, source_sheet, source_row, source_value, error_message)
                       SELECT 'UNKNOWN_GROUP', st.source_file, st.source_sheet, st.source_row,
                              st.group_name_raw, 'Группа отсутствует в student_group'
                       FROM stg_student AS st
                       LEFT JOIN student_group AS sg ON sg.group_name = st.group_name_raw
                       WHERE st.source_file = %s AND sg.student_group_id IS NULL""",
                    (source_file,),
                )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Загружено строк в stg_student: {len(records)}")
    print("Записи student не менялись." if not args.promote else "Строки сопоставлены со справочником и перенесены в student.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
