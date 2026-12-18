"""Сверяет списки ФИО из четырёх XLSX-книг по группам.

Скрипт ничего не пишет в MySQL. Он:
- отбрасывает заголовки и итоговые строки дашборда;
- игнорирует повторные блоки одной таблицы на листе (с теми же студентами);
- объединяет варианты написания одной фамилии/имени с опечатками;
- выбирает каноническое ФИО из самого полного источника;
- помечает записи, встретившиеся только в одном источнике, и конфликты.

Результат: data/csv/student_reconciliation.csv.

Запуск:
    python import/reconcile_students.py
"""
from __future__ import annotations

import csv
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
INPUTS = [
    (ROOT / "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx", "op02"),
    (ROOT / "ОПБД/Оценки/операционные системы и среды.xlsx", "os"),
    (ROOT / "ОПБД/Оценки/ОП.08 ОПБД.xlsx", "op08"),
    (ROOT / "ОПБД/Оценки/оап.xlsx", "op04"),
]
ALLOWED = {f"0907-{n}" for n in range(51, 57)}
NON_STUDENT_PREFIXES = (
    "студентов", "средний", "посещаемость", "осталось", "посостоянию",
    "правила", "видзанят", "лекции", "практика", "всего", "изних",
    "итоговая", "часы", "тема", "дата", "преподаватель",
)


def clean(value: object) -> str:
    text = unicodedata.normalize("NFC", str(value or "")).replace("\u00a0", " ").replace("\u200b", "")
    return " ".join(text.split()).strip(" .;,")


def key_part(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).casefold().replace("ё", "е")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-zа-я0-9]+", "", text)


def within_one_edit(left: str, right: str) -> bool:
    if left == right:
        return True
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) > len(right):
        left, right = right, left
    i = j = 0
    diff = 0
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


def similar_first_name(left: str, right: str) -> bool:
    """Имена из копий расходятся («Данислам»/«Денис»), поэтому сверяем инициал."""
    return bool(left) and bool(right) and left[0] == right[0]


def looks_like_person(value: str) -> bool:
    text = clean(value)
    if not text:
        return False
    compact = re.sub(r"[^a-zа-яё]", "", text.casefold())
    if compact.startswith(NON_STUDENT_PREFIXES):
        return False
    if any(ch.isdigit() for ch in text):
        return False
    parts = text.split()
    return 2 <= len(parts) <= 4 and all(p[0].isupper() for p in parts)


def is_numeric(value: object) -> bool:
    return bool(re.fullmatch(r"\d+(?:\.0+)?", clean(value)))


def parse_rows(path: Path, kind: str):
    wb = load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        group = ws.title.strip()
        if kind == "op04" and group in {str(n) for n in range(51, 57)}:
            group = f"0907-{group}"
        if group not in ALLOWED:
            continue
        seen_identities: list[tuple[str, str]] = []
        for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            full_name = ""
            if kind == "op08":
                if len(row) < 3 or not is_numeric(row[0]):
                    continue
                last_name, first_name = clean(row[1]), clean(row[2])
                candidate = " ".join((last_name, first_name))
                if looks_like_person(candidate):
                    full_name = candidate
            elif kind in {"op02", "os"}:
                candidates = []
                for index in (0, 1):
                    if index < len(row):
                        candidate = clean(row[index])
                        if looks_like_person(candidate):
                            candidates.append(candidate)
                if candidates:
                    full_name = max(candidates, key=len)
            elif kind == "op04":
                if len(row) >= 2 and is_numeric(row[0]):
                    candidate = clean(row[1])
                    if looks_like_person(candidate):
                        full_name = candidate
            if not full_name:
                continue
            parts = full_name.split()
            surname_key = key_part(parts[0])
            first_key = key_part(parts[1])
            identity = (surname_key, first_key)
            # Повторный блок той же таблицы: те же люди, иногда с опечатками.
            if any(within_one_edit(surname_key, s) and similar_first_name(first_key, f)
                   for s, f in seen_identities):
                continue
            seen_identities.append(identity)
            out.append({
                "group": group,
                "full_name_raw": full_name,
                "source_kind": kind,
                "source_sheet": ws.title,
                "source_row": row_no,
            })
    wb.close()
    return out


