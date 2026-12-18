# Перенос проекта на другой компьютер и демонстрация

## Что понадобится

- MySQL Server 8.0+ (проверено на 9.7), локально пользователь `root` без пароля.
- MySQL Workbench 8.0 CE — для показа запросов.
- Python 3.10+ — только для варианта Б (полная пересборка из исходников).
- Вся папка проекта (включая `.git`, `backups/` и `data/ktk_journal_dump.sql`).
  Исходная папка `ОПБД/` в Git не входит и для варианта А не нужна.

## Вариант А. Быстрый показ (рекомендуется)

Подходит, если нужно показать готовую базу со всеми данными.

1. Скопируйте папку проекта на другой компьютер (флешка, облако, сеть).
2. Запустите MySQL Server.
3. Восстановите дамп базы `ktk_journal` из PowerShell в корне проекта:

   ```powershell
   cmd /c '"C:\Program Files\MySQL\MySQL Server 9.7\bin\mysql.exe" -uroot --default-character-set=utf8mb4 < data\ktk_journal_dump.sql'
   ```

   Если MySQL установлен в другую папку — подставьте свой путь к `mysql.exe`.
   Если у `root` задан пароль — добавьте `-p` и введите его.

   Дамп уже содержит структуру, триггеры и все данные: 16 специальностей,
   73 группы, 161 студента, 800 дисциплин, 96 преподавателей, 16 корпусов,
   74 аудитории, 4814 строк расписания в staging, 4712 занятий, 5301 связь
   `lesson_group`, 6920 строк `current_grade` (2443 числовые оценки),
   369 записей `import_error`.

4. Проверьте, что база восстановилась:

   ```powershell
   & "C:\Program Files\MySQL\MySQL Server 9.7\bin\mysql.exe" -uroot --default-character-set=utf8mb4 -t ktk_journal -e "SELECT COUNT(*) AS students FROM student; SELECT COUNT(*) AS lessons FROM lesson; SELECT COUNT(*) AS grades FROM current_grade;"
   ```

5. Откройте MySQL Workbench → подключение к `localhost` → база `ktk_journal`.
   Показывайте запросы из `sql/04_queries.sql`:
   - расписание группы на дату/неделю (`@group_name`, `@date_from`, `@date_to`);
   - полное расписание всех групп и выбранной группы за семестр;
   - список групп, студентов по группам и зачётки студентов по группам;
   - преподаватели со стажем в формате `N л. M мес.`;
   - расписание преподавателя и всех преподавателей;
   - журнал группы по дисциплине и журналы преподавателей ИТ;
   - сводка ошибок импорта.

6. Тест триггеров: `sql/07_trigger_rejection_tests.sql` (подставьте реальные ID)
   или в Workbench выполните:

   ```sql
   START TRANSACTION;
   INSERT INTO lesson (semester_id, discipline_id, lesson_date)
   VALUES (1, 5, '2027-01-01');
   ROLLBACK;
   ```

   Ожидается ошибка 1644 «Дата занятия вне границ семестра».

## Вариант Б. Полная пересборка из исходников

Нужна, если кроме показа требуется заново загрузить данные из `ОПБД/`.

1. Скопируйте также папку `ОПБД/` (она не хранится в Git).
2. Установите зависимости:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Если пароль MySQL не пустой, задайте переменные окружения:

   ```powershell
   $env:KTK_DB_HOST = '127.0.0.1'
   $env:KTK_DB_PORT = '3306'
   $env:KTK_DB_USER = 'root'
   $env:KTK_DB_PASSWORD = ''
   $env:KTK_DB_NAME = 'ktk_journal'
   ```

4. В MySQL Workbench или через `mysql.exe` выполните SQL по порядку:

   ```text
   sql/01_schema.sql
   sql/02_seed.sql
   sql/03_triggers.sql
   sql/10_reference.sql
   sql/13_buildings_rooms.sql
   sql/14_full_schedule.sql
   ```

5. Загрузите staging и основные таблицы (из корня проекта):

   ```powershell
   python import/import_schedule_pdf.py "ОПБД/Расписание"
   python import/import_teachers.py "ОПБД/Преподы/Преподы.txt"
   python import/import_curriculum.py "ОПБД/Ucheb_plan_2025_KTK"

   python import/import_students.py "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx"
   python import/import_students.py "ОПБД/Оценки/операционные системы и среды.xlsx"
   python import/import_students.py "ОПБД/Оценки/ОП.08 ОПБД.xlsx"
   python import/reconcile_students.py
   python import/promote_students.py

   python import/import_journal.py "ОПБД/Оценки/Архетиктура аппаратных средств.xlsx"
   python import/import_journal.py "ОПБД/Оценки/операционные системы и среды.xlsx"
   python import/import_journal.py "ОПБД/Оценки/ОП.08 ОПБД.xlsx"
   python import/import_journal.py "ОПБД/Оценки/оап.xlsx" --discipline "ОП.04 Алгоритмизация"
   python import/promote_journal.py

   python import/promote_schedule_full.py
   ```

   Важно: при полной пересборке с нуля `promote_journal.py` упрётся в строгий
   триггер «одна числовая оценка в день» на 116 студенто-днях, где в исходных
   журналах есть оценки по двум дисциплинам за одну дату (это описано в
   README, раздел «Известные ограничения»). Для показа используйте вариант А
   с дампом; при необходимости полной пересборки эти 116 строк загружаются из
   дампа или после временного отключения триггера с последующим включением.

6. Проверка и запросы: `sql/05_validation.sql`, `sql/04_queries.sql`.

## Как показывать проект

1. Показать структуру БД в MySQL Workbench: 20 таблиц, ключи и связи.
2. Показать заполненные данные: 16 специальностей, 73 группы (все из
   расписания), 161 студент шести групп, 800 дисциплин, 96 преподавателей,
   16 корпусов, 74 аудитории, 4712 занятий, 5301 связь с группами, 6920
   отметок (2443 оценки).
3. Выполнить запросы из `sql/04_queries.sql`: расписание группы и всех групп,
   списки студентов, зачётки, преподаватели со стажем, расписание
   преподавателя, журналы.
4. Показать, что триггеры отклоняют нарушения (`sql/07_trigger_rejection_tests.sql`,
   а также результат по дисциплине без формы аттестации).
5. Показать `sql/05_validation.sql`: 0 оценок вне 2–5, 0 нарушений формы
   аттестации, 0 сирот, покрытие всех 73 групп расписанием, отчёт по
   `import_error`, 116 унаследованных конфликтов «одна оценка в день»,
   информационные списки занятий без отдельных атрибутов и дисциплин без
   формы аттестации.
6. Показать историю коммитов: `git log --oneline`.
