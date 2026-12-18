"""Извлечение групповых расписаний из PDF в проверочный CSV.

Парсер использует координаты заголовков-групп и извлекает только предметные
строки в соответствующей колонке. Номер пары и аудитория не назначаются по
вертикальной близости: в этом формате сетка располагает эти поля отдельно.
Каждая строка содержит один candidate lesson для одной группы. Если в исходном
блоке явно перечислено несколько групп, строки получают общий lesson_group_key.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import unicodedata
from datetime import date
from pathlib import Path

import pymupdf

ALLOWED_GROUPS = {f"0907-{number}" for number in range(51, 57)}
GROUP_RE = re.compile(r"\b(0907-\d{2})\b")
DATE_RE = re.compile(r"на\s+(\d{1,2})[.]([01]?\d)[.]((?:20)?\d{2})", re.I)
DISC_RE = re.compile(r"\b(?:ОП|ОУД|ОГСЭ|ЕН|СГ|МДК|ПП|УП)\.\s*\d{1,2}(?:\.\d{1,2})?(?:\.\d{1,2})?\b", re.I)


def norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).replace("\u00a0", " ").split()).strip()


def get_date(text: str) -> date | None:
    match = DATE_RE.search(text)
    if not match:
        return None
    year = int(match.group(3))
    if year < 100:
        year += 2000
    try:
        return date(year, int(match.group(2)), int(match.group(1)))
    except ValueError:
        return None


def page_lines(page: pymupdf.Page) -> list[dict]:
    by_line = {}
    for word in page.get_text("words"):
        by_line.setdefault((word[5], word[6]), []).append(word)
    lines = []
    for words in by_line.values():
        words.sort(key=lambda word: word[0])
        lines.append({
            "x0": min(word[0] for word in words),
            "x1": max(word[2] for word in words),
            "y0": min(word[1] for word in words),
            "y1": max(word[3] for word in words),
            "text": norm(" ".join(word[4] for word in words)),
        })
    return sorted(lines, key=lambda line: (line["y0"], line["x0"]))


def group_panels(lines: list[dict], page_height: float) -> list[dict]:
    headers = []
    for line in lines:
        if re.search(r"Группа\s*:", line["text"], re.I):
            headers.append((line["x0"], line["y0"], line["y1"]))
    headers.sort(key=lambda item: item[1])
    panels = []
    for index, (_x, header_y, header_y1) in enumerate(headers):
        next_y = headers[index + 1][1] if index + 1 < len(headers) else page_height
        # В каждой секции есть строка аудиторий, затем строки предметов.
        section = [line for line in lines if header_y1 <= line["y0"] < next_y]
        group_words = []
        for line in section:
            for match in GROUP_RE.finditer(line["text"]):
                value = match.group(1)
                if value in ALLOWED_GROUPS:
                    group_words.append((line["x0"], line["x1"], line["y0"], value, line["text"]))
        if not group_words:
            continue
        group_words.sort(key=lambda item: item[0])
        # В отдельных версиях PDF группа указывается один раз над сеткой.
        # Если несколько целевых кодов есть в секции, они образуют панельные колонки.
        for group_index, item in enumerate(group_words):
            x0, x1, y, group, source_line = item
            left = (group_words[group_index - 1][0] + x0) / 2 if group_index else max(100.0, x0 - 50.0)
            right = (x0 + group_words[group_index + 1][0]) / 2 if group_index + 1 < len(group_words) else min(575.0, x1 + 55.0)
            panels.append({
                "group": group,
                "left": left,
                "right": right,
                "top": next((line["y0"] for line in section if line["x0"] >= left and line["x0"] < right and DISC_RE.search(line["text"])), header_y1),
                "bottom": next_y,
                "header_y": header_y,
                "group_source": source_line,
            })
    return panels


def parse_page(path: Path, page_no: int, page: pymupdf.Page, content_hash: str, lesson_date: date | None):
    lines = page_lines(page)
    panels = group_panels(lines, page.rect.height)
    rows = []
    for panel_index, panel in enumerate(panels):
        candidates = [
            line for line in lines
            if panel["top"] - 1 <= line["y0"] < panel["bottom"]
            and panel["left"] <= line["x0"] < panel["right"]
            and DISC_RE.search(line["text"])
        ]
        for ordinal, line in enumerate(candidates, 1):
            # Одинаковый предмет/дата/пара из явного текста может связывать группы;
            # без точного совпадения ключи остаются отдельными для безопасной проверки.
            key_base = f"{content_hash}|{page_no}|{line['y0']:.1f}|{line['text']}"
            lesson_key = hashlib.sha256(key_base.encode("utf-8")).hexdigest()
            source_row_key = hashlib.sha256(
                f"{lesson_key}|{panel['group']}".encode("utf-8")
            ).hexdigest()
            rows.append({
                "source_file": str(path),
                "source_sheet": content_hash,
                "source_row": ordinal,
                "source_page": page_no,
                "source_x": f"{line['x0']:.2f}",
                "source_y": f"{line['y0']:.2f}",
                "lesson_date_raw": lesson_date.isoformat() if lesson_date else "",
                "pair_number_raw": "",
                "time_start_raw": "",
                "time_end_raw": "",
                "group_names_raw": panel["group"],
                "lesson_group_key": lesson_key,
                "subgroup_raw": "",
                "discipline_raw": line["text"],
                "teacher_raw": "",
                "room_raw": "",
                "source_text": panel["group_source"] + " | " + line["text"],
                "source_row_key": source_row_key,
            })
    return rows


def extract_pdf(path: Path):
    doc = pymupdf.open(path)
    whole_text = "\n".join(page.get_text() for page in doc)
    lesson_date = get_date(whole_text)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    rows = []
    errors = []
    if lesson_date is None:
        errors.append({
            "error_code": "BAD_DATE",
            "source_file": str(path),
            "source_sheet": "PDF",
            "source_page": 1,
            "source_value": "",
            "error_message": "Дата PDF не распознана",
        })
    for page_no, page in enumerate(doc, start=1):
        rows.extend(parse_page(path, page_no, page, digest, lesson_date))
    doc.close()
    return rows, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Экспорт расписаний по группам PDF в CSV")
    parser.add_argument("path", type=Path)
    parser.add_argument("--csv-out", required=True, type=Path)
    args = parser.parse_args()
    pdfs = [args.path] if args.path.is_file() else sorted(args.path.rglob("*.pdf"))
    pdfs = [path for path in pdfs if "груп" in path.stem.casefold()]

    seen_hashes = set()
    all_rows = []
    all_errors = []
    unique_pdfs = []
    for path in pdfs:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest not in seen_hashes:
            seen_hashes.add(digest)
            unique_pdfs.append(path)
    for path in unique_pdfs:
        rows, errors = extract_pdf(path)
        all_rows.extend(rows)
        all_errors.extend(errors)

    args.csv_out.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "source_file", "source_sheet", "source_row", "source_page", "source_x", "source_y",
        "lesson_date_raw", "pair_number_raw", "time_start_raw", "time_end_raw",
        "group_names_raw", "lesson_group_key", "subgroup_raw", "discipline_raw",
        "teacher_raw", "room_raw", "source_text", "source_row_key",
    ]
    with args.csv_out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)
    errors_path = args.csv_out.with_name(args.csv_out.stem + "_errors.csv")
    with errors_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "error_code", "source_file", "source_sheet", "source_page", "source_value", "error_message"
        ])
        writer.writeheader()
        writer.writerows(all_errors)
    print(f"Обработано PDF: {len(unique_pdfs)}; строк-кандидатов: {len(all_rows)}; ошибок даты: {len(all_errors)}")
    print(f"CSV: {args.csv_out}; ошибки: {errors_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
