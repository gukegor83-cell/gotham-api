import os
from collections.abc import Iterator
from typing import Annotated

import psycopg
from fastapi import Depends
from psycopg import Connection, sql
from psycopg.rows import dict_row


def connect():
    return psycopg.connect(
        os.getenv("DATABASE_URL", ""),
        row_factory=dict_row,
        options="-c search_path=gotham,public -c timezone=UTC",
    )


def connection() -> Iterator[Connection]:
    with connect() as db:
        yield db


DB = Annotated[Connection, Depends(connection, scope="function")]


def one(db, query, *params):
    return db.execute(query, params).fetchone()


def many(db, query, *params):
    return db.execute(query, params).fetchall()


def write_row(db, table, values, item_id=None):
    columns = list(map(sql.Identifier, values))
    identifiers = sql.SQL(", ").join(columns)
    placeholders = sql.SQL(", ").join([sql.Placeholder()] * len(columns))
    if item_id is None:
        query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
            sql.Identifier(table), identifiers, placeholders
        )
        return one(db, query, *values.values())
    assignments = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(column) for column in columns
    )
    query = sql.SQL("UPDATE {} SET {} WHERE id = %s RETURNING *").format(
        sql.Identifier(table), assignments
    )
    return one(db, query, *values.values(), item_id)


def select_fields(row, *fields, **aliases):
    return {key: row[key] for key in fields} | {key: row[column] for key, column in aliases.items()}
