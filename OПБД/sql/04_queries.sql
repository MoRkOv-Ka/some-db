-- Рабочие запросы электронного журнала КТК
USE ktk_journal;

-- Параметры отчётов: задайте нужную группу, даты, дисциплину и семестр
SET @group_name = '0907-51';
SET @date_from = '2026-09-01';
SET @date_to = '2026-09-07';
SET @discipline_name = 'Архитектура аппаратных средств';
SET @semester_number = 1;
SET @academic_year_name = '2026/2027';
-- Для зачётки задайте @student_id после поиска студента ниже.
SET @student_id = NULL;
SET @last_name = '';
SET @group_name_full = '0907-51';
SET @teacher_name = 'Кашапов Руслан Булатович';
-- SELECT student_id, student_group_id, last_name, first_name, middle_name FROM student;

-- Расписание группы на выбранный день или диапазон дат
SELECT
    l.lesson_date,
    l.pair_number,
    l.time_start,
    l.time_end,
    lg.subgroup,
    d.discipline_code,
    d.discipline_name,
    t.full_name AS teacher_name,
    b.building_name,
    r.room_name,
    r.kind AS room_kind
FROM lesson AS l
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
LEFT JOIN teacher AS t ON t.teacher_id = l.teacher_id
LEFT JOIN room AS r ON r.room_id = l.room_id
LEFT JOIN building AS b ON b.building_id = r.building_id
WHERE sg.group_name = @group_name
  AND l.lesson_date BETWEEN @date_from AND @date_to
ORDER BY l.lesson_date, l.pair_number, l.time_start;

-- Журнал группы по дисциплине: отдельная строка на студента и дату
SELECT
    sg.group_name,
    d.discipline_code,
    d.discipline_name,
    CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name) AS full_name,
    l.lesson_date,
    l.pair_number,
    cg.grade,
    cg.attendance_status,
    cg.raw_mark
FROM current_grade AS cg
JOIN student AS s ON s.student_id = cg.student_id
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
JOIN lesson AS l ON l.lesson_id = cg.lesson_id
JOIN lesson_group AS lg
  ON lg.lesson_id = l.lesson_id
 AND lg.student_group_id = sg.student_group_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
WHERE sg.group_name = @group_name
  AND d.discipline_name = @discipline_name
ORDER BY s.last_name, s.first_name, s.middle_name, l.lesson_date, l.pair_number;

-- Найти идентификатор студента по группе и фамилии, чтобы задать @student_id
SELECT s.student_id, sg.group_name, s.last_name, s.first_name, s.middle_name
FROM student AS s
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
WHERE sg.group_name = @group_name
  AND s.last_name = @last_name;

-- Итоговая зачётка студента за выбранный семестр
SELECT
    sg.group_name,
    CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name) AS full_name,
    d.discipline_code,
    d.discipline_name,
    af.form_name AS assessment_form,
    fr.result_grade,
    CASE fr.result_pass
        WHEN 1 THEN 'зачёт'
        WHEN 0 THEN 'незачёт'
        ELSE NULL
    END AS result_pass_text
FROM final_result AS fr
JOIN student AS s ON s.student_id = fr.student_id
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
JOIN discipline AS d ON d.discipline_id = fr.discipline_id
JOIN assessment_form AS af ON af.assessment_form_id = d.assessment_form_id
JOIN semester AS sem ON sem.semester_id = fr.semester_id
JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
WHERE s.student_id = @student_id
  AND sem.semester_number = @semester_number
  AND ay.year_name = @academic_year_name
ORDER BY d.discipline_name;

-- Оценки, которые преподаватели должны внести по четырём дисциплинам в семестре
SELECT
    t.full_name AS teacher_name,
    sg.group_name,
    d.discipline_code,
    d.discipline_name,
    l.lesson_date,
    l.pair_number,
    CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name) AS student_name,
    cg.grade,
    cg.attendance_status,
    cg.raw_mark
FROM lesson AS l
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
JOIN teacher AS t ON t.teacher_id = l.teacher_id
JOIN semester AS sem ON sem.semester_id = l.semester_id
JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
LEFT JOIN student AS s ON s.student_group_id = sg.student_group_id
LEFT JOIN current_grade AS cg
  ON cg.lesson_id = l.lesson_id
 AND cg.student_id = s.student_id
