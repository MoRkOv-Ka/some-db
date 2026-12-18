"""Загрузка преподавателей и стажа из текстового списка «Преподы.txt».

Формат строки: «Фамилия Имя Отчество [Общий трудовой стаж: N л. M мес. c ДД/ММ/ГГГГ,
Педагогический стаж: N л. M мес. c ДД/ММ/ГГГГ]». Стаж переводится в месяцы и
хранится в teacher.total_experience_months / teaching_experience_months;
если стаж в источнике не указан, поле остаётся NULL.

Сокращённые ФИО из расписания («Кашапов Р.Б.») сопоставляются с полными ФИО
по фамилии и инициалам (с учётом ё/е). Если в списке нет подходящего
преподавателя, строка расписания создаётся как есть, со стажем NULL.
Уже существующие в БД учителя с сокращёнными ФИО обновляются до полных.

Запуск: python import/import_teachers.py "ОПБД/Преподы/Преподы.txt"
"""
from __future__ import annotations

import argparse
import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

STATS_SPLIT_RE = re.compile(r"\s+(?:Общий трудовой стаж|Педагогический стаж)", re.I)
EXPERIENCE_RE = re.compile(
    r"(Общий трудовой стаж|Педагогический стаж)\s*:\s*"
    r"(?:(\d+)\s*л\.)?\s*(?:(\d+)\s*мес\.)?",
    re.I,
)


