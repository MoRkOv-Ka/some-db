"""Загрузка специальностей и дисциплин из учебных планов (PDF) в справочники.

Из каждого учебного плана извлекаются:
- код и наименование специальности (титульный лист);
- строки дисциплин/МДК/практик: код, наименование, форма промежуточной аттестации
  (экзамен / дифференцированный зачёт / зачёт) по столбцам «Формы промежуточной
  аттестации».

Если для одной специальности есть несколько вариантов плана (9/11 классов,
разные профили), дисциплины объединяются по коду. При расхождении наименования
берётся вариант из первого по алфавиту файла; форма выбирается по приоритету
экзамен > дифференцированный зачёт > зачёт. Расхождения печатаются в отчёт.

Зависимости: pymupdf, pymysql. Параметры БД: KTK_DB_HOST/PORT/USER/PASSWORD/NAME.
Запуск: python import/import_curriculum.py "ОПБД/Ucheb_plan_2025_KTK"
"""
from __future__ import annotations

import argparse
import os
import re
import statistics
from collections import defaultdict
from pathlib import Path

import pymupdf

CODE_RE = re.compile(r"^(?:ОУД|ПОО|ОГСЭ|СГ|ЕН|ОП|МДК|УП|ПП)(?:\.\d{1,2})+(?:\.ЭК)?$")

FORM_NAMES = {
    "exam": "Экзамен",
    "diff": "Дифференцированный зачёт",
    "pass": "Зачёт",
}
FORM_PRIORITY = ("exam", "diff", "pass")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def normalize_code(raw: str) -> str:
    """Приводит код дисциплины к двузначным частям: «МДК.1» → «МДК.01»,
    «СГ.1» → «СГ.01», «МДК. 02.3» → «МДК.02.03». Коды без цифр не меняются."""
    match = re.match(r"^\s*([А-ЯЁA-Z]+)\s*\.?\s*((?:\d{1,2})(?:\s*\.\s*\d{1,2})*)", raw)
    if not match:
        return _clean(raw)
    numbers = ".".join(f"{int(part):02d}" for part in re.findall(r"\d+", match.group(2)))
    suffix = ".ЭК" if re.search(r"\.ЭК\s*$", raw) else ""
    return f"{match.group(1)}.{numbers}{suffix}"


def _row_intervals(page, exam_x: float, code_left: float) -> list[tuple[float, float]]:
    """Границы строк таблицы по горизонтальным линейкам PDF.

    Учебные планы свёрстаны таблицами, поэтому строки надёжнее определять по
    тонким горизонтальным линейкам в области столбцов «код/наименование»,
    чем по расстоянию до кода: многострочное наименование может начинаться
    выше кода, который выровнен по центру ячейки. Границы ищем только среди
    линеек, начинающихся левее столбца кодов: в некоторых планах (18.01.28)
    каждая ячейка обведена отдельной рамкой, и без этого условия строки
    дробятся.
    """
    ys: list[float] = []
    for item in page.get_drawings():
        for drawing in item["items"]:
            if drawing[0] != "re":
                continue
            rect = drawing[1]
            if (
                rect.height <= 1.5
                and rect.width >= 30
                and rect.x0 <= code_left + 5
                and rect.x1 >= exam_x - 15
            ):
                ys.append((rect.y0 + rect.y1) / 2)
    ys.sort()
    merged: list[float] = []
    for value in ys:
        if merged and value - merged[-1] <= 1.6:
            continue
        merged.append(value)
    return list(zip(merged, merged[1:]))


def _interval_index(intervals: list[tuple[float, float]], y: float) -> int | None:
    for index, (top, bottom) in enumerate(intervals):
        if top - 0.5 <= y < bottom - 0.3:
            return index
    return None