def cluster_records(records):
    """Объединяет записи одной группы, считая их одним человеком при близком ФИО."""
    by_group: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_group[record["group"]].append(record)

    clusters: list[list[dict]] = []
    for group, items in by_group.items():
        group_clusters: list[dict] = []  # {"surname": key, "first": key, "items": [...]}
        for item in items:
            parts = item["full_name_raw"].split()
            surname_key, first_key = key_part(parts[0]), key_part(parts[1])
            matches = [
                cluster for cluster in group_clusters
                if within_one_edit(surname_key, cluster["surname"])
                and similar_first_name(first_key, cluster["first"])
            ]
            if matches:
                # Если подошло несколько кластеров, сливаем их в первый.
                primary = matches[0]
                for extra in matches[1:]:
                    primary["items"].extend(extra["items"])
                    group_clusters.remove(extra)
                primary["items"].append(item)
            else:
                group_clusters.append({"surname": surname_key, "first": first_key, "items": [item]})
        clusters.extend((group, cluster["items"]) for cluster in group_clusters)
    return clusters


def canonical_name(items: list[dict]) -> tuple[str, str, str, str]:
    """Выбирает самое полное написание: ФИО из журнала важнее сокращённого."""
    scores: dict[str, float] = defaultdict(float)
    for item in items:
        variant = item["full_name_raw"]
        score = 1.0
        if len(variant.split()) >= 3:
            score += 2.0
        if item["source_kind"] in {"op02", "os", "op08"}:
            score += 1.0
        scores[variant] += score
    canonical = max(scores, key=lambda v: (scores[v], len(v), v))
    parts = canonical.split()
    last = parts[0]
    first = parts[1] if len(parts) > 1 else ""
    middle = " ".join(parts[2:]) if len(parts) > 2 else ""
    return canonical, last, first, middle


def main() -> int:
    records = []
    for path, kind in INPUTS:
        if not path.exists():
            print(f"Не найден источник: {path}")
            continue
        records.extend(parse_rows(path, kind))

    clusters = cluster_records(records)
    rows = []
    statuses = defaultdict(int)
    for group, items in clusters:
        canonical, last, first, middle = canonical_name(items)
        kinds = sorted({item["source_kind"] for item in items})
        variants = sorted({item["full_name_raw"] for item in items})
        source_rows = sorted({
            f"{item['source_kind']}:{item['source_sheet']}:{item['source_row']}"
            for item in items
        })
        status = "MATCHED_ACROSS_SOURCES" if len(kinds) > 1 else "ONE_SOURCE_ONLY"
        if len(variants) > 1:
            status += ";NAME_VARIANTS_REVIEW"
        rows.append({
            "group_name": group,
            "last_name_norm": key_part(last),
            "first_name_norm": key_part(first),
            "canonical_full_name": canonical,
            "canonical_last_name": last,
            "canonical_first_name": first,
            "canonical_middle_name": middle,
            "source_count": len(kinds),
            "source_kinds": ",".join(kinds),
            "source_rows": " | ".join(source_rows),
            "raw_name_variants": " | ".join(variants),
            "reconciliation_status": status,
        })
        statuses[status.split(";")[0]] += 1
        statuses["variants"] += len(variants) > 1

    rows.sort(key=lambda r: (r["group_name"], r["canonical_last_name"], r["canonical_first_name"]))

    out_path = ROOT / "data/csv/student_reconciliation.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "group_name", "last_name_norm", "first_name_norm",
        "canonical_full_name", "canonical_last_name", "canonical_first_name",
        "canonical_middle_name", "source_count", "source_kinds", "source_rows",
        "raw_name_variants", "reconciliation_status",
    ]
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    per_group = defaultdict(int)
    for row in rows:
        per_group[row["group_name"]] += 1
    print(f"Строк в источниках: {len(records)}; уникальных студентов: {len(rows)}")
    print(f"Подтверждены несколькими источниками: {statuses['MATCHED_ACROSS_SOURCES']}; "
          f"только один источник: {statuses['ONE_SOURCE_ONLY']}; "
          f"с вариантами написания: {statuses['variants']}")
    print("По группам:", dict(sorted(per_group.items())))
    print(f"CSV: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
