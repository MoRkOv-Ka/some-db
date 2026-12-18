-- Структурированное расписание всех групп за выбранный семестр.
-- MySQL 8.0+. Выполнить после загрузки данных в ktk_journal.
USE ktk_journal;

SET @academic_year_name = '2026/2027';
SET @semester_number = 1;

-- Необязательные границы дат. NULL означает весь семестр.
SET @date_from = NULL; -- например, '2026-09-01'
SET @date_to   = NULL; -- например, '2026-09-30'

SELECT
    ay.year_name AS academic_year,
    sem.semester_number,
    l.lesson_date,
    l.pair_number,
    l.time_start,
    l.time_end,
    d.discipline_code,
    d.discipline_name,
    t.full_name AS teacher_name,
    b.building_name,
    r.room_name,
    r.kind AS room_kind,
    GROUP_CONCAT(
        DISTINCT CASE
            WHEN lg.subgroup IS NULL OR lg.subgroup = ''
                THEN sg.group_name
            ELSE CONCAT(sg.group_name, ' (', lg.subgroup, ')')
        END
        ORDER BY sg.group_name SEPARATOR ', '
    ) AS groups_list
FROM lesson AS l
JOIN semester AS sem ON sem.semester_id = l.semester_id
JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
LEFT JOIN teacher AS t ON t.teacher_id = l.teacher_id
LEFT JOIN room AS r ON r.room_id = l.room_id
LEFT JOIN building AS b ON b.building_id = r.building_id
WHERE ay.year_name = @academic_year_name
  AND sem.semester_number = @semester_number
  AND (@date_from IS NULL OR l.lesson_date >= @date_from)
  AND (@date_to IS NULL OR l.lesson_date <= @date_to)
GROUP BY
    ay.year_name, sem.semester_number,
    l.lesson_id, l.lesson_date, l.pair_number, l.time_start, l.time_end,
    d.discipline_code, d.discipline_name, t.full_name,
    b.building_name, r.room_name, r.kind
ORDER BY l.lesson_date, l.pair_number, l.time_start, d.discipline_code;
