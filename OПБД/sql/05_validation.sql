-- Контроль качества данных после загрузок
USE ktk_journal;

-- Текущие оценки вне диапазона 2–5 (ожидается 0 строк)
SELECT current_grade_id, student_id, lesson_id, grade
FROM current_grade
WHERE grade IS NOT NULL AND grade NOT BETWEEN 2 AND 5;

-- Итоговые результаты, несовместимые с формой аттестации (ожидается 0 строк)
SELECT fr.final_result_id, af.form_name, fr.result_grade, fr.result_pass
FROM final_result AS fr
JOIN discipline AS d ON d.discipline_id = fr.discipline_id
JOIN assessment_form AS af ON af.assessment_form_id = d.assessment_form_id
WHERE (af.has_grade = 1 AND (fr.result_grade IS NULL OR fr.result_grade NOT BETWEEN 2 AND 5 OR fr.result_pass IS NOT NULL))
   OR (af.has_pass = 1 AND (fr.result_pass IS NULL OR fr.result_pass NOT IN (0, 1) OR fr.result_grade IS NOT NULL))
   OR (af.has_grade = 0 AND af.has_pass = 0);

-- Оценки, где студент не состоит в группе занятия (ожидается 0 строк)
SELECT cg.current_grade_id,
       CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name) AS student_name,
       l.lesson_id, l.lesson_date
FROM current_grade AS cg
JOIN student AS s ON s.student_id = cg.student_id
JOIN lesson AS l ON l.lesson_id = cg.lesson_id
WHERE NOT EXISTS (
    SELECT 1
    FROM lesson_group AS lg
    WHERE lg.lesson_id = l.lesson_id
      AND lg.student_group_id = s.student_group_id
);

-- Нарушения правила «одна числовая оценка в день» (ожидается 0 строк;
-- унаследованные конфликты из объединённых журналов требуют ручного разбора)
SELECT l1.lesson_date, s.last_name, s.first_name, COUNT(*) AS grades_per_day
FROM current_grade AS cg
JOIN lesson AS l1 ON l1.lesson_id = cg.lesson_id
JOIN student AS s ON s.student_id = cg.student_id
WHERE cg.grade IS NOT NULL
GROUP BY cg.student_id, l1.lesson_date, s.last_name, s.first_name
HAVING COUNT(*) > 1
ORDER BY l1.lesson_date, s.last_name;

-- Даты занятий за границами соответствующего семестра (ожидается 0 строк)
SELECT l.lesson_id, l.lesson_date, s.starts_on, s.ends_on
FROM lesson AS l
JOIN semester AS s ON s.semester_id = l.semester_id
WHERE l.lesson_date NOT BETWEEN s.starts_on AND s.ends_on;

-- Контроль состава шести целевых групп
SELECT sg.group_name, COUNT(s.student_id) AS student_count
FROM student_group AS sg
LEFT JOIN student AS s ON s.student_group_id = sg.student_group_id
WHERE sg.group_name IN ('0907-51', '0907-52', '0907-53', '0907-54', '0907-55', '0907-56')
GROUP BY sg.group_name
ORDER BY sg.group_name;

-- Ошибки staging, которые требуют ручного исправления/сопоставления
SELECT error_code, COUNT(*) AS error_count
FROM import_error
GROUP BY error_code
ORDER BY error_code;

-- Оценки, отсутствующие в guard-таблице (ожидается 0 строк)
SELECT cg.current_grade_id, cg.student_id, l.lesson_date
FROM current_grade AS cg
JOIN lesson AS l ON l.lesson_id = cg.lesson_id
LEFT JOIN current_grade_day_guard AS g
  ON g.current_grade_id = cg.current_grade_id
 AND g.student_id = cg.student_id
 AND g.grade_date = l.lesson_date
WHERE cg.grade IS NOT NULL
  AND g.current_grade_id IS NULL;

-- Лишние guard-записи без соответствующей числовой оценки (ожидается 0 строк)
SELECT g.current_grade_id, g.student_id, g.grade_date
FROM current_grade_day_guard AS g
LEFT JOIN current_grade AS cg
  ON cg.current_grade_id = g.current_grade_id
 AND cg.student_id = g.student_id
 AND cg.grade IS NOT NULL
