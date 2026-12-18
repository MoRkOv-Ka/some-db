"""Переносит журналы из stg_journal в lesson, lesson_group и current_grade.

Источник занятий — сами журналы: уникальные комбинации
группа + дисциплина + дата. Номер пары, время, преподаватель и аудитория
в журналах отсутствуют, поэтому остаются NULL до запуска
import/promote_schedule_full.py, который сопоставляет занятия журнала с
расписанием.

Порядок запуска: sql/10_reference.sql, sql/11_migrate_journal_lessons.sql,
import/promote_students.py, затем этот скрипт, затем
import/promote_schedule_full.py. Скрипт идемпотентен.

Запуск:
    python import/promote_journal.py
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections import defaultdict

import pymysql

# Названия дисциплин в stg_journal -> код дисциплины
DISCIPLINE_BY_RAW = {
    "Операционные системы и среды": "ОП.01",
    "Архитектура аппаратных средств": "ОП.02",
    "ОП.04 Алгоритмизация": "ОП.04",
    "Основы проектирования баз данных": "ОП.08",
}
ACADEMIC_YEAR = "2026/2027"
SEMESTER_NUMBER = 1


def key_part(value: str | None) -> str:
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
    i = j = diff = 0
    while i < len(left) and j < len(right):
        if left[i] == right[j]:
            i += 1
            j += 1
            continue
        diff += 1
        if diff > 1:
            return False
        if len(left) == len(right):
            i += 1
        j += 1
    return True


def main() -> int:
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
            cursor.execute(
                """SELECT s.semester_id
                   FROM semester s
                   JOIN academic_year y USING (academic_year_id)
                   WHERE y.year_name = %s AND s.semester_number = %s""",
                (ACADEMIC_YEAR, SEMESTER_NUMBER),
            )
            row = cursor.fetchone()
            if not row:
                raise SystemExit("Не найден семестр 1 2026/2027. Выполните sql/02_seed.sql")
            semester_id = row[0]

            # Дисциплины разрешаются по специальности группы: одинаковые коды
            # у разных специальностей — разные дисциплины.
            cursor.execute("SELECT discipline_id, specialty_id, discipline_code FROM discipline")
            disciplines = {
                (specialty_id, code): discipline_id
                for discipline_id, specialty_id, code in cursor.fetchall()
            }
            cursor.execute("SELECT group_name, student_group_id, specialty_id FROM student_group")
            groups = {
                name: (group_id, specialty_id)
                for name, group_id, specialty_id in cursor.fetchall()
            }

            cursor.execute(
                """SELECT s.student_id, s.student_group_id, s.last_name, s.first_name
                   FROM student s"""
            )
            students_by_group: dict[int, list[tuple[int, str, str]]] = defaultdict(list)
            for student_id, group_id, last, first in cursor.fetchall():
                students_by_group[group_id].append(
                    (student_id, key_part(last), key_part(first)[:1])
                )

            def find_student(group_name: str, last_raw: str, first_raw: str) -> int | None:
                group = groups.get(group_name)
                if group is None:
                    return None
                group_id = group[0]
                surname = key_part(last_raw)
                initial = key_part(first_raw)[:1]
                exact = [sid for sid, s, i in students_by_group[group_id] if s == surname and i == initial]
                if exact:
                    return exact[0]
                fuzzy = [
                    sid for sid, s, i in students_by_group[group_id]
                    if i == initial and len(surname) >= 4 and within_one_edit(surname, s)
                ]
                return fuzzy[0] if len(fuzzy) == 1 else None

            cursor.execute(
                """SELECT stg_journal_id, source_file, source_sheet, source_row,
                          group_name_raw, discipline_raw, student_name_raw,
                          last_name_raw, first_name_raw, lesson_date_raw,
                          raw_mark, grade_candidate, attendance_candidate
                   FROM stg_journal
                   ORDER BY stg_journal_id"""
            )
            journal_rows = cursor.fetchall()

            def resolve_discipline(group_name: str, discipline_raw: str) -> int | None:
                code = DISCIPLINE_BY_RAW.get(discipline_raw)
                group = groups.get(group_name)
                if not code or group is None:
                    return None
                return disciplines.get((group[1], code))

            # 1. Занятия по уникальным (группа, дисциплина, дата)
            lesson_cache: dict[tuple[int, int, str], int] = {}
            lesson_created = 0
            for row in journal_rows:
                (_, _, _, _, group_name, discipline_raw, _, _, _, lesson_date,
                 _, grade, attendance) = row
                if not lesson_date or (grade is None and attendance is None):
                    continue
                discipline_id = resolve_discipline(group_name, discipline_raw)
                if discipline_id is None:
                    continue
                key = (semester_id, discipline_id, lesson_date)
                if key not in lesson_cache:
                    # У lesson больше нет уникального ключа (в один день может
                    # быть несколько пар), поэтому ищем занятие явно. Если по
                    # этому дню уже есть занятие с оценками (повторный запуск
                    # после promote_schedule_full.py), берём именно его.
                    cursor.execute(
                        """SELECT l.lesson_id FROM lesson AS l
                           WHERE l.semester_id = %s AND l.discipline_id = %s
                             AND l.lesson_date = %s
                           ORDER BY EXISTS (SELECT 1 FROM current_grade AS cg
                                            WHERE cg.lesson_id = l.lesson_id) DESC,
                                    (l.pair_number IS NOT NULL), l.lesson_id
                           LIMIT 1""",
                        key,
                    )
                    existing = cursor.fetchone()
                    if existing:
                        lesson_id = existing[0]
                    else:
                        cursor.execute(
                            """INSERT INTO lesson (semester_id, discipline_id, lesson_date)
                               VALUES (%s, %s, %s)""",
                            key,
                        )
                        lesson_id = cursor.lastrowid
                        lesson_created += 1
                    lesson_cache[key] = lesson_id
                lesson_id = lesson_cache[key]
                cursor.execute(
                    """INSERT IGNORE INTO lesson_group (lesson_id, student_group_id)
                       VALUES (%s, %s)""",
                    (lesson_id, groups[group_name][0]),
                )

            # 2. Оценки и посещаемость
            grades_upserted = 0
            unmatched: dict[tuple[str, str, str], list] = {}
            skipped_discipline = 0
            for row in journal_rows:
                (stg_id, source_file, source_sheet, source_row, group_name, discipline_raw,
                 student_name_raw, last_raw, first_raw, lesson_date,
                 raw_mark, grade, attendance) = row
                if not lesson_date or (grade is None and attendance is None):
                    continue
                discipline_id = resolve_discipline(group_name, discipline_raw)
                if discipline_id is None:
                    skipped_discipline += 1
                    continue
                key = (semester_id, discipline_id, lesson_date)
                lesson_id = lesson_cache.get(key)
                if lesson_id is None:
                    continue
                student_id = find_student(group_name, last_raw, first_raw)
                if student_id is None:
                    unmatched.setdefault(
                        (group_name, discipline_raw, student_name_raw or ""),
                        [source_file, source_sheet, source_row],
                    )
                    continue
                # BEFORE INSERT триггер запрещает вторую оценку за дату, поэтому
                # для уже загруженной строки сначала ищем её и обновляем, а не
                # полагаемся на ON DUPLICATE KEY (он всё равно вызывает триггер).
                cursor.execute(
                    """SELECT current_grade_id, grade, attendance_status, raw_mark
                       FROM current_grade
                       WHERE student_id = %s AND lesson_id = %s""",
                    (student_id, lesson_id),
                )
                existing_grade = cursor.fetchone()
                if existing_grade and tuple(existing_grade[1:]) == (grade, attendance, raw_mark):
                    # Без изменений не трогаем строку: UPDATE-триггер запрещает
                    # менять оценку в день, где у студента уже есть другая пара.
                    pass
                elif existing_grade:
                    cursor.execute(
                        """UPDATE current_grade
                           SET grade = %s, attendance_status = %s, raw_mark = %s
                           WHERE current_grade_id = %s""",
                        (grade, attendance, raw_mark, existing_grade[0]),
                    )
                else:
                    cursor.execute(
                        """INSERT INTO current_grade
                           (student_id, lesson_id, grade, attendance_status, raw_mark)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (student_id, lesson_id, grade, attendance, raw_mark),
                    )
                grades_upserted += 1

            for (group_name, discipline_raw, student_name), location in unmatched.items():
                source_file, source_sheet, source_row = location
                value = f"{group_name}: {student_name}"
                cursor.execute(
                    """SELECT 1 FROM import_error
                       WHERE error_code = 'UNKNOWN_STUDENT' AND source_value = %s
                         AND error_message = %s LIMIT 1""",
                    (value, discipline_raw),
                )
                if not cursor.fetchone():
                    cursor.execute(
                        """INSERT INTO import_error
                           (error_code, source_file, source_sheet, source_row,
                            source_value, error_message)
                           VALUES ('UNKNOWN_STUDENT', %s, %s, %s, %s, %s)""",
                        (source_file, source_sheet, source_row, value,
                         f"{discipline_raw}: студент не сопоставлен со справочником"),
                    )

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Занятий создано: {lesson_created}; найдено существующих: {len(lesson_cache) - lesson_created}")
    print(f"Строк current_grade загружено/обновлено: {grades_upserted}")
    print(f"Пропущено строк с неизвестной дисциплиной/группой: {skipped_discipline}")
    print(f"Несопоставленных студентов (уникальных): {len(unmatched)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
