-- Триггеры бизнес-проверок журнала
USE ktk_journal;

DROP TRIGGER IF EXISTS bi_lesson_semester_dates;
DROP TRIGGER IF EXISTS bu_lesson_semester_dates;
DROP TRIGGER IF EXISTS bi_current_grade_rules;
DROP TRIGGER IF EXISTS au_current_grade_day_guard;
DROP TRIGGER IF EXISTS bu_current_grade_rules;
DROP TRIGGER IF EXISTS au_current_grade_day_guard_update;
DROP TRIGGER IF EXISTS ad_current_grade_day_guard;
DROP TRIGGER IF EXISTS bi_final_result_assessment_form;
DROP TRIGGER IF EXISTS bu_final_result_assessment_form;

DELIMITER $$

-- Дата занятия должна попадать в заданные границы семестра
CREATE TRIGGER bi_lesson_semester_dates
BEFORE INSERT ON lesson
FOR EACH ROW
BEGIN
    DECLARE v_starts_on DATE;
    DECLARE v_ends_on DATE;

    SELECT starts_on, ends_on INTO v_starts_on, v_ends_on
    FROM semester WHERE semester_id = NEW.semester_id;

    IF NEW.lesson_date < v_starts_on OR NEW.lesson_date > v_ends_on THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Дата занятия вне границ семестра';
    END IF;
END$$

CREATE TRIGGER bu_lesson_semester_dates
BEFORE UPDATE ON lesson
FOR EACH ROW
BEGIN
    DECLARE v_starts_on DATE;
    DECLARE v_ends_on DATE;

    SELECT starts_on, ends_on INTO v_starts_on, v_ends_on
    FROM semester WHERE semester_id = NEW.semester_id;

    IF NEW.lesson_date < v_starts_on OR NEW.lesson_date > v_ends_on THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Дата занятия вне границ семестра';
    END IF;

    IF NEW.lesson_date <> OLD.lesson_date
       AND EXISTS (
           SELECT 1
           FROM current_grade_day_guard AS guard_row
           JOIN current_grade AS cg ON cg.current_grade_id = guard_row.current_grade_id
           WHERE cg.lesson_id = OLD.lesson_id
       ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Нельзя менять дату занятия после появления числовых оценок';
    END IF;
END$$

-- Студент должен относиться к одной из групп занятия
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

-- Guard-таблица позволяет запретить вторую числовую оценку за дату,
-- не читая изменяемую таблицу current_grade из её триггера.
CREATE TRIGGER au_current_grade_day_guard
AFTER INSERT ON current_grade
FOR EACH ROW
BEGIN
    DECLARE v_lesson_date DATE;
    IF NEW.grade IS NOT NULL THEN
        SELECT lesson_date INTO v_lesson_date
        FROM lesson WHERE lesson_id = NEW.lesson_id;
        INSERT INTO current_grade_day_guard (student_id, grade_date, current_grade_id)
        VALUES (NEW.student_id, v_lesson_date, NEW.current_grade_id);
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

CREATE TRIGGER au_current_grade_day_guard_update
AFTER UPDATE ON current_grade
FOR EACH ROW
BEGIN
    DECLARE v_lesson_date DATE;
    DELETE FROM current_grade_day_guard
    WHERE current_grade_id = OLD.current_grade_id;

    IF NEW.grade IS NOT NULL THEN
        SELECT lesson_date INTO v_lesson_date
        FROM lesson WHERE lesson_id = NEW.lesson_id;
        INSERT INTO current_grade_day_guard (student_id, grade_date, current_grade_id)
        VALUES (NEW.student_id, v_lesson_date, NEW.current_grade_id);
    END IF;
END$$

CREATE TRIGGER ad_current_grade_day_guard
AFTER DELETE ON current_grade
FOR EACH ROW
BEGIN
    DELETE FROM current_grade_day_guard
    WHERE current_grade_id = OLD.current_grade_id;
END$$

-- Итоговые оценки и pass/fail должны соответствовать форме дисциплины
CREATE TRIGGER bi_final_result_assessment_form
BEFORE INSERT ON final_result
FOR EACH ROW
BEGIN
    DECLARE v_has_grade TINYINT;
    DECLARE v_has_pass TINYINT;

    SELECT af.has_grade, af.has_pass INTO v_has_grade, v_has_pass
    FROM discipline AS d
    LEFT JOIN assessment_form AS af ON af.assessment_form_id = d.assessment_form_id
    WHERE d.discipline_id = NEW.discipline_id;

    IF v_has_grade IS NULL AND v_has_pass IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Форма аттестации дисциплины не определена';
    ELSEIF v_has_grade = 1 THEN
        IF NEW.result_grade IS NULL OR NEW.result_grade NOT BETWEEN 2 AND 5
           OR NEW.result_pass IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Для этой формы требуется итоговая оценка 2-5';
        END IF;
    ELSEIF v_has_pass = 1 THEN
        IF NEW.result_pass IS NULL OR NEW.result_pass NOT IN (0, 1)
           OR NEW.result_grade IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Для этой формы требуется зачёт или незачёт';
        END IF;
    END IF;
END$$

CREATE TRIGGER bu_final_result_assessment_form
BEFORE UPDATE ON final_result
FOR EACH ROW
BEGIN
    DECLARE v_has_grade TINYINT;
    DECLARE v_has_pass TINYINT;

    SELECT af.has_grade, af.has_pass INTO v_has_grade, v_has_pass
    FROM discipline AS d
    LEFT JOIN assessment_form AS af ON af.assessment_form_id = d.assessment_form_id
    WHERE d.discipline_id = NEW.discipline_id;

    IF v_has_grade IS NULL AND v_has_pass IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Форма аттестации дисциплины не определена';
    ELSEIF v_has_grade = 1 THEN
        IF NEW.result_grade IS NULL OR NEW.result_grade NOT BETWEEN 2 AND 5
           OR NEW.result_pass IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Для этой формы требуется итоговая оценка 2-5';
        END IF;
    ELSEIF v_has_pass = 1 THEN
        IF NEW.result_pass IS NULL OR NEW.result_pass NOT IN (0, 1)
           OR NEW.result_grade IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Для этой формы требуется зачёт или незачёт';
        END IF;
    END IF;
END$$

DELIMITER ;
