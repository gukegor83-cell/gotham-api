# Магазин компьютерных комплектующих

Ветка pc-shop продолжает лабораторную №3. Приложение включает 28 операций магазина и задачу по матрице. Используются Python 3.13 и PostgreSQL с pgcrypto.

## Локальный запуск

Из корня проекта в PowerShell при настроенном доступе к PostgreSQL:

```powershell
uv sync --locked
psql -U postgres -d postgres -v ON_ERROR_STOP=1 -f sql/create-database.sql
$env:PGUSER = 'postgres'
$env:PGDATABASE = 'pc_shop_3nf'
uv run python -m scripts.init_db
uv run uvicorn gotham.main:app
```

Параметры подключения читает libpq, включая pgpass. Можно задать DATABASE_URL вместо PGUSER и PGDATABASE. Для пустой БД скрипт init_db применяет sql/shop_3nf.sql. Повторный запуск сохраняет данные. Прямой вызов SQL для пустой базы: `psql -v ON_ERROR_STOP=1 -d pc_shop_3nf -f sql/shop_3nf.sql`.

Swagger UI — http://127.0.0.1:8000/docs. Готовность БД — /health. Обновление openapi.yaml — `uv run python -m scripts.export`.

## Проверка

Для тестов укажите отдельную пустую базу в DATABASE_URL. Выполните `uv run python -m scripts.init_db`, затем `uv run python -m pytest -q`. Тесты создают записи. Лимит по IP задаёт RATE_LIMIT (по умолчанию 120 обращений к API за 60 секунд, один процесс).

POST /api/v1/auth/login возвращает data.id. Укажите его в X-User-Id защищённых операций. Доступ и подтверждение почты упрощены по учебному ТЗ, используйте только демонстрационные данные.

## Render

Веб-сервис Python из ветки pc-shop. В DATABASE_URL задаётся внутренний адрес PostgreSQL, расположенной в том же регионе. Сборка — `pip install -r requirements.txt`. Старт — `python -m scripts.init_db && uvicorn gotham.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`. Для проверки готовности укажите /health.

