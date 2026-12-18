-- Миграция staging расписания для групповых PDF.
-- lesson_group_key одинаков у всех целевых групп одного занятия/блока.
USE ktk_journal;

SET @has_lesson_group_key := (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'stg_schedule'
      AND COLUMN_NAME = 'lesson_group_key'
);
SET @ddl := IF(
    @has_lesson_group_key = 0,
    'ALTER TABLE stg_schedule ADD COLUMN lesson_group_key CHAR(64) NULL AFTER group_names_raw',
    'SELECT 1'
);
PREPARE migrate_statement FROM @ddl;
EXECUTE migrate_statement;
DEALLOCATE PREPARE migrate_statement;