WHERE cg.current_grade_id IS NULL;

-- Заполненность расписания после сопоставления с PDF (часть занятий остаётся NULL:
-- в журналах нет пары/аудитории, а расписание для одного занятия может давать разные значения)
SELECT COUNT(*) AS lessons,
       SUM(teacher_id IS NOT NULL) AS with_teacher,
       SUM(room_id IS NOT NULL) AS with_room,
       SUM(pair_number IS NOT NULL) AS with_pair,
       SUM(time_start IS NOT NULL AND time_end IS NOT NULL) AS with_time
FROM lesson;

-- Справочники корпусов и аудиторий
SELECT b.building_name, COUNT(r.room_id) AS room_count
FROM building AS b
LEFT JOIN room AS r ON r.building_id = b.building_id
GROUP BY b.building_id, b.building_name
ORDER BY b.building_name;

-- Занятия с аудиторией по корпусам
SELECT b.building_name, r.room_name, r.kind, COUNT(*) AS lesson_count
FROM lesson AS l
JOIN room AS r ON r.room_id = l.room_id
JOIN building AS b ON b.building_id = r.building_id
GROUP BY b.building_name, r.room_name, r.kind
ORDER BY b.building_name, r.room_name;

-- ===== Контроль полного расписания, групп, дисциплин и преподавателей =====

-- Группы из расписания, отсутствующие в справочнике student_group (ожидается 0 строк)
SELECT DISTINCT TRIM(jt.group_name) AS missing_group
FROM stg_schedule AS stg
JOIN JSON_TABLE(
    CONCAT('["', REPLACE(TRIM(stg.group_names_raw), ',', '","'), '"]'),
    '$[*]' COLUMNS (group_name VARCHAR(100) PATH '$')
) AS jt
LEFT JOIN student_group AS sg ON sg.group_name = TRIM(jt.group_name)
WHERE TRIM(jt.group_name) <> '' AND sg.student_group_id IS NULL
ORDER BY missing_group;

-- Группы без занятий в расписании за семестр (информационно; у части групп
-- в PDF нет строк с датой)
SELECT sg.group_name, COUNT(l.lesson_id) AS lesson_count
FROM student_group AS sg
LEFT JOIN lesson_group AS lg ON lg.student_group_id = sg.student_group_id
LEFT JOIN lesson AS l ON l.lesson_id = lg.lesson_id
    AND l.lesson_date BETWEEN '2026-09-01' AND '2026-12-31'
GROUP BY sg.student_group_id, sg.group_name
HAVING COUNT(l.lesson_id) = 0
ORDER BY sg.group_name;

-- Покрытие групп расписанием за семестр
SELECT
    (SELECT COUNT(*) FROM student_group) AS groups_total,
    COUNT(DISTINCT lg.student_group_id) AS groups_with_lessons,
    (SELECT COUNT(*) FROM student_group) - COUNT(DISTINCT lg.student_group_id) AS groups_without_lessons
FROM lesson_group AS lg
JOIN lesson AS l ON l.lesson_id = lg.lesson_id
WHERE l.lesson_date BETWEEN '2026-09-01' AND '2026-12-31';

-- Занятия без преподавателя, аудитории, номера пары или времени (информационно:
-- часть строк расписания не содержит этих полей)
SELECT l.lesson_id, l.lesson_date, d.discipline_code, d.discipline_name,
       GROUP_CONCAT(sg.group_name ORDER BY sg.group_name) AS group_names,
       l.pair_number, l.time_start, l.time_end, l.teacher_id, l.room_id
FROM lesson AS l
JOIN discipline AS d ON d.discipline_id = l.discipline_id
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
WHERE l.teacher_id IS NULL OR l.room_id IS NULL
   OR l.pair_number IS NULL OR l.time_start IS NULL OR l.time_end IS NULL
GROUP BY l.lesson_id, l.lesson_date, d.discipline_code, d.discipline_name,
         l.pair_number, l.time_start, l.time_end, l.teacher_id, l.room_id
ORDER BY l.lesson_date, l.pair_number, d.discipline_code;