WHERE ay.year_name = @academic_year_name
  AND sem.semester_number = @semester_number
  AND d.discipline_code IN ('ОП.08', 'ОП.01', 'ОП.02', 'ОП.04')
  AND sg.group_name IN ('0907-51', '0907-52', '0907-53', '0907-54', '0907-55', '0907-56')
ORDER BY d.discipline_code, t.full_name, sg.group_name, l.lesson_date, l.pair_number,
         s.last_name, s.first_name, s.middle_name;

-- Полное расписание всех групп за диапазон дат (без фильтра по группе)
SELECT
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
    GROUP_CONCAT(sg.group_name ORDER BY sg.group_name SEPARATOR ', ') AS group_names
FROM lesson AS l
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
LEFT JOIN teacher AS t ON t.teacher_id = l.teacher_id
LEFT JOIN room AS r ON r.room_id = l.room_id
LEFT JOIN building AS b ON b.building_id = r.building_id
WHERE l.lesson_date BETWEEN @date_from AND @date_to
GROUP BY l.lesson_id, l.lesson_date, l.pair_number, l.time_start, l.time_end,
         d.discipline_code, d.discipline_name, t.full_name, b.building_name, r.room_name, r.kind
ORDER BY l.lesson_date, l.pair_number, l.time_start, d.discipline_code;

-- Полное расписание выбранной группы за семестр (все пары, включая несколько пар
-- одной дисциплины в один день)
SELECT
    l.lesson_date,
    l.pair_number,
    l.time_start,
    l.time_end,
    d.discipline_code,
    d.discipline_name,
    t.full_name AS teacher_name,
    b.building_name,
    r.room_name
FROM lesson AS l
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
JOIN semester AS sem ON sem.semester_id = l.semester_id
JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
LEFT JOIN teacher AS t ON t.teacher_id = l.teacher_id
LEFT JOIN room AS r ON r.room_id = l.room_id
LEFT JOIN building AS b ON b.building_id = r.building_id
WHERE sg.group_name = @group_name_full
  AND ay.year_name = @academic_year_name
  AND sem.semester_number = @semester_number
ORDER BY l.lesson_date, l.pair_number, l.time_start, d.discipline_code;

-- Все группы, количество студентов и число занятий в семестре
SELECT
    sg.group_name,
    sp.specialty_code,
    sp.specialty_name,
    COUNT(DISTINCT s.student_id) AS student_count,
    COUNT(DISTINCT CASE WHEN ay.year_name = @academic_year_name
                         AND sem.semester_number = @semester_number
                        THEN l.lesson_id END) AS lesson_count
FROM student_group AS sg
LEFT JOIN specialty AS sp ON sp.specialty_id = sg.specialty_id
LEFT JOIN student AS s ON s.student_group_id = sg.student_group_id
LEFT JOIN lesson_group AS lg ON lg.student_group_id = sg.student_group_id
LEFT JOIN lesson AS l ON l.lesson_id = lg.lesson_id
LEFT JOIN semester AS sem ON sem.semester_id = l.semester_id
LEFT JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
GROUP BY sg.student_group_id, sg.group_name, sp.specialty_code, sp.specialty_name
ORDER BY sg.group_name;

-- Список студентов по группам (все группы)
SELECT
    sg.group_name,
    s.student_id,
    CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name) AS full_name
FROM student AS s
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
ORDER BY sg.group_name, s.last_name, s.first_name, s.middle_name;

-- Список студентов выбранной группы
SELECT
    sg.group_name,
    s.student_id,
    s.last_name,
    s.first_name,
    s.middle_name
FROM student AS s
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
WHERE sg.group_name = @group_name
ORDER BY s.last_name, s.first_name, s.middle_name;

-- Зачётки всех студентов выбранной группы за семестр
SELECT
    sg.group_name,
    CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name) AS full_name,
    d.discipline_code,
    d.discipline_name,
    af.form_name AS assessment_form,
    fr.result_grade,
    CASE fr.result_pass
        WHEN 1 THEN 'зачёт'
        WHEN 0 THEN 'незачёт'
        ELSE NULL
    END AS result_pass_text
