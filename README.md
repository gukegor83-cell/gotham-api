# Готэм: база происшествий и героев

Вариант темы 137. Лабораторные работы №3–6. Вариант прикладной задачи №3 — 11.

## Локальный запуск с Docker Compose

1. Скопируйте `.env.example` в `.env` и задайте пароль пользователя PostgreSQL.
2. Выполните `docker compose up --build -d`.
3. Откройте [Swagger UI](http://127.0.0.1:8000/docs) или [список происшествий](http://127.0.0.1:8000/api/v1/incidents).
4. Проверка готовности — [GET /health](http://127.0.0.1:8000/health).
5. Остановка — `docker compose down`. Инициализация из SQL выполняется только при первом запуске с пустым томом.

Для выполнения CRUD-проверки из PowerShell:

```powershell
Get-Content -Raw -Encoding utf8 sql/check-crud.sql | docker compose exec -T db psql -U gotham -d gotham -v ON_ERROR_STOP=1
```

Контракт из лабораторной №2 использует учебный заголовок X-User-Id и имитацию подтверждения email и восстановления пароля. Демонстрационные учётные записи и данную схему допускается использовать в изолированном окружении. Для публикации сервиса потребуется полноценная схема аутентификации. PostgreSQL доступен контейнерам по внутренней сети, HTTP-порт привязан к 127.0.0.1.

## Локальный запуск без Docker

Нужны Python 3.13, uv и PostgreSQL. Выполните скрипты в новой учебной базе. У пользователя PostgreSQL должны быть права на создание базы или схемы.

```powershell
psql -d postgres -v ON_ERROR_STOP=1 -f sql/create-database.sql
psql -d gotham -v ON_ERROR_STOP=1 -f sql/01-schema.sql -f sql/02-seed.sql
uv sync --locked --python 3.13
$env:DATABASE_URL = "postgresql://USER:PASSWORD@127.0.0.1:5432/gotham"
uv run --locked uvicorn gotham.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Конкретные параметры подключения зависят от установленного PostgreSQL. При необходимости передайте параметры через переменные `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, `PGPASSWORD`.

## Лабораторная №3

`POST /api/v1/matrix/off-diagonal-sum`

```json
{"matrix":[[1,2,3],[4,5,6],[7,8,9]]}
```

Ответ `200 OK`: `{"data":{"sum":20}}`. Отдельное подключение к БД для этого метода не требуется. Чтобы запустить исходную версию №3, используйте первый коммит. Список локальных коммитов — `git log --oneline --reverse`.

## Лабораторная №4

OpenAPI-файл описывает 29 операций проекта и отдельную задачу №3. Обновление документации — `uv run --locked python -m scripts.export_openapi`.

Демонстрационные учётные записи:

| Роль | Email | Пароль |
| --- | --- | --- |
| Администратор | admin@gotham.example | Admin12345! |
| Оператор | operator1@gotham.example | Operator123! |
| Пользователь | novikova@gotham.example | User12345! |

Войдите через `POST /api/v1/auth/login`, возьмите `data.id` и передайте его в заголовке `X-User-Id` защищённых запросов. Переменная `RATE_LIMIT` задаёт лимит запросов на IP за одну минуту. Значение по умолчанию — 120.

## Лабораторная №6

Полная проверка — `uv run --locked python -m pytest -v`. Задайте `DATABASE_URL` с адресом отдельной учебной базы, заполненной `sql/02-seed.sql`. Тесты создают учебные записи. Для проверки только матричного задания можно использовать `-k matrix`.

В Postman импортируйте `tests/Gotham.postman_collection.json`, запустите API и прогоните коллекцию с первого запроса. Она содержит примеры позитивных и негативных запросов и проверку доступа. Переменная `baseUrl` по умолчанию указывает на локальный API.