-- Занятия без групп (сироты; ожидается 0 строк)
SELECT l.lesson_id, l.lesson_date, l.discipline_id
FROM lesson AS l
LEFT JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
WHERE lg.lesson_id IS NULL;

-- Связи lesson_group с несуществующим занятием или группой (ожидается 0 строк)
SELECT lg.lesson_id, lg.student_group_id
FROM lesson_group AS lg
LEFT JOIN lesson AS l ON l.lesson_id = lg.lesson_id
LEFT JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
WHERE l.lesson_id IS NULL OR sg.student_group_id IS NULL;

-- Возможные дубли сессий: одна дата, дисциплина, пара, преподаватель,
-- аудитория, время и одинаковый набор групп (ожидается 0 строк)
SELECT lesson_date, discipline_id, pair_number, teacher_id, room_id, time_start, time_end,
       group_ids, COUNT(*) AS duplicate_count
FROM (
    SELECT l.lesson_id, l.lesson_date, l.discipline_id, l.pair_number, l.teacher_id,
           l.room_id, l.time_start, l.time_end,
           (SELECT GROUP_CONCAT(lg.student_group_id ORDER BY lg.student_group_id)
              FROM lesson_group AS lg WHERE lg.lesson_id = l.lesson_id) AS group_ids
    FROM lesson AS l
) AS x
GROUP BY lesson_date, discipline_id, pair_number, teacher_id, room_id, time_start, time_end, group_ids
HAVING COUNT(*) > 1;

-- Студенты в группах без специальности (учебный план отсутствует — информационно)
SELECT sg.group_name, COUNT(s.student_id) AS student_count
FROM student_group AS sg
JOIN student AS s ON s.student_group_id = sg.student_group_id
WHERE sg.specialty_id IS NULL
GROUP BY sg.group_name
ORDER BY sg.group_name;

-- Дисциплины без формы аттестации (информационно; итоговый результат по ним запрещён)
SELECT d.specialty_id, sp.specialty_code, d.discipline_code, d.discipline_name
FROM discipline AS d
LEFT JOIN specialty AS sp ON sp.specialty_id = d.specialty_id
WHERE d.assessment_form_id IS NULL
ORDER BY sp.specialty_code, d.discipline_code;

-- Дисциплины, использованные в занятиях, но отсутствующие в справочнике (ожидается 0)
SELECT DISTINCT l.discipline_id
FROM lesson AS l
LEFT JOIN discipline AS d ON d.discipline_id = l.discipline_id
WHERE d.discipline_id IS NULL;

-- Занятия с дисциплиной без формы аттестации (информационно)
SELECT COUNT(*) AS lessons_without_assessment_form
FROM lesson AS l
JOIN discipline AS d ON d.discipline_id = l.discipline_id
WHERE d.assessment_form_id IS NULL;

-- Занятия с датой вне границ семестра (ожидается 0 строк)
SELECT l.lesson_id, l.lesson_date, sem.starts_on, sem.ends_on
FROM lesson AS l
JOIN semester AS sem ON sem.semester_id = l.semester_id
WHERE l.lesson_date NOT BETWEEN sem.starts_on AND sem.ends_on;

-- Преподаватели без стажа (NULL — в источнике не указан; информационно)
SELECT t.teacher_id, t.full_name
FROM teacher AS t
WHERE t.total_experience_months IS NULL OR t.teaching_experience_months IS NULL
ORDER BY t.full_name;

-- Сводка по расписанию
SELECT
    (SELECT COUNT(*) FROM lesson) AS lessons_total,
    (SELECT COUNT(DISTINCT lesson_id) FROM current_grade) AS lessons_with_grades,
    (SELECT COUNT(*) FROM lesson_group) AS lesson_group_links,
    (SELECT COUNT(DISTINCT student_group_id) FROM lesson_group) AS groups_covered,
    (SELECT COUNT(*) FROM teacher) AS teachers,
    (SELECT COUNT(*) FROM discipline) AS disciplines,
    (SELECT COUNT(*) FROM building) AS buildings,
    (SELECT COUNT(*) FROM room) AS rooms;
