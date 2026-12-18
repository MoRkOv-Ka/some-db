-- Проверки триггеров и ограничений current_grade.
-- Тесты 1–5 должны завершиться ошибкой: тесты 1–4 — SQLSTATE 45000,
-- тест 5 — ошибкой уникального ключа 1062.
-- Перед запуском подставьте существующие ID из своей базы.
USE ktk_journal;

-- Тест 1. Дата занятия вне семестра должна быть отклонена.
-- Ожидаемое сообщение: «Дата занятия вне границ семестра».
START TRANSACTION;
INSERT INTO lesson
    (semester_id, discipline_id, teacher_id, room_id, lesson_date,
     pair_number, time_start, time_end)
VALUES
    (@test_semester_id, @test_discipline_id, NULL, NULL, '2027-01-01',
     1, '08:00:00', '09:30:00');
ROLLBACK;

-- Тест 2. Оценка для зачётной дисциплины должна быть отклонена.
-- Укажите discipline_id с assessment_form.has_pass = 1.
-- Ожидаемое сообщение: «Для этой формы требуется зачёт или незачёт».
START TRANSACTION;
INSERT INTO final_result
    (student_id, discipline_id, semester_id, result_grade, result_pass)
VALUES
    (@test_student_id, @test_pass_discipline_id, @test_semester_id, 5, NULL);
ROLLBACK;

-- Тест 3. Зачёт вместо числовой оценки для экзамена должен быть отклонён.
-- Укажите discipline_id с assessment_form.has_grade = 1.
-- Ожидаемое сообщение: «Для этой формы требуется итоговая оценка 2–5».
START TRANSACTION;
INSERT INTO final_result
    (student_id, discipline_id, semester_id, result_grade, result_pass)
VALUES
    (@test_student_id, @test_grade_discipline_id, @test_semester_id, NULL, 1);
ROLLBACK;

-- Тест 4. Вторая числовая оценка студенту за ту же дату должна быть отклонена.
-- Перед тестом задайте два занятия с разными lesson_id и одной датой,
-- оба связаны с группой студента в lesson_group.
-- Ожидаемое сообщение для второй INSERT: «У студента уже есть оценка за эту дату».
START TRANSACTION;
INSERT INTO current_grade (student_id, lesson_id, grade, attendance_status, raw_mark)
VALUES (@test_student_id, @test_lesson_id_1, 4, NULL, '4');
INSERT INTO current_grade (student_id, lesson_id, grade, attendance_status, raw_mark)
VALUES (@test_student_id, @test_lesson_id_2, 5, NULL, '5');
ROLLBACK;

-- Тест 5. Повторная оценка за то же занятие отклоняется уникальным ключом
-- (student_id, lesson_id), MySQL error 1062.
START TRANSACTION;
INSERT INTO current_grade (student_id, lesson_id, grade, attendance_status, raw_mark)
VALUES (@test_student_id, @test_lesson_id_1, 4, NULL, '4');
INSERT INTO current_grade (student_id, lesson_id, grade, attendance_status, raw_mark)
VALUES (@test_student_id, @test_lesson_id_1, 5, NULL, '5');
ROLLBACK;
