-- Полный список студентов с группировкой по учебным группам.
-- Группы без загруженных студентов также будут показаны одной строкой с NULL в полях студента.
-- MySQL 8.0+.
USE ktk_journal;

-- Укажите NULL, чтобы вывести все группы, или название одной группы,
-- например '0907-51'.
SET @group_name = NULL;

SELECT
    sg.group_name,
    sp.specialty_code,
    sp.specialty_name,
    s.student_id,
    s.last_name,
    s.first_name,
    s.middle_name,
    CASE
        WHEN s.student_id IS NULL THEN 'Студенты не загружены'
        ELSE CONCAT_WS(' ', s.last_name, s.first_name, s.middle_name)
    END AS student_full_name
FROM student_group AS sg
LEFT JOIN specialty AS sp ON sp.specialty_id = sg.specialty_id
LEFT JOIN student AS s ON s.student_group_id = sg.student_group_id
WHERE @group_name IS NULL OR sg.group_name = @group_name
ORDER BY sg.group_name, s.last_name, s.first_name, s.middle_name;
