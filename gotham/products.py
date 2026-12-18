from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter
from psycopg.errors import ForeignKeyViolation, RestrictViolation, UniqueViolation

from .access import ADMIN, STAFF, access
from .db import DB, many, one, write_row
from .errors import ApiError, found, invalid
from .models import Cost, Name, Product, ProductPatch, Title

router = APIRouter(tags=["Товары"])
CATALOG = """
    SELECT p.id, sku, name, category, manufacturer, price::text, available,
           created_at AS "createdAt", updated_at AS "updatedAt",
           COALESCE((SELECT jsonb_object_agg(spec_name, coalesce(to_jsonb(int_value), to_jsonb(text_value)))
                     FROM product_specs WHERE product_id=p.id), '{}'::jsonb) AS characteristics
    FROM products p
"""


@router.get("/products")
@access()
def products(db: DB, search: Title | None = None, category: Name | None = None,
             manufacturer: Name | None = None, minPrice: Cost | None = None,
             maxPrice: Cost | None = None, available: bool | None = None):
    if minPrice and maxPrice and Decimal(minPrice) > Decimal(maxPrice):
        raise invalid("maxPrice", "Верхняя граница меньше нижней")
    filters = [
        ("strpos(lower(name), lower(%s)) > 0", search),
        ("category=%s", category), ("manufacturer=%s", manufacturer),
        ("price >= %s::numeric", minPrice), ("price <= %s::numeric", maxPrice),
        ("available=%s", available),
    ]
    conditions = [expr for expr, value in filters if value is not None]
    params = [value for _, value in filters if value is not None]
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return {"data": many(db, CATALOG + where + " ORDER BY sku", *params)}


@router.get("/products/{id}")
@access()
def product(id: UUID, db: DB):
    return {"data": found(one(db, CATALOG + " WHERE id=%s", id), "PRODUCT_NOT_FOUND")}


def save_product(db, body, item_id=None):
    changes = body.model_dump(exclude_unset=True)
    specs = changes.pop("characteristics", None)
    if not changes:
        changes["updated_at"] = one(db, "SELECT now() AS stamp")["stamp"]
    try:
        row = found(write_row(db, "products", changes, item_id), "PRODUCT_NOT_FOUND")
    except UniqueViolation:
        raise ApiError("SKU_ALREADY_EXISTS") from None
    if specs is not None:
        db.execute("DELETE FROM product_specs WHERE product_id=%s", (row["id"],))
        for key, value in specs.items():
            db.execute("INSERT INTO product_specs VALUES (%s,%s,%s,%s)", (
                row["id"], key, value if isinstance(value, str) else None,
                value if isinstance(value, int) else None,
            ))
    return product(row["id"], db)


@router.post("/products", status_code=201)
@access(*STAFF)
def create_product(body: Product, db: DB):
    return save_product(db, body)


@router.patch("/products/{id}")
@access(*STAFF)
def edit_product(id: UUID, body: ProductPatch, db: DB):
    return save_product(db, body, id)


@router.delete("/products/{id}")
@access(*ADMIN)
def delete_product(id: UUID, db: DB):
    try:
        found(one(db, "DELETE FROM products WHERE id=%s RETURNING id", id), "PRODUCT_NOT_FOUND")
    except (ForeignKeyViolation, RestrictViolation):
        raise ApiError("PRODUCT_IN_USE") from None
    return {"data": {"deleted": True}}