FROM student AS s
JOIN student_group AS sg ON sg.student_group_id = s.student_group_id
LEFT JOIN final_result AS fr ON fr.student_id = s.student_id
LEFT JOIN semester AS sem ON sem.semester_id = fr.semester_id
    AND sem.semester_number = @semester_number
LEFT JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
    AND ay.year_name = @academic_year_name
LEFT JOIN discipline AS d ON d.discipline_id = fr.discipline_id
LEFT JOIN assessment_form AS af ON af.assessment_form_id = d.assessment_form_id
WHERE sg.group_name = @group_name_full
  AND (fr.final_result_id IS NULL OR ay.academic_year_id IS NOT NULL)
ORDER BY s.last_name, s.first_name, d.discipline_name;

-- Преподаватели со стажем в формате «N л. M мес.» (NULL — стаж не указан)
SELECT
    t.teacher_id,
    t.full_name,
    t.total_experience_months,
    CONCAT(t.total_experience_months DIV 12, ' л. ',
           t.total_experience_months MOD 12, ' мес.') AS total_experience,
    t.teaching_experience_months,
    CONCAT(t.teaching_experience_months DIV 12, ' л. ',
           t.teaching_experience_months MOD 12, ' мес.') AS teaching_experience
FROM teacher AS t
ORDER BY t.full_name;

-- Расписание преподавателя (по ФИО из teacher)
SELECT
    l.lesson_date,
    l.pair_number,
    l.time_start,
    l.time_end,
    d.discipline_code,
    d.discipline_name,
    GROUP_CONCAT(sg.group_name ORDER BY sg.group_name SEPARATOR ', ') AS group_names,
    b.building_name,
    r.room_name
FROM lesson AS l
JOIN teacher AS t ON t.teacher_id = l.teacher_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
LEFT JOIN room AS r ON r.room_id = l.room_id
LEFT JOIN building AS b ON b.building_id = r.building_id
WHERE t.full_name = @teacher_name
  AND l.lesson_date BETWEEN @date_from AND @date_to
GROUP BY l.lesson_id, l.lesson_date, l.pair_number, l.time_start, l.time_end,
         d.discipline_code, d.discipline_name, b.building_name, r.room_name
ORDER BY l.lesson_date, l.pair_number, l.time_start;

-- Расписание всех преподавателей за диапазон дат (без фильтра по ФИО)
SELECT
    t.full_name AS teacher_name,
    l.lesson_date,
    l.pair_number,
    l.time_start,
    l.time_end,
    d.discipline_code,
    d.discipline_name,
    GROUP_CONCAT(sg.group_name ORDER BY sg.group_name SEPARATOR ', ') AS group_names,
    b.building_name,
    r.room_name
FROM lesson AS l
JOIN teacher AS t ON t.teacher_id = l.teacher_id
JOIN discipline AS d ON d.discipline_id = l.discipline_id
JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
JOIN student_group AS sg ON sg.student_group_id = lg.student_group_id
LEFT JOIN room AS r ON r.room_id = l.room_id
LEFT JOIN building AS b ON b.building_id = r.building_id
WHERE l.lesson_date BETWEEN @date_from AND @date_to
GROUP BY l.lesson_id, t.full_name, l.lesson_date, l.pair_number, l.time_start, l.time_end,
         d.discipline_code, d.discipline_name, b.building_name, r.room_name
ORDER BY t.full_name, l.lesson_date, l.pair_number, l.time_start;

-- Просмотр кандидатов расписания из PDF с координатами для ручной проверки
SELECT source_file, source_page, source_x, source_y, lesson_date_raw,
       pair_number_raw, group_names_raw, discipline_raw, teacher_raw, room_raw, source_text
FROM stg_schedule
ORDER BY lesson_date_raw, source_file, source_page, source_y, source_x;

-- Сводка загруженных и отклонённых импортных значений
SELECT error_code, COUNT(*) AS error_count
FROM import_error
GROUP BY error_code
ORDER BY error_code;
