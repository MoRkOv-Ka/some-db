"""Переносит полное расписание из stg_schedule в lesson / lesson_group.

Что делает скрипт:
- создаёт все группы из расписания (specialty_id по префиксу группы; для групп
  без учебного плана — 0911, 1512, 1826 — specialty_id = NULL);
- разрешает дисциплину по (специальность группы, нормализованный код) из
  справочника, загруженного из учебных планов; для кодов, которых нет в плане
  специальности, создаёт дисциплину с наименованием из расписания и
  assessment_form_id = NULL;
- сопоставляет преподавателей и аудитории;
- дедуплицирует строки расписания, повторяющиеся в разных копиях PDF;
- сохраняет уже существующие занятия журнала с оценками: подходящее занятие
  расписания дополняет его парой/временем/преподавателем/аудиторией и
  группами, а не создаёт дубль; остальные пары того же дня становятся
  отдельными занятиями. Занятия без оценок создаются заново;
- строки без даты (177 шт.) пропускает: lesson_date в БД обязателен.

Скрипт идемпотентен: повторный запуск не создаёт дублей занятий.
Запуск: python import/promote_schedule_full.py
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections import defaultdict
from datetime import date as date_cls

import pymysql

# Префикс группы -> код специальности. Группы 0911, 1512, 1826 в планах
# отсутствуют и остаются без специальности.
GROUP_PREFIX_SPECIALTY = {
    "0907": "09.02.07",
    "1210": "12.02.10",
    "1506": "15.02.06",
    "1516": "15.02.16",
    "1517": "15.02.17",
    "1807": "18.02.07",
    "1811": "18.02.11",
    "1812": "18.02.12",
    "1911": "19.02.11",
    "1912": "19.02.12",
    "4315": "43.02.15",
    "4316": "43.02.16",
    "4603": "46.01.03",
}

LETTER_BUILDING = {
    "А": "А-ул.К.Маркса, 68",
    "Б": "Б-ул.К.Маркса, 72",
    "В": "В-ул.К.Маркса, 72",
    "О": "О-ул.К.Маркса, 72",
    "Д": "Д-ул.Сибирский тракт, 12",
    "Е": "Е-ул.Сибирский тракт, 12",
    "Л": "Л-ул.Сибирский тракт, 12",
    "М": "М-ул.Сибирский тракт, 12",
    "И": "И-ул.Сибирский тракт, 41",
    "К": "К-ул.Толстого, 8/31",
    "Г": "Г-ул.Попова, 10",
    "Т": "Т-ул.Толстого, 6 корпус 1",
    "У": "У-ул.Университетская, 6 / ул.Островского, 39",
}

GROUP_RE = re.compile(r"^\d{4}-\d{2}[А-Яа-яA-Za-z]?$")
DISCIPLINE_RE = re.compile(r"^\s*([А-ЯЁA-Z]+)\s*\.?\s*((?:\d{1,2})(?:\s*\.\s*\d{1,2})*)\s*")
NEXT_CODE_RE = re.compile(r"[А-ЯЁ]{2,5}\.\s*\d{1,2}")


def fold(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").casefold().replace("ё", "е")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.split())


def abbr_key(value: str) -> tuple[str, str]:
    raw_parts = value.split()
    if not raw_parts:
        return "", ""

    def letters(part: str) -> str:
        return re.sub(r"[^а-яa-z\-]", "", fold(part))

    surname = letters(raw_parts[0])
    tail = " ".join(raw_parts[1:]).replace(".", ". ")
    initials = "".join(letters(token)[:1] for token in tail.split() if letters(token))
    return surname, initials


def normalize_code(raw: str) -> str:
    match = DISCIPLINE_RE.match(raw or "")
    if not match:
        return ""
    numbers = ".".join(f"{int(part):02d}" for part in re.findall(r"\d+", match.group(2)))
    return f"{match.group(1)}.{numbers}"


def split_discipline(raw: str) -> tuple[str | None, str]:
    """Возвращает (нормализованный код, наименование без кода)."""
    text = " ".join((raw or "").replace("\u00a0", " ").split())
    match = DISCIPLINE_RE.match(text)
    if not match:
        return None, text
    code = normalize_code(text)
    rest = text[match.end():]
    glued = NEXT_CODE_RE.search(rest)
    if glued:
        rest = rest[:glued.start()]
    name = rest.strip(" -–—,.;:")
    return code, name


def map_room(raw: str | None) -> tuple[str, str, str] | None:
    """(корпус, аудитория, вид) по значению из расписания."""
    if not raw or not raw.strip():
        return None
    value = raw.strip()
    low = value.casefold().replace(" ", "")
    if "moodle" in low or low in (".дист", "дист", "дистант"):
        return ("Дистант (Moodle)", "Moodle", "remote")
    if low.startswith("з-") or low.startswith("з "):
        return ("З-Зорге", value[2:].strip(), "classroom")
    if "акт" in low and "зал" in low:
        return ("Деловая 15", "Акт.зал", "classroom")
    if "спорт" in low:
        digits = re.findall(r"\d+", value)
        return ("Деловая 15", "Спортзал " + (digits[0] if digits else "2"), "gym")
    if value in ("2", "3", "4"):
        return ("Деловая 15", "Спортзал " + value, "gym")
    match = re.match(r"^([А-ЯЁ])-(\d+[А-Яа-яA-Za-z]?)$", value)
    if match and match.group(1) in LETTER_BUILDING:
        return (LETTER_BUILDING[match.group(1)], match.group(2), "classroom")
    if re.fullmatch(r"\d{1,4}[А-Яа-яA-Za-z]?", value):
        return ("Деловая 15", value, "classroom")
    return None


def parse_time(raw: str | None) -> str | None:
    value = (raw or "").strip()
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", value)
    if not match:
        return None
    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)
    if not (0 <= hours < 24 and 0 <= minutes < 60 and 0 <= seconds < 60):
        return None
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def parse_pair(raw: str | None) -> int | None:
    value = (raw or "").strip()
    if value.isdigit() and 1 <= int(value) <= 7:
        return int(value)
    return None


def nonempty(value) -> bool:
    return value is not None and str(value).strip() != ""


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
    reports: list[str] = []
    try:
        with connection.cursor(pymysql.cursors.DictCursor) as cur:
            # --- Семестры -------------------------------------------------
            cur.execute("SELECT semester_id, starts_on, ends_on FROM semester ORDER BY semester_id")
            semesters = cur.fetchall()
            if not semesters:
                raise SystemExit("В БД нет семестров. Выполните sql/02_seed.sql")

            def semester_for(day: date_cls) -> int | None:
                for sem in semesters:
                    if sem["starts_on"] <= day <= sem["ends_on"]:
                        return sem["semester_id"]
                return None

            # --- Справочники ---------------------------------------------
            cur.execute("SELECT specialty_id, specialty_code FROM specialty")
            specialty_by_code = {row["specialty_code"]: row["specialty_id"] for row in cur.fetchall()}
            for prefix, code in GROUP_PREFIX_SPECIALTY.items():
                if code not in specialty_by_code:
                    reports.append(f"! нет специальности {code} для групп {prefix}*")

            cur.execute(
                """SELECT t.teacher_id, t.full_name, t.full_name_norm
                   FROM teacher AS t ORDER BY t.teacher_id"""
            )
            teachers = cur.fetchall()
            teacher_by_abbr: dict[tuple[str, str], list[int]] = defaultdict(list)
            teacher_by_surname: dict[str, list[tuple[str, int]]] = defaultdict(list)
            for teacher in teachers:
                key = abbr_key(teacher["full_name"])
                teacher_by_abbr[key].append(teacher["teacher_id"])
                teacher_by_surname[key[0]].append((key[1], teacher["teacher_id"]))

            def resolve_teacher(raw_name: str) -> int | None:
                key = abbr_key(raw_name)
                exact = teacher_by_abbr.get(key, [])
                if len(exact) == 1:
                    return exact[0]
                if len(key[1]) < 2:
                    candidates = [
                        teacher_id
                        for initials, teacher_id in teacher_by_surname.get(key[0], [])
                        if initials.startswith(key[1])
                    ]
                    if len(candidates) == 1:
                        return candidates[0]
                return None

            cur.execute(
                """SELECT r.room_id, b.building_name, r.room_name
                   FROM room AS r JOIN building AS b USING (building_id)"""
            )
            room_by_key = {
                (row["building_name"], row["room_name"]): row["room_id"] for row in cur.fetchall()
            }
            building_ids: dict[str, int] = {}

            def ensure_room(building_name: str, room_name: str, kind: str) -> int:
                key = (building_name, room_name)
                if key in room_by_key:
                    return room_by_key[key]
                building_id = building_ids.get(building_name)
                if building_id is None:
                    cur.execute(
                        "SELECT building_id FROM building WHERE building_name = %s", (building_name,)
                    )
                    row = cur.fetchone()
                    if row:
                        building_id = row["building_id"]
                    else:
                        cur.execute(
                            "INSERT INTO building (building_name) VALUES (%s)", (building_name,)
                        )
                        building_id = cur.lastrowid
                    building_ids[building_name] = building_id
                cur.execute(
                    """INSERT INTO room (building_id, room_name, kind)
                       VALUES (%s, %s, %s)
                       ON DUPLICATE KEY UPDATE room_id = LAST_INSERT_ID(room_id)""",
                    (building_id, room_name, kind),
                )
                room_id = cur.lastrowid
                room_by_key[key] = room_id
                reports.append(f"Добавлена аудитория: {building_name} / {room_name} ({kind})")
                return room_id

            cur.execute("SELECT student_group_id, specialty_id, group_name FROM student_group")
            group_rows = {row["group_name"]: row for row in cur.fetchall()}

            cur.execute(
                """SELECT discipline_id, specialty_id, discipline_code, discipline_name
                   FROM discipline ORDER BY discipline_id"""
            )
            discipline_by_key: dict[tuple[int | None, str], int] = {}
            names_by_code: dict[str, list[str]] = defaultdict(list)
            for row in cur.fetchall():
                discipline_by_key.setdefault(
                    (row["specialty_id"], row["discipline_code"]), row["discipline_id"]
                )
                if row["discipline_name"] and row["discipline_name"] != row["discipline_code"]:
                    names_by_code[row["discipline_code"]].append(row["discipline_name"])

            # --- Группы --------------------------------------------------
            cur.execute("SELECT * FROM stg_schedule")
            staged = cur.fetchall()
            groups_created = 0
            bad_group_names: set[str] = set()
            all_groups: set[str] = set()
            for row in staged:
                for part in (row["group_names_raw"] or "").split(","):
                    name = " ".join(part.split())
                    if not name:
                        continue
                    if not GROUP_RE.match(name):
                        bad_group_names.add(name)
                        continue
                    all_groups.add(name)

            for name in sorted(all_groups):
                specialty_id = specialty_by_code.get(GROUP_PREFIX_SPECIALTY.get(name[:4], ""))
                if name in group_rows:
                    if group_rows[name]["specialty_id"] is None and specialty_id is not None:
                        cur.execute(
                            "UPDATE student_group SET specialty_id = %s WHERE student_group_id = %s",
                            (specialty_id, group_rows[name]["student_group_id"]),
                        )
                        group_rows[name]["specialty_id"] = specialty_id
                    continue
                cur.execute(
                    "INSERT INTO student_group (specialty_id, group_name) VALUES (%s, %s)",
                    (specialty_id, name),
                )
                group_rows[name] = {
                    "student_group_id": cur.lastrowid,
                    "specialty_id": specialty_id,
                    "group_name": name,
                }
                groups_created += 1

            # --- Разбор расписания --------------------------------------
            earliest_by_semester: dict[int, date_cls] = {}
            sessions_by_key: dict[tuple, list[dict]] = defaultdict(list)
            skipped_undated = 0
            bad_dates: list[str] = []
            for row in staged:
                day_text = (row["lesson_date_raw"] or "").strip()
                if not day_text:
                    skipped_undated += 1
                    continue
                try:
                    day = date_cls.fromisoformat(day_text)
                except ValueError:
                    bad_dates.append(day_text)
                    continue
                code, name_fragment = split_discipline(row["discipline_raw"])
                groups = tuple(sorted({
                    " ".join(part.split())
                    for part in (row["group_names_raw"] or "").split(",")
                    if part.strip()
                }))
                if not code or not groups:
                    continue
                row_info = dict(row)
                row_info["day"] = day
                row_info["code"] = code
                row_info["name_fragment"] = name_fragment
                row_info["groups"] = groups
                key = (day, groups, code, parse_pair(row["pair_number_raw"]))
                sessions_by_key[key].append(row_info)
                if day not in earliest_by_semester:
                    earliest_by_semester[day] = day

            # Выбор представителя для одинаковых строк из разных копий PDF.
            def fill_score(row: dict) -> int:
                return sum(
                    1 for field in ("teacher_raw", "room_raw", "time_start_raw", "time_end_raw")
                    if nonempty(row.get(field))
                )

            sessions: list[dict] = []
            duplicates_merged = 0
            ambiguous_keys = 0
            for key, candidates in sessions_by_key.items():
                duplicates_merged += len(candidates) - 1
                candidates_sorted = sorted(
                    candidates,
                    key=lambda r: (
                        -fill_score(r),
                        str(r.get("source_file") or ""),
                        r.get("source_page") or 0,
                        float(r["source_y"]) if r.get("source_y") is not None else 0.0,
                        r["stg_schedule_id"],
                    ),
                )
                chosen = dict(candidates_sorted[0])
                # Дополняем пустые поля, только если остальные копии единогласны.
                for field in ("teacher_raw", "room_raw", "time_start_raw", "time_end_raw"):
                    if nonempty(chosen.get(field)):
                        continue
                    values = {
                        " ".join(str(r[field]).split())
                        for r in candidates_sorted[1:] if nonempty(r.get(field))
                    }
                    if len(values) == 1:
                        chosen[field] = next(iter(values))
                distinct = {
                    (
                        " ".join((r.get("teacher_raw") or "").split()),
                        (r.get("room_raw") or "").strip(),
                        (r.get("time_start_raw") or "").strip(),
                        (r.get("time_end_raw") or "").strip(),
                    )
                    for r in candidates_sorted
                }
                chosen["ambiguous"] = len(distinct) > 1
                if chosen["ambiguous"]:
                    ambiguous_keys += 1
                sessions.append(chosen)

            # --- Наименования-заглушки для кодов вне плана ----------------
            # Ключ (specialty_id или None, код) -> самое длинное наблюдённое
            # наименование из расписания.
            fallback_names: dict[tuple[int | None, str], str] = {}
            for row in staged:
                code, fragment = split_discipline(row["discipline_raw"])
                if not code or not fragment:
                    continue
                for part in (row["group_names_raw"] or "").split(","):
                    name = " ".join(part.split())
                    info = group_rows.get(name)
                    if info is None:
                        continue
                    fkey = (info["specialty_id"], code)
                    if len(fragment) > len(fallback_names.get(fkey, "")):
                        fallback_names[fkey] = fragment

            def resolve_discipline(groups: tuple[str, ...], code: str, name_fragment: str) -> tuple[int, int | None, bool]:
                """Возвращает (discipline_id, specialty_id, создана ли новая)."""
                group_specialties: list[int | None] = []
                for g in groups:
                    sp = group_rows[g]["specialty_id"]
                    if sp is not None and sp not in group_specialties:
                        group_specialties.append(sp)
                chosen_specialty: int | None = None
                # Предпочитаем специальность, в плане которой есть этот код.
                for sp in group_specialties:
                    if (sp, code) in discipline_by_key:
                        chosen_specialty = sp
                        break
                if chosen_specialty is None:
                    chosen_specialty = group_specialties[0] if group_specialties else None
                existing = discipline_by_key.get((chosen_specialty, code))
                if existing is not None:
                    return existing, chosen_specialty, False
                fallback = fallback_names.get((chosen_specialty, code)) or name_fragment or code
                # Дополняем обрезанное наименование из расписания по названию
                # из любого учебного плана с тем же кодом, если оно начинается
                # с того же фрагмента (например, «Элементы высшей» ->
                # «Элементы высшей математики»).
                folded = fold(fallback)
                if folded and folded != fold(code):
                    fuller = [
                        name for name in names_by_code.get(code, [])
                        if len(name) > len(fallback) and fold(name).startswith(folded)
                    ]
                    if fuller:
                        fallback = max(fuller, key=len)
                cur.execute(
                    """INSERT INTO discipline
                           (assessment_form_id, specialty_id, discipline_code, discipline_name)
                       VALUES (NULL, %s, %s, %s)""",
                    (chosen_specialty, code, fallback[:255]),
                )
                discipline_id = cur.lastrowid
                discipline_by_key[(chosen_specialty, code)] = discipline_id
                if fallback != code:
                    names_by_code[code].append(fallback)
                return discipline_id, chosen_specialty, True

            # --- Заполнение атрибутов занятия ------------------------------
            unresolved_teachers: set[str] = set()
            unknown_rooms: set[str] = set()
            multi_specialty_sessions = 0
            no_semester_dates: set[str] = set()
            disciplines_created = 0
            skipped_no_semester = 0
            for session in sessions:
                day: date_cls = session["day"]
                semester_id = semester_for(day)
                if semester_id is None:
                    no_semester_dates.add(day.isoformat())
                    skipped_no_semester += 1
                    continue
                session["semester_id"] = semester_id
                discipline_id, _sp, created = resolve_discipline(
                    session["groups"], session["code"], session["name_fragment"]
                )
                if created:
                    disciplines_created += 1
                session["discipline_id"] = discipline_id
                specialties = {
                    group_rows[g]["specialty_id"] for g in session["groups"]
                    if group_rows[g]["specialty_id"] is not None
                }
                if len(specialties) > 1:
                    multi_specialty_sessions += 1
                session["teacher_name"] = " ".join((session.get("teacher_raw") or "").split())
                session["teacher_id"] = (
                    resolve_teacher(session["teacher_name"]) if session["teacher_name"] else None
                )
                if session["teacher_name"] and session["teacher_id"] is None:
                    unresolved_teachers.add(session["teacher_name"])
                session["room_id"] = None
                room_raw = (session.get("room_raw") or "").strip()
                if room_raw:
                    mapped = map_room(room_raw)
                    if mapped is None:
                        unknown_rooms.add(room_raw)
                    else:
                        building_name, room_name, kind = mapped
                        session["room_id"] = ensure_room(building_name, room_name, kind)
                session["pair_number"] = parse_pair(session.get("pair_number_raw"))
                time_start = parse_time(session.get("time_start_raw"))
                time_end = parse_time(session.get("time_end_raw"))
                if time_start and time_end and time_start >= time_end:
                    time_start = time_end = None
                session["time_start"] = time_start
                session["time_end"] = time_end
            sessions = [s for s in sessions if "semester_id" in s]

            # Детерминированный порядок занятий.
            sessions.sort(key=lambda s: (
                s["day"], s["code"],
                s["pair_number"] is None, s["pair_number"] or 0,
                s["teacher_id"] or 0, s["room_id"] or 0,
                s["groups"], s["stg_schedule_id"],
            ))

            # --- Существующие занятия и их сопоставление -------------------
            cur.execute(
                """SELECT l.lesson_id, l.semester_id, l.discipline_id, l.lesson_date,
                          l.pair_number, l.time_start, l.time_end, l.teacher_id,
                          l.room_id, d.discipline_code
                   FROM lesson AS l JOIN discipline AS d USING (discipline_id)"""
            )
            existing_lessons: dict[int, dict] = {}
            for row in cur.fetchall():
                row["day"] = row["lesson_date"]
                row["time_start"] = str(row["time_start"]) if row["time_start"] is not None else None
                row["time_end"] = str(row["time_end"]) if row["time_end"] is not None else None
                row["groups"] = set()
                existing_lessons[row["lesson_id"]] = row
            cur.execute(
                """SELECT lg.lesson_id, sg.group_name
                   FROM lesson_group AS lg JOIN student_group AS sg USING (student_group_id)"""
            )
            for row in cur.fetchall():
                if row["lesson_id"] in existing_lessons:
                    existing_lessons[row["lesson_id"]]["groups"].add(row["group_name"])

            index_by_day_code: dict[tuple, list[int]] = defaultdict(list)
            for index, session in enumerate(sessions):
                index_by_day_code[(session["day"], session["code"])].append(index)

            available = set(range(len(sessions)))
            matched_session_to_lesson: dict[int, int] = {}

            def same_time(left, right) -> bool:
                return (left or None) == (right or None)

            # Проход 1: точные совпадения (созданные ранее занятия).
            for lesson in existing_lessons.values():
                candidates = [
                    si for si in index_by_day_code.get((lesson["day"], lesson["discipline_code"]), [])
                    if si in available
                ]
                for si in candidates:
                    session = sessions[si]
                    if (
                        set(session["groups"]) == lesson["groups"]
                        and session["pair_number"] == lesson["pair_number"]
                        and same_time(session["time_start"], lesson["time_start"])
                        and same_time(session["time_end"], lesson["time_end"])
                        and session["teacher_id"] == lesson["teacher_id"]
                        and session["room_id"] == lesson["room_id"]
                    ):
                        available.discard(si)
                        matched_session_to_lesson[si] = lesson["lesson_id"]
                        break

            # Проход 2: занятия журнала без пары/атрибутов.
            remaining_lessons = sorted(
                (
                    lesson for lesson in existing_lessons.values()
                    if lesson["lesson_id"] not in set(matched_session_to_lesson.values())
                ),
                key=lambda lesson: (
                    lesson["pair_number"] is None, lesson["pair_number"] or 0, lesson["lesson_id"]
                ),
            )
            journal_matched = 0
            journal_only = 0
            for lesson in remaining_lessons:
                candidate_sessions = [
                    si for si in index_by_day_code.get((lesson["day"], lesson["discipline_code"]), [])
                    if si in available
                ]
                best_si = None
                best_score = None
                for si in candidate_sessions:
                    session = sessions[si]
                    overlap = len(lesson["groups"] & set(session["groups"]))
                    if overlap == 0:
                        continue
                    score = (
                        overlap,
                        1 if session["pair_number"] == lesson["pair_number"] and lesson["pair_number"] is not None else 0,
                        1 if session["teacher_id"] is not None and session["teacher_id"] == lesson["teacher_id"] else 0,
                        1 if session["room_id"] is not None and session["room_id"] == lesson["room_id"] else 0,
                    )
                    if best_score is None or score > best_score:
                        best_score = score
                        best_si = si
                if best_si is None:
                    journal_only += 1
                    continue
                available.discard(best_si)
                matched_session_to_lesson[best_si] = lesson["lesson_id"]
                journal_matched += 1

            # --- Обогащение существующих и создание новых занятий ----------
            enriched = 0
            groups_added = 0
            new_lessons = 0
            for si, lesson_id in sorted(matched_session_to_lesson.items(), key=lambda item: item[1]):
                session = sessions[si]
                lesson = existing_lessons[lesson_id]
                new_pair = lesson["pair_number"] if lesson["pair_number"] is not None else session["pair_number"]
                new_start = lesson["time_start"] or session["time_start"]
                new_end = lesson["time_end"] or session["time_end"]
                new_teacher = lesson["teacher_id"] or session["teacher_id"]
                new_room = lesson["room_id"] or session["room_id"]
                changed = (
                    new_pair != lesson["pair_number"]
                    or new_start != lesson["time_start"]
                    or new_end != lesson["time_end"]
                    or new_teacher != lesson["teacher_id"]
                    or new_room != lesson["room_id"]
                )
                if changed:
                    cur.execute(
                        """UPDATE lesson
                           SET pair_number = %s, time_start = %s, time_end = %s,
                               teacher_id = %s, room_id = %s
                           WHERE lesson_id = %s""",
                        (new_pair, new_start, new_end, new_teacher, new_room, lesson_id),
                    )
                    enriched += 1
                for group_name in session["groups"]:
                    if group_name in lesson["groups"]:
                        continue
                    cur.execute(
                        """INSERT IGNORE INTO lesson_group (lesson_id, student_group_id)
                           VALUES (%s, %s)""",
                        (lesson_id, group_rows[group_name]["student_group_id"]),
                    )
                    groups_added += cur.rowcount
                    lesson["groups"].add(group_name)

            for si in sorted(available):
                session = sessions[si]
                cur.execute(
                    """INSERT INTO lesson
                           (semester_id, discipline_id, teacher_id, room_id,
                            lesson_date, pair_number, time_start, time_end)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        session["semester_id"], session["discipline_id"],
                        session["teacher_id"], session["room_id"],
                        session["day"], session["pair_number"],
                        session["time_start"], session["time_end"],
                    ),
                )
                lesson_id = cur.lastrowid
                new_lessons += 1
                for group_name in session["groups"]:
                    cur.execute(
                        """INSERT IGNORE INTO lesson_group (lesson_id, student_group_id)
                           VALUES (%s, %s)""",
                        (lesson_id, group_rows[group_name]["student_group_id"]),
                    )

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Групп в расписании: {len(all_groups)}; создано новых: {groups_created}")
    print(f"Строк расписания: {len(staged)}; без даты (пропущено): {skipped_undated}; "
          f"вне семестров (пропущено): {skipped_no_semester}")
    if bad_dates:
        print(f"! Некорректные даты: {sorted(set(bad_dates))}")
    if bad_group_names:
        print(f"! Некорректные имена групп: {sorted(bad_group_names)}")
    if no_semester_dates:
        print(f"! Даты вне семестров: {sorted(no_semester_dates)}")
    print(f"Уникальных занятий в расписании: {len(sessions)}; "
          f"дублей из копий PDF объединено: {duplicates_merged}; "
          f"неоднозначных (разные атрибуты): {ambiguous_keys}")
    print(f"Дисциплин создано по расписанию (вне планов): {disciplines_created}")
    print(f"Занятий сопоставлено с занятиями журнала: {journal_matched} "
          f"(обогащено: {enriched}, добавлено связей групп: {groups_added}); "
          f"занятий журнала без пары в расписании: {journal_only}")
    print(f"Создано новых занятий: {new_lessons}")
    print(f"Занятий с несколькими специальностями в группах: {multi_specialty_sessions}")
    if unresolved_teachers:
        print(f"! Не сопоставлены преподаватели ({len(unresolved_teachers)}): "
              f"{sorted(unresolved_teachers)}")
    if unknown_rooms:
        print(f"! Не распознаны аудитории ({len(unknown_rooms)}): {sorted(unknown_rooms)}")
    for line in reports:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
