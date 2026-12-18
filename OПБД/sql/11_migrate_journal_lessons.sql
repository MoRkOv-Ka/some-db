-- Миграция для загрузки занятий из журналов.
-- 1. Журналы не содержат номер пары и время, поэтому эти поля могут быть NULL.
-- 2. Занятие уникально в рамках семестра, дисциплины и даты.
-- 3. Запрет двух числовых оценок действует по дате занятия:
--    у студента может быть только одна числовая оценка за день.
USE ktk_journal;

ALTER TABLE lesson
    MODIFY COLUMN pair_number TINYINT UNSIGNED NULL,
    MODIFY COLUMN time_start TIME NULL,
    MODIFY COLUMN time_end TIME NULL;

ALTER TABLE lesson
    DROP CHECK chk_lesson_pair_number,
    DROP CHECK chk_lesson_time;

ALTER TABLE lesson
    ADD CONSTRAINT chk_lesson_pair_number CHECK (
        pair_number IS NULL OR pair_number BETWEEN 1 AND 7
    ),
    ADD CONSTRAINT chk_lesson_time CHECK (
        time_start IS NULL OR time_end IS NULL OR time_start < time_end
    ),
    ADD UNIQUE KEY uq_lesson_semester_discipline_date (semester_id, discipline_id, lesson_date);

ALTER TABLE current_grade_day_guard
    DROP PRIMARY KEY,
    ADD PRIMARY KEY (student_id, grade_date, current_grade_id);

-- Пересоздаём триггеры с правилом «одна числовая оценка в день».
DROP TRIGGER IF EXISTS bi_current_grade_rules;
DROP TRIGGER IF EXISTS bu_current_grade_rules;

DELIMITER $$

CREATE TRIGGER bi_current_grade_rules
BEFORE INSERT ON current_grade
FOR EACH ROW
BEGIN
    DECLARE v_lesson_date DATE;
    DECLARE v_group_count INT DEFAULT 0;
    DECLARE v_day_conflict INT DEFAULT 0;

    SELECT lesson_date INTO v_lesson_date
    FROM lesson WHERE lesson_id = NEW.lesson_id;

    IF NEW.grade IS NOT NULL AND NEW.grade NOT BETWEEN 2 AND 5 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Оценка должна быть от 2 до 5';
    END IF;

    SELECT COUNT(*) INTO v_group_count
    FROM lesson_group AS lg
    JOIN student AS s ON s.student_group_id = lg.student_group_id
    WHERE lg.lesson_id = NEW.lesson_id AND s.student_id = NEW.student_id;

    IF v_group_count = 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Студент не состоит в группе занятия';
    END IF;

    IF NEW.grade IS NOT NULL THEN
        SELECT COUNT(*) INTO v_day_conflict
        FROM current_grade_day_guard AS guard_row
        WHERE guard_row.student_id = NEW.student_id
          AND guard_row.grade_date = v_lesson_date;
        IF v_day_conflict > 0 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'У студента уже есть оценка за эту дату';
        END IF;
    END IF;
END$$

CREATE TRIGGER bu_current_grade_rules
BEFORE UPDATE ON current_grade
FOR EACH ROW
BEGIN
    DECLARE v_group_count INT DEFAULT 0;
    DECLARE v_lesson_date DATE;
    DECLARE v_day_conflict INT DEFAULT 0;

    SELECT lesson_date INTO v_lesson_date
    FROM lesson WHERE lesson_id = NEW.lesson_id;

    IF NEW.grade IS NOT NULL AND NEW.grade NOT BETWEEN 2 AND 5 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Оценка должна быть от 2 до 5';
    END IF;

    SELECT COUNT(*) INTO v_group_count
    FROM lesson_group AS lg
    JOIN student AS s ON s.student_group_id = lg.student_group_id
    WHERE lg.lesson_id = NEW.lesson_id AND s.student_id = NEW.student_id;

    IF v_group_count = 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Студент не состоит в группе занятия';
    END IF;

    IF NEW.grade IS NOT NULL THEN
        SELECT COUNT(*) INTO v_day_conflict
        FROM current_grade_day_guard AS guard_row
        WHERE guard_row.student_id = NEW.student_id
          AND guard_row.grade_date = v_lesson_date
          AND guard_row.current_grade_id <> OLD.current_grade_id;
        IF v_day_conflict > 0 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'У студента уже есть оценка за эту дату';
        END IF;
    END IF;
END$$

DELIMITER ;
