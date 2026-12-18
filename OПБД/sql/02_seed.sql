-- Начальные записи электронного журнала КТК для MySQL 8.0+
-- Добавляются только согласованные учебный год, первый семестр и формы аттестации.
USE ktk_journal;

-- Формы аттестации: оценки 2–5 либо результат зачёт/незачёт
INSERT INTO assessment_form (form_name, has_grade, has_pass)
VALUES
    ('Экзамен', 1, 0),
    ('Дифференцированный зачёт', 1, 0),
    ('Зачёт', 0, 1)
ON DUPLICATE KEY UPDATE
    has_grade = VALUES(has_grade),
    has_pass = VALUES(has_pass);

-- Учебный год
INSERT INTO academic_year (year_name)
VALUES ('2026/2027')
ON DUPLICATE KEY UPDATE
    year_name = VALUES(year_name);

-- Первый семестр с вручную заданными границами
INSERT INTO semester (academic_year_id, semester_number, starts_on, ends_on)
SELECT academic_year_id, 1, '2026-09-01', '2026-12-31'
FROM academic_year
WHERE year_name = '2026/2027'
ON DUPLICATE KEY UPDATE
    starts_on = '2026-09-01',
    ends_on = '2026-12-31';