def parse_plan(path: Path) -> tuple[str, str, dict[str, dict]]:
    """Возвращает (код специальности, название, {код дисциплины: {name, forms}})."""
    doc = pymupdf.open(path)
    lines = [line.strip() for line in doc[0].get_text().splitlines() if line.strip()]
    spec_code = spec_name = ""
    for index, line in enumerate(lines):
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{2}", line):
            spec_code = line
            spec_name = _clean(lines[index + 1]) if index + 1 < len(lines) else ""
            break
    if not spec_code:
        raise ValueError(f"Не найден код специальности на титульном листе: {path}")

    rows: dict[str, dict] = {}
    for page in doc:
        text = page.get_text()
        if "Формы промежуточной аттестации" not in text:
            continue
        words = page.get_text("words")
        cols: dict[str, float] = {}
        for word in words:
            token = word[4].strip()
            if word[1] < 140:
                if token == "Экзамены":
                    cols["exam"] = (word[0] + word[2]) / 2
                elif token == "Зачеты":
                    cols["pass"] = (word[0] + word[2]) / 2
                elif token.startswith("Диффер"):
                    cols["diff"] = (word[0] + word[2]) / 2
        if "exam" not in cols:
            continue
        exam_x = cols["exam"]
        code_words = []
        for word in words:
            if word[0] >= exam_x - 15:
                continue
            normalized = normalize_code(word[4].strip())
            if CODE_RE.match(normalized):
                code_words.append((normalized, word[1], word[2], word[0]))
        if not code_words:
            continue
        code_left = min(word[3] for word in code_words)
        intervals = _row_intervals(page, exam_x, code_left)
        if not intervals:
            continue
        code_x1 = statistics.median([word[2] for word in code_words])

        cells: dict[int, dict] = {}
        for normalized, y0, _x1, _x0 in code_words:
            index = _interval_index(intervals, y0)
            if index is None:
                continue
            cell = cells.setdefault(index, {"code": normalized, "names": [], "forms": set()})
            # В PDF встречаются дубли текстового слоя с тем же кодом.
            cell["code"] = min(cell["code"], normalized, key=len)

        for word in words:
            index = _interval_index(intervals, word[1])
            if index is None or index not in cells:
                continue
            token = word[4].strip()
            center_x = (word[0] + word[2]) / 2
            if token.isdigit() and len(token) <= 1:
                for column, column_x in cols.items():
                    if abs(center_x - column_x) <= 2.5:
                        cells[index]["forms"].add(column)
                        break
                continue
            if (
                word[0] >= code_x1 + 0.5
                and word[2] < exam_x - 0.5
                and not re.fullmatch(r"[*\d.,;:()\-]+", token)
            ):
                cells[index]["names"].append(word)

        for cell in cells.values():
            code = cell["code"]
            name_words = sorted(cell["names"], key=lambda w: (round(w[1] * 2) / 2, w[0]))
            name_lines: list[tuple[float, list]] = []
            for word in name_words:
                if name_lines and abs(name_lines[-1][0] - word[1]) < 1.6:
                    name_lines[-1][1].append(word)
                else:
                    name_lines.append((word[1], [word]))
            name = " ".join(
                " ".join(item[4].strip() for item in sorted(ws, key=lambda w: w[0]))
                for _, ws in sorted(name_lines, key=lambda line: line[0])
            )
            name = _clean(name)
            entry = rows.setdefault(code, {"name": "", "forms": set()})
            if len(name) > len(entry["name"]):
                entry["name"] = name
            entry["forms"] |= cell["forms"]
    doc.close()
    return spec_code, spec_name, rows


def collect_plans(plans_dir: Path) -> dict[str, dict]:
    """Объединяет все PDF-планы по коду специальности."""
    specialties: dict[str, dict] = {}
    for path in sorted(plans_dir.glob("*.pdf")):
        code, name, rows = parse_plan(path)
        entry = specialties.setdefault(code, {
            "name": name,
            "sources": [],
            "disciplines": {},
        })
        entry["sources"].append(path.name)
        if len(name) > len(entry["name"]):
            entry["name"] = name
        for discipline_code, data in rows.items():
            target = entry["disciplines"].setdefault(discipline_code, {
                "name": "",
                "forms": set(),
                "sources": [],
            })
            if data["name"] and len(data["name"]) > len(target["name"]):
                target["name"] = data["name"]
            target["forms"] |= data["forms"]
            target["sources"].append(path.name)
    return specialties


def choose_form(forms: set[str]) -> str | None:
    for key in FORM_PRIORITY:
        if key in forms:
            return FORM_NAMES[key]
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка учебных планов в справочники")
    parser.add_argument("plans_dir", type=Path, help="Каталог с PDF учебных планов")
    parser.add_argument("--dry-run", action="store_true", help="Только показать результат")
    args = parser.parse_args()

    plans = collect_plans(args.plans_dir)
    total_disciplines = 0
    for code, entry in sorted(plans.items()):
        total_disciplines += len(entry["disciplines"])
        print(f"{code} | {entry['name']} | дисциплин: {len(entry['disciplines'])} | файлов: {len(entry['sources'])}")
        for discipline_code, data in sorted(entry["disciplines"].items()):
            if not data["name"]:
                print(f"    ! {discipline_code}: пустое наименование")
            if len(data["forms"]) > 1:
                print(f"    ! {discipline_code}: несколько форм {sorted(data['forms'])} -> "
                      f"{choose_form(data['forms'])}")
    print(f"Итого специальностей: {len(plans)}; дисциплин: {total_disciplines}")
    if args.dry_run:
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
            # Формы аттестации
            cursor.executemany(
                """INSERT INTO assessment_form (form_name, has_grade, has_pass)
                   VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       has_grade = VALUES(has_grade),
                       has_pass = VALUES(has_pass)""",
                [("Экзамен", 1, 0), ("Дифференцированный зачёт", 1, 0), ("Зачёт", 0, 1)],
            )
            cursor.execute("SELECT form_name, assessment_form_id FROM assessment_form")
            form_ids = dict(cursor.fetchall())

            for code, entry in sorted(plans.items()):
                cursor.execute(
                    """INSERT INTO specialty (specialty_code, specialty_name)
                       VALUES (%s, %s)
                       ON DUPLICATE KEY UPDATE specialty_name = VALUES(specialty_name)""",
                    (code, entry["name"]),
                )
                cursor.execute(
                    "SELECT specialty_id FROM specialty WHERE specialty_code = %s", (code,)
                )
                specialty_id = cursor.fetchone()[0]
                for discipline_code, data in sorted(entry["disciplines"].items()):
                    if not data["name"]:
                        continue
                    form_name = choose_form(data["forms"])
                    form_id = form_ids.get(form_name) if form_name else None
                    cursor.execute(
                        """INSERT INTO discipline
                               (assessment_form_id, specialty_id, discipline_code, discipline_name)
                           VALUES (%s, %s, %s, %s)
                           ON DUPLICATE KEY UPDATE
                               assessment_form_id = VALUES(assessment_form_id),
                               discipline_name = VALUES(discipline_name)""",
                        (form_id, specialty_id, discipline_code, data["name"]),
                    )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print("Справочники специальностей и дисциплин обновлены.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
