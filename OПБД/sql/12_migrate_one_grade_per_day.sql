-- Миграция к требованиям ТЗ:
-- 1. Одна числовая оценка студенту за дату занятия (контроль по lesson_date).
-- 2. Коды import_error приведены к перечню ТЗ.
-- Существующие конфликтующие пары оценок за один день не удаляются:
-- они остаются в current_grade как унаследованные и видны в sql/05_validation.sql.
-- Новые и изменяемые строки с нарушением правила отклоняются триггерами.
USE ktk_journal;

-- Коды import_error по перечню ТЗ
UPDATE import_error
SET error_code = 'UNKNOWN_STUDENT'
WHERE error_code = 'STUDENT_NOT_FOUND';

UPDATE import_error
SET error_code = 'UNKNOWN_TEACHER'
WHERE error_code = 'TEACHER_CONFLICT';

-- Кода STUDENT_SINGLE_SOURCE в перечне ТЗ нет; сведения об одном источнике
-- остаются в data/csv/student_reconciliation.csv.
DELETE FROM import_error
WHERE error_code = 'STUDENT_SINGLE_SOURCE';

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
