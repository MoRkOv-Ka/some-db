-- Миграция для ранее созданной схемы ktk_journal:
-- хранение числовой оценки и статуса посещаемости отдельно от raw_mark.
USE ktk_journal;

SET @has_grade_candidate := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'stg_journal'
      AND COLUMN_NAME = 'grade_candidate'
);
SET @ddl := IF(
    @has_grade_candidate = 0,
    'ALTER TABLE stg_journal ADD COLUMN grade_candidate TINYINT UNSIGNED NULL AFTER raw_mark',
    'SELECT 1'
);
PREPARE migrate_statement FROM @ddl;
EXECUTE migrate_statement;
DEALLOCATE PREPARE migrate_statement;

SET @has_attendance_candidate := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'stg_journal'
      AND COLUMN_NAME = 'attendance_candidate'
);
SET @ddl := IF(
    @has_attendance_candidate = 0,
    'ALTER TABLE stg_journal ADD COLUMN attendance_candidate VARCHAR(20) NULL AFTER grade_candidate',
    'SELECT 1'
);
PREPARE migrate_statement FROM @ddl;
EXECUTE migrate_statement;
DEALLOCATE PREPARE migrate_statement;
