from collections import Counter
from uuid import UUID

from fastapi import APIRouter

from .access import ROLES, Actor, access
from .db import DB, many, one, write_row
from .errors import ApiError, found, invalid
from .models import Day, Order, OrderPatch, OrderState, Transition

router = APIRouter(tags=["Заказы"])
TRANSITIONS = {
    "NEW": {"PROCESSING", "CANCELLED"},
    "PROCESSING": {"READY", "CANCELLED"},
    "READY": {"COMPLETED", "CANCELLED"},
}

CONTENTS = """
    o.recipient_name AS "recipientName", o.recipient_phone AS "recipientPhone",
    t.total::text AS total,
    (SELECT jsonb_agg(jsonb_build_object(
        'productId',product_id,'quantity',quantity,'price',unit_price::text,'name',name_at_order
    ) ORDER BY product_id) FROM order_items WHERE order_id=o.id) AS items
"""
ORDERS = f"""
    SELECT o.id, o.buyer_id AS "buyerId", o.status,
           o.created_at AS "createdAt", o.updated_at AS "updatedAt", {CONTENTS}
    FROM orders o JOIN order_totals t ON o.id=t.order_id
"""


def buyer(actor):
    return actor["id"] if actor["role"] == "USER" else None


def check_dates(start, end):
    if start and end and start > end:
        raise invalid("dateTo", "Конечная дата раньше начальной")


def authorize(row, actor):
    if buyer(actor) and actor["id"] != row["buyerId"]:
        raise ApiError("FORBIDDEN")


def lock_order(db, order_id, actor):
    row = found(one(db, """
        SELECT buyer_id AS "buyerId", status FROM orders WHERE id=%s FOR UPDATE
    """, order_id), "ORDER_NOT_FOUND")
    authorize(row, actor)
    return row["status"]


def replace_items(db, order_id, items):
    counts = Counter()
    for item in items:
        counts[item.productId] += item.quantity
    if max(counts.values()) > 10000:
        raise invalid("items", "Количество одного товара превышает 10000")
    products = many(db, """
        SELECT * FROM products WHERE id=ANY(%s) ORDER BY id FOR SHARE
    """, list(counts))
    if len(products) != len(counts):
        raise ApiError("PRODUCT_NOT_FOUND")
    if not all(product["available"] for product in products):
        raise ApiError("PRODUCT_UNAVAILABLE")
    db.execute("DELETE FROM order_items WHERE order_id=%s", (order_id,))
    with db.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO order_items(order_id, product_id, quantity, unit_price, name_at_order)
            VALUES (%s,%s,%s,%s,%s)
        """, [(order_id, p["id"], counts[p["id"]], p["price"], p["name"]) for p in products])


@router.get("/orders")
@access(*ROLES)
def orders(db: DB, actor: Actor, status: OrderState | None = None,
           dateFrom: Day | None = None, dateTo: Day | None = None):
    check_dates(dateFrom, dateTo)
    return {"data": many(db, ORDERS + """
        WHERE buyer_id=coalesce(%s,buyer_id) AND o.status=coalesce(%s,o.status)
          AND (o.created_at AT TIME ZONE 'Europe/Minsk')::date
              BETWEEN coalesce(%s,'-infinity'::date) AND coalesce(%s,'infinity'::date)
        ORDER BY o.created_at DESC,o.id
    """, buyer(actor), status, dateFrom, dateTo)}


@router.get("/orders/{id}")
@access(*ROLES)
def order(id: UUID, db: DB, actor: Actor):
    row = found(one(db, ORDERS + " WHERE o.id=%s", id), "ORDER_NOT_FOUND")
    authorize(row, actor)
    return {"data": row}


@router.post("/orders", status_code=201)
@access("USER")
def create_order(body: Order, db: DB, actor: Actor):
    row = write_row(db, "orders", {
        "buyer_id": actor["id"], "recipient_name": body.recipientName,
        "recipient_phone": body.recipientPhone,
    })
    replace_items(db, row["id"], body.items)
    return order(row["id"], db, actor)


@router.patch("/orders/{id}")
@access(*ROLES)
def update_order(id: UUID, body: OrderPatch, db: DB, actor: Actor):
    state = lock_order(db, id, actor)
    if state not in TRANSITIONS or (buyer(actor) and state != "NEW"):
        raise ApiError("INVALID_STATUS")
    if body.items is not None:
        if not buyer(actor):
            raise ApiError("FORBIDDEN")
        replace_items(db, id, body.items)
    db.execute("""
        UPDATE orders SET recipient_name=coalesce(%s,recipient_name),
                          recipient_phone=coalesce(%s,recipient_phone) WHERE id=%s
    """, (body.recipientName, body.recipientPhone, id))
    return order(id, db, actor)


@router.delete("/orders/{id}")
@access("USER", "ADMIN")
def delete_order(id: UUID, db: DB, actor: Actor):
    if lock_order(db, id, actor) != "NEW":
        raise ApiError("INVALID_STATUS")
    db.execute("DELETE FROM orders WHERE id=%s", (id,))
    return {"data": {"deleted": True}}


@router.patch("/orders/{id}/status")
@access(*ROLES)
def change_status(id: UUID, body: Transition, db: DB, actor: Actor):
    state = lock_order(db, id, actor)
    if buyer(actor) and (state != "NEW" or body.status != "CANCELLED"):
        raise ApiError("INVALID_STATUS")
    if body.status not in TRANSITIONS.get(state, set()):
        raise ApiError("INVALID_STATUS")
    write_row(db, "orders", {"status": body.status}, id)
    return order(id, db, actor)
