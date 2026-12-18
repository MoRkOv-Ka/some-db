-- Справочники, подтверждённые исходными файлами проекта.
-- Источник: учебный план 09.02.07 (2025), рабочие программы ОП.01/02/04/08,
-- журналы групп 0907-51...0907-56.
-- Скрипт идемпотентен: повторный запуск не создаёт дублей.
USE ktk_journal;

-- Специальность из учебного плана 09.02.07
INSERT INTO specialty (specialty_code, specialty_name)
VALUES ('09.02.07', 'Информационные системы и программирование')
ON DUPLICATE KEY UPDATE
    specialty_name = VALUES(specialty_name);

-- Шесть групп второго курса из ТЗ
INSERT INTO student_group (specialty_id, group_name)
SELECT sp.specialty_id, group_list.group_name
FROM specialty AS sp
JOIN (
    SELECT '0907-51' AS group_name
    UNION ALL SELECT '0907-52'
    UNION ALL SELECT '0907-53'
    UNION ALL SELECT '0907-54'
    UNION ALL SELECT '0907-55'
    UNION ALL SELECT '0907-56'
) AS group_list
WHERE sp.specialty_code = '09.02.07'
ON DUPLICATE KEY UPDATE
    specialty_id = VALUES(specialty_id);

-- Четыре дисциплины из ТЗ; формы аттестации — по рабочим программам:
-- ОП.01 — экзамен, ОП.02 — дифференцированный зачёт,
-- ОП.04 — экзамен, ОП.08 — экзамен.
INSERT INTO discipline (assessment_form_id, specialty_id, discipline_code, discipline_name)
SELECT af.assessment_form_id, sp.specialty_id, 'ОП.01', 'Операционные системы и среды'
FROM assessment_form AS af
JOIN specialty AS sp ON sp.specialty_code = '09.02.07'
WHERE af.form_name = 'Экзамен'
ON DUPLICATE KEY UPDATE
    assessment_form_id = VALUES(assessment_form_id),
    discipline_name = VALUES(discipline_name);

INSERT INTO discipline (assessment_form_id, specialty_id, discipline_code, discipline_name)
SELECT af.assessment_form_id, sp.specialty_id, 'ОП.02', 'Архитектура аппаратных средств'
FROM assessment_form AS af
JOIN specialty AS sp ON sp.specialty_code = '09.02.07'
WHERE af.form_name = 'Дифференцированный зачёт'
ON DUPLICATE KEY UPDATE
    assessment_form_id = VALUES(assessment_form_id),
    discipline_name = VALUES(discipline_name);

INSERT INTO discipline (assessment_form_id, specialty_id, discipline_code, discipline_name)
SELECT af.assessment_form_id, sp.specialty_id, 'ОП.04', 'Основы алгоритмизации и программирования'
FROM assessment_form AS af
JOIN specialty AS sp ON sp.specialty_code = '09.02.07'
WHERE af.form_name = 'Экзамен'
ON DUPLICATE KEY UPDATE
    assessment_form_id = VALUES(assessment_form_id),
    discipline_name = VALUES(discipline_name);

INSERT INTO discipline (assessment_form_id, specialty_id, discipline_code, discipline_name)
SELECT af.assessment_form_id, sp.specialty_id, 'ОП.08', 'Основы проектирования баз данных'
FROM assessment_form AS af
JOIN specialty AS sp ON sp.specialty_code = '09.02.07'
WHERE af.form_name = 'Экзамен'
ON DUPLICATE KEY UPDATE
    assessment_form_id = VALUES(assessment_form_id),
    discipline_name = VALUES(discipline_name);
