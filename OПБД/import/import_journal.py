"""Импорт отметок из XLSX-журналов всех шести IT-групп в stg_journal.

Поддерживает книги с датами в строках 1–12 и студентами в колонках A/B.
Выходной этап — только staging. Отметки и даты сохраняются как сырьё,
чтобы бизнес-проверки и сопоставление с lesson выполнялись позже.

Примеры:
    python import/import_journal.py "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx"
    python import/import_journal.py "ОПБД/Оценки/операционные системы и среды.xlsx"
    python import/import_journal.py "ОПБД/Оценки/ОП.08 ОПБД.xlsx"
    python import/import_journal.py "ОПБД/Оценки/оап.xlsx" --discipline "..."

Зависимости: openpyxl, pymysql. Параметры MySQL задаются KTK_DB_*.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

import pymysql
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

ALLOWED_GROUPS = {f"0907-{number}" for number in range(51, 57)}
MARK_RE = re.compile(r"^(?:[2-5]|\+|н|н5|н\+|л|н/б|н/б\s*\([2-5]\))$", re.IGNORECASE)
DATE_LIKE_RE = re.compile(r"(?:\d{1,2}\s*[.,/]\s*\d{1,2}\s*[.,/]\s*\d{2,4}|\d{4}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2})")
HEADER_WORDS = {"дата", "тема", "часы", "часы и проведение", "фамилия", "фио", "№", "номер", "студент", "студентов", "средний балл", "итого", "оценка"}


def key_part(value: str) -> str:
    """Нормализует фамилию/имя для сравнения копий таблиц."""
    text = unicodedata.normalize("NFKD", value or "").casefold().replace("ё", "е")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-zа-я0-9]+", "", text)


def within_one_edit(left: str, right: str) -> bool:
    if left == right:
        return True
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) > len(right):
        left, right = right, left
    index_left = index_right = 0
    difference = 0
    while index_left < len(left) and index_right < len(right):
        if left[index_left] == right[index_right]:
            index_left += 1
            index_right += 1
            continue
        difference += 1
        if difference > 1:
            return False
        if len(left) == len(right):
            index_left += 1
        index_right += 1
    return True


def cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).replace("\u00a0", " ").split()).strip()


def split_name(value: object) -> tuple[str, str | None, str | None] | None:
    text = re.sub(r"\([^)]*\)", " ", cell_text(value))
    text = " ".join(text.split())
    if not text or text.casefold() in HEADER_WORDS or re.fullmatch(r"\d+(?:\.\d+)?", text):
        return None
    words = text.split()
    if not words or any(re.search(r"\d", word) for word in words):
        return None
    if not any(ch.isalpha() for ch in words[0]):
        return None
    return words[0], words[1] if len(words) > 1 else None, " ".join(words[2:]) or None


def parse_date_value(value: object, epoch) -> tuple[str | None, str, str]:
    parsed = None
    if isinstance(value, datetime):
        parsed = value.date()
    elif isinstance(value, date):
        parsed = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool) and 46200 <= value <= 46700:
        try:
            converted = from_excel(value, epoch)
            parsed = converted.date() if isinstance(converted, datetime) else converted
        except (OverflowError, ValueError, TypeError):
            pass
    raw = cell_text(value)
    if parsed is None:
        if re.fullmatch(r"\d{5}(?:\.0+)?", raw):
            try:
                converted = from_excel(float(raw), epoch)
                parsed = converted.date() if isinstance(converted, datetime) else converted
            except (OverflowError, ValueError, TypeError):
                pass
        for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d,%m,%Y"):
            if parsed is not None:
                break
            try:
                parsed = datetime.strptime(raw, fmt).date()
                break
            except ValueError:
                pass
    if parsed is None:
        return None, raw, "BAD_DATE"
    if not date(2026, 9, 1) <= parsed <= date(2026, 12, 31):
        return parsed.isoformat(), raw, "DATE_OUT_OF_SEMESTER"
    return parsed.isoformat(), raw, "OK"


def date_value(value: object, epoch) -> tuple[str | None, str]:
    iso_date, raw, status = parse_date_value(value, epoch)
    return (iso_date if status == "OK" else None), raw


def find_date_row(ws, epoch):
    best = None
    if ws.max_row is None or ws.max_column is None:
        ws.reset_dimensions()
    for row_no in range(1, min(ws.max_row or 12, 12) + 1):
        row = next(ws.iter_rows(min_row=row_no, max_row=row_no, values_only=True), ())
        dates = []
        bad_dates = []
        start_column = 2 if any(isinstance(value, (date, datetime)) for value in row[:3]) else 0
        for col_no in range(start_column, len(row)):
            iso, raw, status = parse_date_value(row[col_no], epoch)
            if status == "OK" and iso:
                dates.append((col_no, iso, raw))
            elif status == "DATE_OUT_OF_SEMESTER":
                bad_dates.append((col_no, iso, raw, status))
            elif status == "BAD_DATE" and DATE_LIKE_RE.search(raw):
                bad_dates.append((col_no, None, raw, status))
        if len(dates) >= 3 and (best is None or len(dates) > len(best[1])):
            best = (row_no, dates, bad_dates)
    return best


def find_student_name(row: tuple[object, ...], discipline: str) -> str:
    row_labels = {cell_text(value).casefold() for value in row[:3] if value is not None}
    if row_labels & HEADER_WORDS:
        return ""

    row_number = cell_text(row[0]) if row else ""
    if discipline == "Основы проектирования баз данных":
        surname = cell_text(row[1]) if len(row) > 1 else ""
        given_name = cell_text(row[2]) if len(row) > 2 else ""
        if re.fullmatch(r"\d+(?:\.0+)?", row_number) and split_name(surname) and split_name(given_name):
            return f"{surname} {given_name}"
        return ""

    if re.fullmatch(r"\d+(?:\.0+)?", row_number):
        candidate = cell_text(row[1]) if len(row) > 1 else ""
        return candidate if split_name(candidate) else ""

    candidate = cell_text(row[0]) if row else ""
    name_parts = split_name(candidate)
    return candidate if name_parts and len(candidate.split()) >= 2 else ""


def infer_discipline(path: Path) -> str | None:
    stem = path.stem.casefold()
    if "архетиктура" in stem or "архитектура" in stem:
        return "Архитектура аппаратных средств"
    if "операционные системы" in stem or re.search(r"(^|[^\w])ос([^\w]|$)", stem):
        return "Операционные системы и среды"
    if "оп.08" in stem or "опбд" in stem:
        return "Основы проектирования баз данных"
    if "оап" in stem:
        return "ОП.04 Алгоритмизация"
    return None


def normalize_group_sheet(sheet_name: str, workbook_path: Path) -> str | None:
    sheet_name = sheet_name.strip()
    if sheet_name in ALLOWED_GROUPS:
        return sheet_name
    if workbook_path.stem.casefold() == "оап" and sheet_name in {str(n) for n in range(51, 57)}:
        return f"0907-{sheet_name}"
    return None


def parse_workbook(path: Path, discipline: str):
    wb = load_workbook(path, read_only=True, data_only=True)
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    records: list[tuple] = []
    errors: list[tuple] = []
    for ws in wb.worksheets:
        group_name = normalize_group_sheet(ws.title, path)
        if group_name not in ALLOWED_GROUPS:
            continue
        header = find_date_row(ws, wb.epoch)
        if not header:
            errors.append(("BAD_DATE", ws.title, group_name, None, 1, "", "Не найдена строка с датами в первых 12 строках"))
            continue
        date_row_no, date_columns, bad_dates = header
        for col_no, parsed_value, raw_date, status in bad_dates:
            error_code = status
            message = ("Дата вне границ семестра" if status == "DATE_OUT_OF_SEMESTER"
                       else "Дата не распознана")
            errors.append((error_code, ws.title, group_name, None, date_row_no, raw_date, message))
        date_columns_by_date: dict[str, list[tuple[int, str]]] = {}
        for col_no, iso_date, raw_date in date_columns:
            date_columns_by_date.setdefault(iso_date, []).append((col_no, raw_date))
        for iso_date, columns in date_columns_by_date.items():
            if len(columns) > 1:
                col_list = ", ".join(str(col_no + 1) for col_no, _ in columns)
                errors.append(("BAD_DATE", ws.title, group_name, None, date_row_no, iso_date,
                               f"Одна дата повторяется в столбцах {col_list}; отметки будут объединены при разборе"))

        seen_students: list[tuple[str, str]] = []
        for row_no, row in enumerate(ws.iter_rows(min_row=date_row_no + 1, values_only=True), start=date_row_no + 1):
            name = find_student_name(row, discipline)
            if not name:
                continue
            name_parts = split_name(name)
            if not name_parts:
                continue
            surname_key = key_part(name_parts[0])
            initial = key_part(name_parts[1] or "")[:1]
            # Повторные блоки одной таблицы содержат те же ФИО, иногда с опечаткой.
            # Оставляем первый блок, иначе оценки дублируются.
            if any(initial == seen_initial
                   and (surname_key == seen_surname
                        or (len(surname_key) >= 4 and within_one_edit(surname_key, seen_surname)))
                   for seen_surname, seen_initial in seen_students):
                continue
            seen_students.append((surname_key, initial))
            for iso_date, date_columns_for_day in date_columns_by_date.items():
                raw_marks = [
                    (col_no, cell_text(row[col_no]))
                    for col_no, _raw_date in date_columns_for_day
                    if col_no < len(row) and cell_text(row[col_no]) not in ("", "-")
                ]
                if not raw_marks:
                    continue
                source_marks = [mark for _col, mark in raw_marks]
                if any(mark.casefold() in {"н5", "н+"} for mark in source_marks):
                    errors.append(("AMBIGUOUS_MARK", ws.title, group_name, name, row_no,
                                   " | ".join(source_marks), "Отметка вида н5/н+ требует ручной проверки"))
                    continue

                grade_values = []
                attendance_values = []
                invalid_mark = None
                for source_mark in source_marks:
                    absent_grade = re.fullmatch(r"н/б\s*\(([2-5])\)", source_mark, re.IGNORECASE)
                    if absent_grade:
                        grade_values.append(int(absent_grade.group(1)))
                        attendance_values.append("absent")
                    elif re.fullmatch(r"\d+(?:\.0+)?", source_mark):
                        numeric_grade = int(float(source_mark))
                        if numeric_grade not in range(2, 6):
                            errors.append(("GRADE_OUT_OF_RANGE", ws.title, group_name, name, row_no,
                                           source_mark, "Числовая оценка вне диапазона 2–5"))
                            invalid_mark = source_mark
                            break
                        grade_values.append(numeric_grade)
                    elif source_mark == "+":
                        attendance_values.append("present")
                    elif source_mark.casefold() in {"н", "н/б"}:
                        attendance_values.append("absent")
                    elif source_mark.casefold() == "л":
                        attendance_values.append("late")
                    else:
                        errors.append(("NOT_A_GRADE", ws.title, group_name, name, row_no,
                                       source_mark, "Значение ячейки не входит в утверждённые оценки/отметки"))
                        invalid_mark = source_mark
                        break
                if invalid_mark:
                    continue
                if len(set(grade_values)) > 1 or len(set(attendance_values)) > 1:
                    errors.append(("AMBIGUOUS_MARK", ws.title, group_name, name, row_no,
                                   " | ".join(source_marks), f"Конфликт оценок/посещаемости за {iso_date}"))
                    continue
                grade_candidate = grade_values[0] if grade_values else None
                attendance_candidate = attendance_values[0] if attendance_values else None
                mark = " | ".join(source_marks)
                col_key = ",".join(str(col_no) for col_no, _ in date_columns_for_day)
                cell_key = hashlib.sha256(
                    f"{source_hash}|{ws.title}|{discipline}|{row_no}|{col_key}|{name}|{iso_date}".encode("utf-8")
                ).hexdigest()
                records.append((ws.title, group_name, name, *name_parts, row_no, iso_date,
                                mark, grade_candidate, attendance_candidate, cell_key))
    wb.close()
    return records, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка XLSX-журнала в stg_journal")
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--discipline", help="Название дисциплины; обычно определяется по имени файла")
    args = parser.parse_args()
    if not args.workbook.is_file():
        parser.error(f"Файл не найден: {args.workbook}")
    discipline = args.discipline or infer_discipline(args.workbook)
    if not discipline:
        parser.error("Дисциплина не распознана по имени файла; укажите --discipline")

    records, errors = parse_workbook(args.workbook, discipline)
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
            for sheet, group_name, name, last_name, first_name, middle_name, row_no, iso_date, mark, grade_candidate, attendance_candidate, cell_key in records:
                cursor.execute(
                    """INSERT INTO stg_journal
                       (source_file, source_sheet, source_row, group_name_raw,
                        discipline_raw, student_name_raw, last_name_raw, first_name_raw,
                        middle_name_raw, lesson_date_raw, raw_mark, grade_candidate,
                        attendance_candidate, source_cell_key)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON DUPLICATE KEY UPDATE
                           raw_mark = VALUES(raw_mark),
                           grade_candidate = VALUES(grade_candidate),
                           attendance_candidate = VALUES(attendance_candidate)""",
                    (source_file, sheet, row_no, group_name, discipline, name,
                     last_name, first_name, middle_name, iso_date, mark,
                     grade_candidate, attendance_candidate, cell_key),
                )
            for code, sheet, group_name, name, row_no, raw_value, message in errors:
                cursor.execute(
                    """INSERT INTO import_error
                       (error_code, source_file, source_sheet, source_row, source_value, error_message)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (code, source_file, sheet, row_no, raw_value,
                     f"{group_name or ''} {name or ''}: {message}"),
                )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Отметок загружено в stg_journal: {len(records)}; отклонено значений/дублей: {len(errors)}")
    print("Основные оценки не создавались; проверьте ambiguous marks и даты вне семестра.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
