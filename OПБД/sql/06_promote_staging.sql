-- Перенос из staging после ручной проверки исходных строк.
-- Выполняйте только после загрузки справочников и проверки данных в stg_*.
USE ktk_journal;

-- Дополнение студенческих записей полным ФИО из журналов.
-- Если найдена ровно одна запись по группе и фамилии, дополняем её;
-- если совпадений несколько, записываем ошибку и не объединяем студентов.
UPDATE student AS s
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
JOIN (
    SELECT j.group_name_raw, j.last_name_raw,
           MAX(j.first_name_raw) AS first_name_raw,
           MAX(j.middle_name_raw) AS middle_name_raw,
           COUNT(DISTINCT j.student_name_raw) AS distinct_names
    FROM stg_journal AS j
    WHERE j.last_name_raw IS NOT NULL
      AND j.first_name_raw IS NOT NULL
    GROUP BY j.group_name_raw, j.last_name_raw
) AS jn ON jn.group_name_raw = sg.group_name
       AND LOWER(s.last_name) = LOWER(jn.last_name_raw)
JOIN (
    SELECT student_group_id, LOWER(last_name) AS last_name_key, COUNT(*) AS student_count
    FROM student
    GROUP BY student_group_id, LOWER(last_name)
) AS sc ON sc.student_group_id = s.student_group_id
       AND sc.last_name_key = LOWER(s.last_name)
SET s.first_name = COALESCE(s.first_name, jn.first_name_raw),
    s.middle_name = COALESCE(s.middle_name, jn.middle_name_raw),
    s.name_norm = LOWER(TRIM(CONCAT_WS(' ', s.last_name,
                                       COALESCE(s.first_name, jn.first_name_raw),
                                       COALESCE(s.middle_name, jn.middle_name_raw))))
WHERE jn.distinct_names = 1
  AND sc.student_count = 1
  AND s.first_name IS NULL;

-- Фамилия из XLSX журнала должна однозначно соответствовать студенту группы.
INSERT INTO import_error
    (error_code, source_file, source_sheet, source_row, source_value, error_message)
SELECT DISTINCT
    'UNKNOWN_STUDENT', j.source_file, j.source_sheet, j.source_row,
    j.student_name_raw,
    'Не найден ровно один студент с такой фамилией в указанной группе'
FROM stg_journal AS j
JOIN student_group AS sg ON sg.group_name = j.group_name_raw
LEFT JOIN student AS s
  ON s.student_group_id = sg.student_group_id
 AND LOWER(s.last_name) = LOWER(j.last_name_raw)
WHERE j.last_name_raw IS NOT NULL
GROUP BY j.stg_journal_id, j.source_file, j.source_sheet, j.source_row, j.student_name_raw
HAVING COUNT(s.student_id) <> 1;

-- Проверка структуры stg_schedule после ручной коррекции CSV.
-- Сопоставление с lesson/lesson_group выполняйте только после заполнения
-- pair_number/time, discipline, teacher и room и проверки дат семестра.
SELECT stg_schedule_id, source_file, source_page, source_x, source_y,
       lesson_date_raw, pair_number_raw, group_names_raw, discipline_raw,
       teacher_raw, room_raw, source_text
FROM stg_schedule
ORDER BY lesson_date_raw, source_file, source_page, source_y, source_x;

-- Сырые отметки, требующие проверки до переноса в current_grade.
SELECT source_file, source_sheet, source_row, group_name_raw,
       student_name_raw, discipline_raw, lesson_date_raw, raw_mark,
       grade_candidate, attendance_candidate
FROM stg_journal
ORDER BY group_name_raw, discipline_raw, lesson_date_raw, student_name_raw;
