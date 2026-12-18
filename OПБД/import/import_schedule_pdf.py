"""Извлечение строк расписания из помесячных PDF в stg_schedule.

PDF сетки могут содержать обрезанные названия, неполные группы и несколько
колонок преподавателей. Парсер сохраняет обнаруженные пары строк «дисциплина /
группа» с датой, координатами, а также преподавателем, аудиторией, номером пары
и временем, определёнными по координатам ячейки. Нераспознанные значения
остаются NULL и не угадываются.

Зависимости: pymupdf, pymysql. Параметры БД: KTK_DB_HOST/PORT/USER/PASSWORD/NAME.
Запуск: python import/import_schedule_pdf.py "ОПБД/Расписание"
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import unicodedata
from datetime import date
from pathlib import Path

import pymupdf as fitz

GROUP_RE = re.compile(r"^\s*((?:\d{4}-\d{2}[А-Яа-яA-Za-z]?)(?:\s*,\s*\d{4}-\d{2}[А-Яа-яA-Za-z]?)*)\s*$")
GROUP_TOKEN_RE = re.compile(r"^\d{4}-\d{2}[А-Яа-яA-Za-z]?,?$")
DISCIPLINE_RE = re.compile(r"\b(?:ОП|ОУД|ОГСЭ|ЕН|СГ|МДК|ПП|УП|ПОО)\.\s*\d{1,2}(?:\.\d{1,2})?(?:\.\d{1,2})?\b", re.I)
DATE_RE = re.compile(r"на\s+(\d{1,2})[.]([01]?\d)[.]((?:20)?\d{2})", re.I)
PAIR_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2})[:.](\d{2})$")
ROOM_TOKEN_RE = re.compile(
    r"^(?:З-\d+[А-Яа-яA-Za-z]?|\d{1,4}[А-Яа-яA-Za-z]?|[А-Я]-?\d+[А-Яа-яA-Za-z]?"
    r"|акт\.?\s*зал|актовый\s+зал|спортзал|спорт\.?\s*зал|moodle|\.?дист(?:ант)?)$",
    re.IGNORECASE,
)


def norm(value: str) -> str:
    value = unicodedata.normalize("NFC", value).replace("\u00a0", " ")
    return " ".join(value.split()).strip()


def parse_date(page_text: str) -> date | None:
    match = DATE_RE.search(page_text)
    if not match:
        return None
    year = int(match.group(3))
    if year < 100:
        year += 2000
    try:
        return date(year, int(match.group(2)), int(match.group(1)))
    except ValueError:
        return None


TEACHER_SURNAME_RE = re.compile(r"^[А-ЯЁ][а-яё\-]+$")
TEACHER_INITIALS_RE = re.compile(r"^[А-ЯЁ]\.(?:[А-ЯЁ]\.)?$")


def extract_teacher_headers(page: fitz.Page) -> list[dict]:
    """Находит шапки панелей преподавателей («Фамилия И.О.») с координатами."""
    headers: list[dict] = []
    for word in page.get_text("words"):
        x0, y0, x1, y1, text = word[0], word[1], word[2], word[3], word[4].strip()
        if not TEACHER_SURNAME_RE.match(text):
            continue
        same_line = [
            other for other in page.get_text("words")
            if abs(other[1] - y0) < 2 and other[0] > x1 - 1 and other[0] - x1 < 45
        ]
        same_line.sort(key=lambda item: item[0])
        if not same_line:
            continue
        initials = same_line[0][4].strip()
        if TEACHER_INITIALS_RE.match(initials):
            headers.append({"x": x0, "y": y0, "name": f"{text} {initials}"})
    return headers


def extract_room(words: list[tuple], group_x: float, group_y: float) -> str | None:
    """Аудитория в той же строке, что и группа, правее неё (колонка «Ауд.»)."""
    candidates = []
    for word in words:
        x0, y0, text = word[0], word[1], norm(word[4])
        if abs(y0 - group_y) > 4.5 or not (group_x + 50 <= x0 <= group_x + 135):
            continue
        if GROUP_TOKEN_RE.match(text) or not ROOM_TOKEN_RE.match(text):
            continue
        candidates.append((abs(x0 - (group_x + 90)), x0, text))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][2]


def extract_pair_time(
    words: list[tuple], group_y: float
) -> tuple[str | None, str | None, str | None]:
    """Номер пары и время по общей шкале пар слева от сетки."""
    pair_labels = []
    time_ranges = []
    for word in words:
        x0, y0, text = word[0], word[1], norm(word[4])
        if x0 < 32 and re.fullmatch(r"[1-7]", text):
            pair_labels.append((y0, int(text)))
        elif x0 < 95:
            match = PAIR_TIME_RE.match(text)
            if match:
                time_ranges.append((y0, match))
    if not pair_labels:
        return None, None, None
    pair_labels.sort(key=lambda item: abs(item[0] - group_y))
    pair_y, pair_number = pair_labels[0]
    if abs(pair_y - group_y) > 16:
        return None, None, None
    times = sorted(
        ((abs(y0 - (pair_y + 7)), match) for y0, match in time_ranges),
        key=lambda item: item[0],
    )
    if not times or times[0][0] > 10:
        return str(pair_number), None, None
    match = times[0][1]
    start = f"{int(match.group(1)):02d}:{match.group(2)}:00"
    end = f"{int(match.group(3)):02d}:{match.group(4)}:00"
    return str(pair_number), start, end


def extract_page_lines(page: fitz.Page) -> list[dict]:
    words = page.get_text("words")
    by_line: dict[tuple[int, int], list[tuple]] = {}
    for word in words:
        x0, y0, x1, y1, text, block_no, line_no, word_no = word
        key = (block_no, line_no)
        by_line.setdefault(key, []).append(word)
    lines = []
    for items in by_line.values():
        items.sort(key=lambda item: item[0])
        text = norm(" ".join(item[4] for item in items))
        if not text:
            continue
        lines.append({
            "x": min(item[0] for item in items),
            "y": sum(item[1] for item in items) / len(items),
            "text": text,
        })
    return sorted(lines, key=lambda item: (item["y"], item["x"]))


def extract_pdf(path: Path) -> tuple[list[tuple], list[tuple]]:
    doc = fitz.open(path)
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    rows: list[tuple] = []
    errors: list[tuple] = []
    document_text = "\n".join(page.get_text() for page in doc)
    file_date = parse_date(document_text)
    for page_no, page in enumerate(doc, start=1):
        lines = extract_page_lines(page)
        page_words = page.get_text("words")
        teacher_headers = extract_teacher_headers(page)
        lesson_date = file_date
        if lesson_date is None and page_no == 1:
            errors.append((path, page_no, "", "Дата PDF не распознана в тексте файла"))

        candidates = []
        for index, line in enumerate(lines):
            if not DISCIPLINE_RE.search(line["text"]):
                continue
            # Ищем ближайшую следующую строку с группой в том же PDF-блоке,
            # не переходя через новую строку предмета.
            for following in lines[index + 1:index + 4]:
                if following["y"] - line["y"] > 18:
                    break
                match = GROUP_RE.match(following["text"])
                if match and abs(following["x"] - line["x"]) < 8:
                    candidates.append((line, following, match.group(1)))
                    break
                if DISCIPLINE_RE.search(following["text"]):
                    break

        for ordinal, (discipline_line, group_line, raw_groups) in enumerate(candidates, start=1):
            source_text = discipline_line["text"] + " | " + group_line["text"]
            group_names = sorted({part.strip() for part in raw_groups.split(",")})
            group_names_raw = ", ".join(group_names)
            teacher_columns = [
                header for header in teacher_headers
                if abs(header["x"] - discipline_line["x"]) <= 6
                and 0 < discipline_line["y"] - header["y"] < 400
            ]
            teacher_name = (
                max(teacher_columns, key=lambda header: header["y"])["name"]
                if teacher_columns else None
            )
            room_raw = extract_room(page_words, group_line["x"], group_line["y"])
            pair_number_raw, time_start_raw, time_end_raw = extract_pair_time(
                page_words, group_line["y"]
            )
            lesson_group_key = hashlib.sha256(
                f"{file_hash}:{page_no}:{discipline_line['x']:.2f}:{discipline_line['y']:.2f}".encode("utf-8")
            ).hexdigest()
            source_row = ordinal
            source_row_key = hashlib.sha256(
                f"{lesson_group_key}:{group_names_raw}".encode("utf-8")
            ).hexdigest()
            rows.append((
                str(path), file_hash, source_row, page_no,
                round(float(min(discipline_line["x"], group_line["x"])), 2),
                round(float(discipline_line["y"]), 2),
                lesson_date.isoformat() if lesson_date else None,
                pair_number_raw, time_start_raw, time_end_raw,
                group_names_raw, lesson_group_key, None,
                discipline_line["text"], teacher_name, room_raw, source_text, source_row_key,
            ))
    doc.close()
    return rows, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка строк-кандидатов PDF расписания в staging")
    parser.add_argument("path", type=Path, help="PDF-файл или корень каталога расписаний")
    parser.add_argument("--csv-out", type=Path, help="Сохранить распознанные строки в CSV вместо MySQL")
    args = parser.parse_args()
    pdfs = [args.path] if args.path.is_file() else sorted(args.path.rglob("*.pdf"))
    if not pdfs:
        parser.error(f"PDF-файлы не найдены: {args.path}")

    rows: list[tuple] = []
    errors: list[tuple] = []
    seen_hashes: set[str] = set()
    unique_pdfs = []
    for pdf in pdfs:
        file_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if file_hash in seen_hashes:
            continue
        seen_hashes.add(file_hash)
        unique_pdfs.append(pdf)
    pdfs = unique_pdfs
    for pdf in pdfs:
        found, pdf_errors = extract_pdf(pdf)
        rows.extend(found)
        errors.extend((str(path), "PDF", page, raw, message)
                      for path, page, raw, message in pdf_errors)

    if args.csv_out:
        args.csv_out.parent.mkdir(parents=True, exist_ok=True)
        columns = [
            "source_file", "source_sheet", "source_row", "source_page", "source_x", "source_y",
            "lesson_date_raw", "pair_number_raw", "time_start_raw", "time_end_raw",
            "group_names_raw", "lesson_group_key", "subgroup_raw", "discipline_raw", "teacher_raw", "room_raw",
            "source_text", "source_row_key",
        ]
        with args.csv_out.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(rows)
        error_path = args.csv_out.with_name(args.csv_out.stem + "_errors.csv")
        with error_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["error_code", "source_file", "source_sheet", "source_page", "source_value", "error_message"])
            writer.writerows(errors)
        print(f"CSV сохранён: {args.csv_out}; строк-кандидатов: {len(rows)}")
        print(f"Ошибки/неизвестные даты: {error_path}; записей: {len(errors)}")
        print("Пара/время и аудитория извлечены по координатам; нераспознанные остаются NULL.")
        return 0

    import pymysql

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
                    group_names_raw, lesson_group_key, subgroup_raw, discipline_raw,
                    teacher_raw, room_raw, source_text, source_row_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       source_file = VALUES(source_file),
                       lesson_date_raw = VALUES(lesson_date_raw),
                       discipline_raw = VALUES(discipline_raw),
                       pair_number_raw = VALUES(pair_number_raw),
                       time_start_raw = VALUES(time_start_raw),
                       time_end_raw = VALUES(time_end_raw),
                       room_raw = VALUES(room_raw),
                       source_text = VALUES(source_text)""",
                rows,
            )
            cursor.executemany(
                """INSERT INTO import_error
                   (error_code, source_file, source_sheet, source_row, source_value, error_message)
                   VALUES ('BAD_DATE', %s, %s, %s, %s, %s)""",
                errors,
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"PDF обработано: {len(pdfs)}; строк-кандидатов в staging: {len(rows)}")
    print(f"Страниц с нераспознанной датой: {len(errors)}")
    print("Пара/время и аудитория извлечены по координатам; нераспознанные остаются NULL.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
