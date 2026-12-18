-- Сводка по всем группам: студенты, занятия, текущие оценки и итоги аттестации.
-- Итоговые результаты берутся только из final_result и не рассчитываются из текущих оценок.
-- MySQL 8.0+.
USE ktk_journal;

SET @academic_year_name = '2026/2027';
SET @semester_number = 1;

WITH
selected_semester AS (
    SELECT sem.semester_id
    FROM semester AS sem
    JOIN academic_year AS ay ON ay.academic_year_id = sem.academic_year_id
    WHERE ay.year_name = @academic_year_name
      AND sem.semester_number = @semester_number
),
student_stats AS (
    SELECT student_group_id, COUNT(*) AS student_count
    FROM student
    GROUP BY student_group_id
),
lesson_stats AS (
    SELECT lg.student_group_id, COUNT(DISTINCT l.lesson_id) AS lesson_count
    FROM selected_semester AS ss
    JOIN lesson AS l ON l.semester_id = ss.semester_id
    JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
    GROUP BY lg.student_group_id
),
grade_stats AS (
    SELECT
        s.student_group_id,
        COUNT(cg.current_grade_id) AS current_grade_rows,
        COUNT(cg.grade) AS numeric_grade_count,
        SUM(CASE WHEN cg.grade = 2 THEN 1 ELSE 0 END) AS grade_2_count,
        SUM(CASE WHEN cg.grade = 3 THEN 1 ELSE 0 END) AS grade_3_count,
        SUM(CASE WHEN cg.grade = 4 THEN 1 ELSE 0 END) AS grade_4_count,
        SUM(CASE WHEN cg.grade = 5 THEN 1 ELSE 0 END) AS grade_5_count,
        ROUND(AVG(cg.grade), 2) AS average_current_grade
    FROM selected_semester AS ss
    JOIN lesson AS l ON l.semester_id = ss.semester_id
    JOIN lesson_group AS lg ON lg.lesson_id = l.lesson_id
    JOIN student AS s ON s.student_group_id = lg.student_group_id
    JOIN current_grade AS cg
      ON cg.lesson_id = l.lesson_id
     AND cg.student_id = s.student_id
    GROUP BY s.student_group_id
),
final_stats AS (
    SELECT
        s.student_group_id,
        COUNT(fr.final_result_id) AS final_result_count,
        SUM(CASE WHEN fr.result_grade = 2 THEN 1 ELSE 0 END) AS final_grade_2_count,
        SUM(CASE WHEN fr.result_grade = 3 THEN 1 ELSE 0 END) AS final_grade_3_count,
        SUM(CASE WHEN fr.result_grade = 4 THEN 1 ELSE 0 END) AS final_grade_4_count,
        SUM(CASE WHEN fr.result_grade = 5 THEN 1 ELSE 0 END) AS final_grade_5_count,
        SUM(CASE WHEN fr.result_pass = 1 THEN 1 ELSE 0 END) AS pass_count,
        SUM(CASE WHEN fr.result_pass = 0 THEN 1 ELSE 0 END) AS fail_count
    FROM selected_semester AS ss
    JOIN final_result AS fr ON fr.semester_id = ss.semester_id
    JOIN student AS s ON s.student_id = fr.student_id
    GROUP BY s.student_group_id
)
SELECT
    sg.group_name,
    sp.specialty_code,
    sp.specialty_name,
    COALESCE(st.student_count, 0) AS student_count,
    COALESCE(ls.lesson_count, 0) AS lesson_count,
    COALESCE(gs.current_grade_rows, 0) AS current_grade_rows,
    COALESCE(gs.numeric_grade_count, 0) AS numeric_grade_count,
    COALESCE(gs.grade_2_count, 0) AS current_grade_2,
    COALESCE(gs.grade_3_count, 0) AS current_grade_3,
    COALESCE(gs.grade_4_count, 0) AS current_grade_4,
    COALESCE(gs.grade_5_count, 0) AS current_grade_5,
    gs.average_current_grade,
    COALESCE(fs.final_result_count, 0) AS final_result_count,
    COALESCE(fs.final_grade_2_count, 0) AS final_grade_2,
    COALESCE(fs.final_grade_3_count, 0) AS final_grade_3,
    COALESCE(fs.final_grade_4_count, 0) AS final_grade_4,
    COALESCE(fs.final_grade_5_count, 0) AS final_grade_5,
    COALESCE(fs.pass_count, 0) AS pass_count,
    COALESCE(fs.fail_count, 0) AS fail_count
FROM student_group AS sg
LEFT JOIN specialty AS sp ON sp.specialty_id = sg.specialty_id
LEFT JOIN student_stats AS st ON st.student_group_id = sg.student_group_id
LEFT JOIN lesson_stats AS ls ON ls.student_group_id = sg.student_group_id
LEFT JOIN grade_stats AS gs ON gs.student_group_id = sg.student_group_id
LEFT JOIN final_stats AS fs ON fs.student_group_id = sg.student_group_id
ORDER BY sg.group_name;
