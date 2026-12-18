-- Справочники корпусов и аудиторий по расписанию PDF.
-- Название корпуса включает букву и адрес: «А-ул.К.Маркса, 68».
-- Скрипт идемпотентен: повторный запуск не создаёт дублей.
USE ktk_journal;

UPDATE building SET building_name = 'З-Зорге' WHERE building_name = 'Зорге';

-- Старое имя спортивного зала без номера приводим к «Спортзал 2».
UPDATE room AS r
JOIN building AS b ON b.building_id = r.building_id
SET r.room_name = 'Спортзал 2'
WHERE b.building_name = 'Деловая 15' AND r.room_name = 'Спортзал';

INSERT INTO building (building_name)
VALUES
    ('А-ул.К.Маркса, 68'),
    ('Б-ул.К.Маркса, 72'),
    ('В-ул.К.Маркса, 72'),
    ('О-ул.К.Маркса, 72'),
    ('Д-ул.Сибирский тракт, 12'),
    ('Е-ул.Сибирский тракт, 12'),
    ('Л-ул.Сибирский тракт, 12'),
    ('М-ул.Сибирский тракт, 12'),
    ('И-ул.Сибирский тракт, 41'),
    ('К-ул.Толстого, 8/31'),
    ('Г-ул.Попова, 10'),
    ('Т-ул.Толстого, 6 корпус 1'),
    ('У-ул.Университетская, 6 / ул.Островского, 39'),
    ('З-Зорге'),
    ('Деловая 15'),
    ('Дистант (Moodle)')
ON DUPLICATE KEY UPDATE
    building_name = VALUES(building_name);

-- Аудитории по корпусам (по расписанию PDF).
INSERT INTO room (building_id, room_name, kind)
SELECT b.building_id, r.room_name, r.kind
FROM building AS b
JOIN (
    SELECT 'А-ул.К.Маркса, 68' AS building_name, '232' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'А-ул.К.Маркса, 68' AS building_name, '332' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'А-ул.К.Маркса, 68' AS building_name, '340' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'А-ул.К.Маркса, 68' AS building_name, '340а' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'А-ул.К.Маркса, 68' AS building_name, '409' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Б-ул.К.Маркса, 72' AS building_name, '235' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'В-ул.К.Маркса, 72' AS building_name, '101' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'В-ул.К.Маркса, 72' AS building_name, '115' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'В-ул.К.Маркса, 72' AS building_name, '131' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'В-ул.К.Маркса, 72' AS building_name, '315' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Г-ул.Попова, 10' AS building_name, '207' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Г-ул.Попова, 10' AS building_name, '403' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Д-ул.Сибирский тракт, 12' AS building_name, '311' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Д-ул.Сибирский тракт, 12' AS building_name, '322' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Д-ул.Сибирский тракт, 12' AS building_name, '325' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '101' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '203' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '204' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '206' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '210' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '211' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '302' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '303' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '304' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '305' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '306' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '307' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '402' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '404' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '405' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '406' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '407' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '408' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'З-Зорге' AS building_name, '409' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '202' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '205' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '217' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '404' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '419' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '423' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'К-ул.Толстого, 8/31' AS building_name, '424' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '113' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '115' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '116' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '117' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '119' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '120' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '122' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '124' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '125' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '201' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '202' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '203' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '204' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '205' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '206' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '207' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '208' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '214' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '215' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '216' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '301' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '302' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '303' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '304' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '306' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '307' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '308' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, '309' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, 'Акт.зал' AS room_name, 'classroom' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, 'Спортзал 2' AS room_name, 'gym' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, 'Спортзал 3' AS room_name, 'gym' AS kind
    UNION ALL SELECT 'Деловая 15' AS building_name, 'Спортзал 4' AS room_name, 'gym' AS kind
    UNION ALL SELECT 'Дистант (Moodle)' AS building_name, 'Moodle' AS room_name, 'remote' AS kind
) AS r ON r.building_name = b.building_name
ON DUPLICATE KEY UPDATE
    kind = VALUES(kind);
