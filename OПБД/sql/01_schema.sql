-- Схема электронного журнала КТК для MySQL 8.0+
-- Кодировка UTF-8; все таблицы используют InnoDB и utf8mb4.

CREATE DATABASE IF NOT EXISTS ktk_journal
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;
USE ktk_journal;

-- Учебные годы и семестры
CREATE TABLE IF NOT EXISTS academic_year (
    academic_year_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    year_name VARCHAR(9) NOT NULL,
    PRIMARY KEY (academic_year_id),
    UNIQUE KEY uq_academic_year_name (year_name),
    CONSTRAINT chk_academic_year_format CHECK (year_name REGEXP '^[0-9]{4}/[0-9]{4}$')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS semester (
    semester_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    academic_year_id INT UNSIGNED NOT NULL,
    semester_number TINYINT UNSIGNED NOT NULL,
    starts_on DATE NOT NULL,
    ends_on DATE NOT NULL,
    PRIMARY KEY (semester_id),
    UNIQUE KEY uq_semester_year_number (academic_year_id, semester_number),
    CONSTRAINT chk_semester_number CHECK (semester_number BETWEEN 1 AND 2),
    CONSTRAINT chk_semester_dates CHECK (starts_on <= ends_on),
    CONSTRAINT fk_semester_academic_year FOREIGN KEY (academic_year_id)
        REFERENCES academic_year (academic_year_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Корпуса и аудитории
CREATE TABLE IF NOT EXISTS building (
    building_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    building_name VARCHAR(150) NOT NULL,
    PRIMARY KEY (building_id),
    UNIQUE KEY uq_building_name (building_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS room (
    room_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    building_id INT UNSIGNED NOT NULL,
    room_name VARCHAR(80) NOT NULL,
    kind VARCHAR(30) NOT NULL DEFAULT 'classroom',
    PRIMARY KEY (room_id),
    UNIQUE KEY uq_room_building_name (building_id, room_name),
    CONSTRAINT chk_room_kind CHECK (kind IN ('classroom', 'gym', 'remote', 'other')),
    CONSTRAINT fk_room_building FOREIGN KEY (building_id)
        REFERENCES building (building_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Специальности, группы и студенты
CREATE TABLE IF NOT EXISTS specialty (
    specialty_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    specialty_code VARCHAR(30) NOT NULL,
    specialty_name VARCHAR(200) NOT NULL,
    PRIMARY KEY (specialty_id),
    UNIQUE KEY uq_specialty_code (specialty_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS student_group (
    student_group_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    -- NULL для групп без учебного плана (0911, 1512, 1826).
    specialty_id INT UNSIGNED NULL,
    group_name VARCHAR(80) NOT NULL,
    PRIMARY KEY (student_group_id),
    UNIQUE KEY uq_student_group_name (group_name),
    KEY ix_student_group_specialty (specialty_id),
    CONSTRAINT fk_student_group_specialty FOREIGN KEY (specialty_id)
        REFERENCES specialty (specialty_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS student (
    student_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    student_group_id INT UNSIGNED NOT NULL,
    last_name VARCHAR(150) NOT NULL,
    first_name VARCHAR(150) NULL,
    middle_name VARCHAR(150) NULL,
    name_norm VARCHAR(450) NULL,
    source_file VARCHAR(255) NULL,
    source_sheet VARCHAR(255) NULL,
    source_row INT UNSIGNED NULL,
    PRIMARY KEY (student_id),
    UNIQUE KEY uq_student_source_row (student_group_id, source_file, source_sheet, source_row),
    KEY ix_student_group_last_name (student_group_id, last_name),
    KEY ix_student_name_norm (name_norm),
    CONSTRAINT fk_student_group FOREIGN KEY (student_group_id)
        REFERENCES student_group (student_group_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Формы аттестации и дисциплины
CREATE TABLE IF NOT EXISTS assessment_form (
    assessment_form_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    form_name VARCHAR(100) NOT NULL,
    has_grade TINYINT(1) NOT NULL,
    has_pass TINYINT(1) NOT NULL,
    PRIMARY KEY (assessment_form_id),
    UNIQUE KEY uq_assessment_form_name (form_name),
    CONSTRAINT chk_assessment_form_flags CHECK (
        has_grade IN (0, 1) AND has_pass IN (0, 1) AND has_grade <> has_pass
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS discipline (
    discipline_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    -- NULL, если форма аттестации не указана в учебном плане/расписании.
    assessment_form_id INT UNSIGNED NULL,
    -- NULL для дисциплин групп без учебного плана.
    specialty_id INT UNSIGNED NULL,
    discipline_code VARCHAR(30) NULL,
    discipline_name VARCHAR(255) NOT NULL,
    PRIMARY KEY (discipline_id),
    UNIQUE KEY uq_discipline_specialty_code (specialty_id, discipline_code),
    KEY ix_discipline_assessment_form (assessment_form_id),
    KEY ix_discipline_specialty (specialty_id),
    CONSTRAINT fk_discipline_assessment_form FOREIGN KEY (assessment_form_id)
        REFERENCES assessment_form (assessment_form_id) ON DELETE RESTRICT,
    CONSTRAINT fk_discipline_specialty FOREIGN KEY (specialty_id)
        REFERENCES specialty (specialty_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS teacher (
    teacher_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    full_name VARCHAR(255) NOT NULL,
    full_name_norm VARCHAR(255) NOT NULL,
    -- Стаж в месяцах; NULL — в источнике не указан.
    total_experience_months SMALLINT UNSIGNED NULL,
    teaching_experience_months SMALLINT UNSIGNED NULL,
    PRIMARY KEY (teacher_id),
    UNIQUE KEY uq_teacher_full_name_norm (full_name_norm)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Занятия и привязка занятий к одной или нескольким группам
CREATE TABLE IF NOT EXISTS lesson (
    lesson_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    semester_id INT UNSIGNED NOT NULL,
    discipline_id INT UNSIGNED NOT NULL,
    teacher_id INT UNSIGNED NULL,
    room_id INT UNSIGNED NULL,
    lesson_date DATE NOT NULL,
    pair_number TINYINT UNSIGNED NULL,
    time_start TIME NULL,
    time_end TIME NULL,
    PRIMARY KEY (lesson_id),
    -- В один день может быть несколько пар одной дисциплины, поэтому не уникальный.
    KEY ix_lesson_semester_discipline_date (semester_id, discipline_id, lesson_date),
    KEY ix_lesson_semester_date (semester_id, lesson_date),
    KEY ix_lesson_discipline_date (discipline_id, lesson_date),
    KEY ix_lesson_teacher_date (teacher_id, lesson_date),
    KEY ix_lesson_room_date (room_id, lesson_date),
    CONSTRAINT chk_lesson_pair_number CHECK (pair_number IS NULL OR pair_number BETWEEN 1 AND 7),
    CONSTRAINT chk_lesson_time CHECK (
        time_start IS NULL OR time_end IS NULL OR time_start < time_end
    ),
    CONSTRAINT fk_lesson_semester FOREIGN KEY (semester_id)
        REFERENCES semester (semester_id) ON DELETE RESTRICT,
    CONSTRAINT fk_lesson_discipline FOREIGN KEY (discipline_id)
        REFERENCES discipline (discipline_id) ON DELETE RESTRICT,
    CONSTRAINT fk_lesson_teacher FOREIGN KEY (teacher_id)
        REFERENCES teacher (teacher_id) ON DELETE RESTRICT,
    CONSTRAINT fk_lesson_room FOREIGN KEY (room_id)
        REFERENCES room (room_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS lesson_group (
    lesson_id BIGINT UNSIGNED NOT NULL,
    student_group_id INT UNSIGNED NOT NULL,
    subgroup VARCHAR(30) NULL,
    PRIMARY KEY (lesson_id, student_group_id),
    KEY ix_lesson_group_group (student_group_id),
    CONSTRAINT fk_lesson_group_lesson FOREIGN KEY (lesson_id)
        REFERENCES lesson (lesson_id) ON DELETE CASCADE,
    CONSTRAINT fk_lesson_group_student_group FOREIGN KEY (student_group_id)
        REFERENCES student_group (student_group_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Текущие отметки и итоговые результаты
CREATE TABLE IF NOT EXISTS current_grade (
    current_grade_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    student_id INT UNSIGNED NOT NULL,
    lesson_id BIGINT UNSIGNED NOT NULL,
    grade TINYINT UNSIGNED NULL,
    attendance_status VARCHAR(20) NULL,
    raw_mark VARCHAR(30) NULL,
    PRIMARY KEY (current_grade_id),
    UNIQUE KEY uq_current_grade_student_lesson (student_id, lesson_id),
    KEY ix_current_grade_lesson (lesson_id),
    CONSTRAINT chk_current_grade_value CHECK (grade IS NULL OR grade BETWEEN 2 AND 5),
    CONSTRAINT fk_current_grade_student FOREIGN KEY (student_id)
        REFERENCES student (student_id) ON DELETE RESTRICT,
    CONSTRAINT fk_current_grade_lesson FOREIGN KEY (lesson_id)
        REFERENCES lesson (lesson_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Служебный ключ для запрета двух числовых оценок одному студенту за одно занятие
CREATE TABLE IF NOT EXISTS current_grade_day_guard (
    student_id INT UNSIGNED NOT NULL,
    grade_date DATE NOT NULL,
    current_grade_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (student_id, grade_date, current_grade_id),
    UNIQUE KEY uq_current_grade_day_guard_id (current_grade_id),
    CONSTRAINT fk_current_grade_day_guard_student FOREIGN KEY (student_id)
        REFERENCES student (student_id) ON DELETE RESTRICT,
    CONSTRAINT fk_current_grade_day_guard_grade FOREIGN KEY (current_grade_id)
        REFERENCES current_grade (current_grade_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS final_result (
    final_result_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    student_id INT UNSIGNED NOT NULL,
    discipline_id INT UNSIGNED NOT NULL,
    semester_id INT UNSIGNED NOT NULL,
    result_grade TINYINT UNSIGNED NULL,
    result_pass TINYINT(1) NULL,
    PRIMARY KEY (final_result_id),
    UNIQUE KEY uq_final_result_student_discipline_semester
        (student_id, discipline_id, semester_id),
    KEY ix_final_result_discipline_semester (discipline_id, semester_id),
    CONSTRAINT chk_final_result_grade CHECK (
        result_grade IS NULL OR result_grade BETWEEN 2 AND 5
    ),
    CONSTRAINT chk_final_result_pass CHECK (result_pass IS NULL OR result_pass IN (0, 1)),
    CONSTRAINT chk_final_result_single_value CHECK (
        (result_grade IS NOT NULL AND result_pass IS NULL)
        OR (result_grade IS NULL AND result_pass IS NOT NULL)
    ),
    CONSTRAINT fk_final_result_student FOREIGN KEY (student_id)
        REFERENCES student (student_id) ON DELETE RESTRICT,
    CONSTRAINT fk_final_result_discipline FOREIGN KEY (discipline_id)
        REFERENCES discipline (discipline_id) ON DELETE RESTRICT,
    CONSTRAINT fk_final_result_semester FOREIGN KEY (semester_id)
        REFERENCES semester (semester_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Ошибки и уведомления импорта; код ошибки хранится строкой для заданного перечня кодов
CREATE TABLE IF NOT EXISTS import_error (
    import_error_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    error_code VARCHAR(50) NOT NULL,
    source_file VARCHAR(255) NULL,
    source_sheet VARCHAR(255) NULL,
    source_row INT UNSIGNED NULL,
    source_value TEXT NULL,
    error_message TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (import_error_id),
    KEY ix_import_error_code_created (error_code, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Сырые staging-таблицы: загрузка исходных значений без связей с основными сущностями
CREATE TABLE IF NOT EXISTS stg_student (
    stg_student_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_file VARCHAR(255) NULL,
    source_sheet VARCHAR(255) NULL,
    source_row INT UNSIGNED NULL,
    group_name_raw VARCHAR(255) NULL,
    full_name_raw VARCHAR(500) NULL,
    last_name_raw VARCHAR(150) NULL,
    first_name_raw VARCHAR(150) NULL,
    middle_name_raw VARCHAR(150) NULL,
    PRIMARY KEY (stg_student_id),
    UNIQUE KEY uq_stg_student_source_row (source_file, source_sheet, source_row),
    KEY ix_stg_student_group (group_name_raw)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS stg_schedule (
    stg_schedule_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_file VARCHAR(255) NULL,
    source_sheet VARCHAR(255) NULL,
    source_row INT UNSIGNED NULL,
    source_page INT UNSIGNED NULL,
    source_x DECIMAL(9,2) NULL,
    source_y DECIMAL(9,2) NULL,
    lesson_date_raw VARCHAR(100) NULL,
    pair_number_raw VARCHAR(30) NULL,
    time_start_raw VARCHAR(30) NULL,
    time_end_raw VARCHAR(30) NULL,
    group_names_raw TEXT NULL,
    lesson_group_key CHAR(64) NULL,
    subgroup_raw VARCHAR(100) NULL,
    discipline_raw VARCHAR(500) NULL,
    teacher_raw VARCHAR(500) NULL,
    room_raw VARCHAR(255) NULL,
    source_text TEXT NULL,
    source_row_key CHAR(64) NULL,
    PRIMARY KEY (stg_schedule_id),
    UNIQUE KEY uq_stg_schedule_pdf_row_key (source_row_key),
    KEY ix_stg_schedule_date (lesson_date_raw(20))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS stg_journal (
    stg_journal_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_file VARCHAR(255) NULL,
    source_sheet VARCHAR(255) NULL,
    source_row INT UNSIGNED NULL,
    group_name_raw VARCHAR(255) NULL,
    discipline_raw VARCHAR(500) NULL,
    student_name_raw VARCHAR(500) NULL,
    last_name_raw VARCHAR(150) NULL,
    first_name_raw VARCHAR(150) NULL,
    middle_name_raw VARCHAR(150) NULL,
    lesson_date_raw VARCHAR(100) NULL,
    raw_mark VARCHAR(100) NULL,
    grade_candidate TINYINT UNSIGNED NULL,
    attendance_candidate VARCHAR(20) NULL,
    source_cell_key CHAR(64) NULL,
    PRIMARY KEY (stg_journal_id),
    UNIQUE KEY uq_stg_journal_source_cell_key (source_cell_key),
    KEY ix_stg_journal_group_discipline (group_name_raw, discipline_raw(100)),
    KEY ix_stg_journal_student (student_name_raw(191))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS stg_final (
    stg_final_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_file VARCHAR(255) NULL,
    source_sheet VARCHAR(255) NULL,
    source_row INT UNSIGNED NULL,
    group_name_raw VARCHAR(255) NULL,
    student_name_raw VARCHAR(500) NULL,
    last_name_raw VARCHAR(150) NULL,
    first_name_raw VARCHAR(150) NULL,
    middle_name_raw VARCHAR(150) NULL,
    discipline_raw VARCHAR(500) NULL,
    semester_raw VARCHAR(100) NULL,
    result_raw VARCHAR(100) NULL,
    source_row_key CHAR(64) NULL,
    PRIMARY KEY (stg_final_id),
    UNIQUE KEY uq_stg_final_source_row_key (source_row_key),
    KEY ix_stg_final_group_discipline (group_name_raw, discipline_raw(100)),
    KEY ix_stg_final_student (student_name_raw(191))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
