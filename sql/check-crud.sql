BEGIN;
SET LOCAL search_path TO gotham, public;

-- INSERT
INSERT INTO heroes (name, specialization)
VALUES ('ЛР5: временная запись', 'Проверка CRUD')
RETURNING id, name, is_available;

-- SELECT
SELECT name, specialization FROM heroes WHERE name = 'ЛР5: временная запись';

-- UPDATE
UPDATE heroes SET is_available = false WHERE name = 'ЛР5: временная запись'
RETURNING name, is_available;

-- DELETE
DELETE FROM heroes WHERE name = 'ЛР5: временная запись'
RETURNING name;

SELECT COUNT(*) AS remaining FROM heroes WHERE name = 'ЛР5: временная запись';
ROLLBACK;