def fold(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").casefold().replace("ё", "е")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.split())


def full_name_norm(value: str) -> str:
    return fold(value)


def abbr_key(value: str) -> tuple[str, str]:
    """(фамилия, инициалы) в нижнем регистре без точек и пробелов.

    Инициалы полного ФИО собираются по первым буквам имени и отчества;
    сокращённая запись «А.Е.» разбивается по точкам на отдельные инициалы.
    """
    raw_parts = value.split()
    if not raw_parts:
        return "", ""

    def letters(part: str) -> str:
        return re.sub(r"[^а-яa-z\-]", "", fold(part))

    surname = letters(raw_parts[0])
    tail = " ".join(raw_parts[1:]).replace(".", ". ")
    initials = "".join(
        letters(token)[:1] for token in tail.split() if letters(token)
    )
    return surname, initials


def parse_experience(line: str) -> tuple[int | None, int | None]:
    total = teaching = None
    for label, years, months in EXPERIENCE_RE.findall(line):
        value = int(years or 0) * 12 + int(months or 0)
        if label.casefold().startswith("общий"):
            total = value
        else:
            teaching = value
    return total, teaching


def parse_teachers(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    teachers = []
    for raw_line in text.splitlines():
        line = " ".join(raw_line.replace("\u00a0", " ").split())
        if not line:
            continue
        name = STATS_SPLIT_RE.split(line, maxsplit=1)[0].strip()
        total, teaching = parse_experience(line)
        teachers.append({
            "full_name": name,
            "total": total,
            "teaching": teaching,
        })
    return teachers


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка преподавателей и стажа")
    parser.add_argument("teachers_txt", type=Path, help="TXT со списком преподавателей")
    parser.add_argument("--dry-run", action="store_true", help="Только показать результат")
    args = parser.parse_args()

    txt_teachers = parse_teachers(args.teachers_txt)
    if not txt_teachers:
        parser.error("В файле не найдено ни одного преподавателя")

    # Индекс сокращённых ФИО по списку из TXT: (фамилия, инициалы) -> запись
    by_abbr: dict[tuple[str, str], dict] = {}
    by_surname: dict[str, list[dict]] = defaultdict(list)
    for teacher in txt_teachers:
        key = abbr_key(teacher["full_name"])
        if key in by_abbr:
            print(f"! Повтор в списке преподавателей: {teacher['full_name']}")
            continue
        by_abbr[key] = teacher
        by_surname[key[0]].append(teacher)

    def resolve(raw_name: str) -> dict | None:
        surname, initials = abbr_key(raw_name)
        if (surname, initials) in by_abbr:
            return by_abbr[(surname, initials)]
        if len(initials) < 2:
            candidates = [
                item for item in by_surname.get(surname, [])
                if item is not None and abbr_key(item["full_name"])[1].startswith(initials)
            ]
            if len(candidates) == 1:
                return candidates[0]
        return None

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
        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
            cursor.execute(
                "SELECT teacher_id, full_name, full_name_norm FROM teacher ORDER BY teacher_id"
            )
            existing = cursor.fetchall()
            existing_by_abbr: dict[tuple[str, str], dict] = {}
            existing_by_key: dict[tuple[str, str], dict] = {}
            for row in existing:
                noun, initials = abbr_key(row["full_name"])
                existing_by_abbr.setdefault((noun, initials), row)
                existing_by_key[(noun, initials)] = row

            info_by_abbr: dict[tuple[str, str], dict] = {}
            updated = inserted = 0
            for teacher in txt_teachers:
                key = abbr_key(teacher["full_name"])
                info_by_abbr[key] = teacher
                row = existing_by_abbr.get(key) or existing_by_key.get(key)
                if row is not None:
                    if not args.dry_run:
                        cursor.execute(
                            """UPDATE teacher
                               SET full_name = %s,
                                   full_name_norm = %s,
                                   total_experience_months = %s,
                                   teaching_experience_months = %s
                               WHERE teacher_id = %s""",
                            (teacher["full_name"], full_name_norm(teacher["full_name"]),
                             teacher["total"], teacher["teaching"], row["teacher_id"]),
                        )
                    updated += 1
                else:
                    if not args.dry_run:
                        cursor.execute(
                            """INSERT INTO teacher
                                   (full_name, full_name_norm,
                                    total_experience_months, teaching_experience_months)
                               VALUES (%s, %s, %s, %s)""",
                            (teacher["full_name"], full_name_norm(teacher["full_name"]),
                             teacher["total"], teacher["teaching"]),
                        )
                    inserted += 1

            # Сокращённые ФИО из расписания, отсутствующие в списке.
            cursor.execute(
                """SELECT teacher_raw, COUNT(*) AS n
                   FROM stg_schedule
                   WHERE teacher_raw IS NOT NULL AND teacher_raw <> ''
                   GROUP BY teacher_raw ORDER BY teacher_raw"""
            )
            raw_rows = cursor.fetchall()
            schedule_unknown: list[tuple[str, int]] = []
            schedule_matched = 0
            for row in raw_rows:
                raw_name = " ".join((row["teacher_raw"] or "").split())
                if resolve(raw_name) is not None:
                    schedule_matched += 1
                    continue
                key = abbr_key(raw_name)
                if key in info_by_abbr or key in existing_by_abbr:
                    schedule_matched += 1
                    continue
                schedule_unknown.append((raw_name, row["n"]))
                info_by_abbr[key] = {"full_name": raw_name, "total": None, "teaching": None}
                if not args.dry_run:
                    cursor.execute(
                        """INSERT INTO teacher (full_name, full_name_norm)
                           VALUES (%s, %s)
                           ON DUPLICATE KEY UPDATE teacher_id = teacher_id""",
                        (raw_name, full_name_norm(raw_name)),
                    )

            if not args.dry_run:
                connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Преподавателей в TXT: {len(txt_teachers)}; "
          f"обновлено существующих: {updated}; добавлено из TXT: {inserted}")
    print(f"Сокращённых ФИО в расписании: {len(raw_rows)}; "
          f"сопоставлено с TXT: {schedule_matched}; без стажа (нет в TXT): {len(schedule_unknown)}")
    for raw_name, count in schedule_unknown:
        print(f"    {raw_name} (строк расписания: {count})")
    with_stats = sum(1 for t in txt_teachers if t["total"] is not None or t["teaching"] is not None)
    print(f"С указанным стажем: {with_stats}; без стажа: {len(txt_teachers) - with_stats}")
    if args.dry_run:
        print("Режим --dry-run: изменения в БД не записаны.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
