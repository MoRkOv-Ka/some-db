-- Переход к полному расписанию всех групп и справочнику преподавателей со стажем.
-- Скрипт идемпотентен: проверяет наличие колонок/индексов/ограничений перед
-- изменением, поэтому его можно выполнять и на старой базе, и после 01_schema.sql.
USE ktk_journal;

-- Стаж хранится в месяцах; NULL означает «в источнике не указан».
SET @sql = (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE teacher ADD COLUMN total_experience_months SMALLINT UNSIGNED NULL AFTER full_name_norm',
        'DO 0')
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'teacher'
      AND COLUMN_NAME = 'total_experience_months'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE teacher ADD COLUMN teaching_experience_months SMALLINT UNSIGNED NULL AFTER total_experience_months',
        'DO 0')
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'teacher'
      AND COLUMN_NAME = 'teaching_experience_months'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Дисциплины разных специальностей могут иметь одинаковый код, но разные названия.
SET @sql = (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE discipline ADD COLUMN specialty_id INT UNSIGNED NULL AFTER assessment_form_id',
        'DO 0')
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'discipline'
      AND COLUMN_NAME = 'specialty_id'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE discipline ADD CONSTRAINT fk_discipline_specialty FOREIGN KEY (specialty_id) REFERENCES specialty (specialty_id) ON DELETE RESTRICT',
        'DO 0')
    FROM information_schema.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = 'discipline'
      AND CONSTRAINT_NAME = 'fk_discipline_specialty'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (
    SELECT IF(COUNT(*) > 0,
        'ALTER TABLE discipline DROP INDEX uq_discipline_code',
        'DO 0')
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'discipline'
      AND INDEX_NAME = 'uq_discipline_code'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE discipline ADD UNIQUE KEY uq_discipline_specialty_code (specialty_id, discipline_code)',
        'DO 0')
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'discipline'
      AND INDEX_NAME = 'uq_discipline_specialty_code'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Форма аттестации может быть не указана для дисциплин других специальностей.
ALTER TABLE discipline
    MODIFY COLUMN assessment_form_id INT UNSIGNED NULL;

-- Для существующих четырёх дисциплин специальность 09.02.07.
-- Только четыре базовые дисциплины из 10_reference.sql (у них specialty_id
-- был NULL до появления колонки). Дисциплины групп без учебного плана
-- (0911, 1512, 1826) остаются с specialty_id = NULL.
UPDATE discipline AS d
JOIN specialty AS sp ON sp.specialty_code = '09.02.07'
SET d.specialty_id = sp.specialty_id
WHERE d.specialty_id IS NULL
  AND d.discipline_code IN ('ОП.01', 'ОП.02', 'ОП.04', 'ОП.08')
  AND NOT EXISTS (
      SELECT 1 FROM (SELECT discipline_id, specialty_id, discipline_code FROM discipline) AS x
      WHERE x.specialty_id = sp.specialty_id
        AND x.discipline_code = d.discipline_code
        AND x.discipline_id <> d.discipline_id
  );

-- Группы без учебного плана (0911, 1512, 1826) не привязываем к выдуманной
-- специальности: для них specialty_id остаётся NULL.
ALTER TABLE student_group
    MODIFY COLUMN specialty_id INT UNSIGNED NULL;

-- В один день может быть несколько пар одной дисциплины.
SET @sql = (
    SELECT IF(COUNT(*) > 0,
        'ALTER TABLE lesson DROP INDEX uq_lesson_semester_discipline_date',
        'DO 0')
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'lesson'
      AND INDEX_NAME = 'uq_lesson_semester_discipline_date'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql = (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE lesson ADD INDEX ix_lesson_semester_discipline_date (semester_id, discipline_id, lesson_date)',
        'DO 0')
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'lesson'
      AND INDEX_NAME = 'ix_lesson_semester_discipline_date'
);
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Триггеры итогового результата: при неопределённой форме результат запрещён.
DROP TRIGGER IF EXISTS bi_final_result_assessment_form;
DROP TRIGGER IF EXISTS bu_final_result_assessment_form;

DELIMITER $$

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
