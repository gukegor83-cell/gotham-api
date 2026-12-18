"""Install the schema atomically on an empty shop database."""
from pathlib import Path
from gotham.db import connect


def main():
    with connect() as db:
        db.autocommit = True
        db.execute("SELECT pg_advisory_lock(252017)")
        if db.execute("SELECT to_regclass('shop.accounts') AS name").fetchone()["name"] is None:
            sql = Path(__file__).parents[1] / "sql" / "shop_3nf.sql"
            db.execute(sql.read_text(encoding="utf-8"))
        db.execute("SELECT 1 FROM shop.invoice_details LIMIT 1")


if __name__ == "__main__":
    main()
