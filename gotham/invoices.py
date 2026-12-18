from uuid import UUID

from fastapi import APIRouter
from psycopg.errors import UniqueViolation

from .access import ADMIN, ROLES, STAFF, Actor, access
from .db import DB, many, one, write_row
from .errors import ApiError, found
from .models import Cancellation, Day, Invoice, InvoicePatch, InvoiceState, Short
from .orders import CONTENTS, buyer, check_dates, lock_order

router = APIRouter(tags=["Накладные"])
INVOICES = f"""
    SELECT o.buyer_id, i.id, i.order_id AS "orderId", i.number, i.invoice_date AS date,
           i.status, i.cancel_reason AS "cancelReason", i.created_at AS "createdAt",
           i.updated_at AS "updatedAt", {CONTENTS}
    FROM invoices i JOIN orders o ON i.order_id=o.id
    JOIN order_totals t ON o.id=t.order_id
"""


def lock_invoice(db, invoice_id, expected):
    row = found(one(db, "SELECT * FROM invoices WHERE id=%s FOR UPDATE", invoice_id),
                "INVOICE_NOT_FOUND")
    if row["status"] != expected:
        raise ApiError("INVALID_STATUS")
    return row


def save_invoice(db, values, invoice_id=None):
    try:
        return write_row(db, "invoices", values, invoice_id)
    except UniqueViolation as exc:
        if exc.diag.constraint_name == "invoices_order_id_key":
            raise ApiError("INVOICE_ALREADY_EXISTS") from None
        raise ApiError("INVOICE_NUMBER_EXISTS") from None


@router.get("/invoices")
@access(*ROLES)
def invoices(db: DB, actor: Actor, status: InvoiceState | None = None,
             number: Short | None = None, orderId: UUID | None = None,
             dateFrom: Day | None = None, dateTo: Day | None = None):
    check_dates(dateFrom, dateTo)
    rows = many(db, INVOICES + """
        WHERE (%s::uuid IS NULL OR (o.buyer_id=%s AND i.status='ISSUED'))
          AND i.status=coalesce(%s,i.status) AND i.number=coalesce(%s,i.number)
          AND i.order_id=coalesce(%s,i.order_id)
          AND i.invoice_date BETWEEN coalesce(%s,'-infinity'::date) AND coalesce(%s,'infinity'::date)
        ORDER BY i.invoice_date DESC,i.number
    """, buyer(actor), buyer(actor), status, number, orderId, dateFrom, dateTo)
    for row in rows:
        del row["buyer_id"]
    return {"data": rows}


@router.get("/invoices/{id}")
@access(*ROLES)
def invoice(id: UUID, db: DB, actor: Actor):
    row = found(one(db, INVOICES
                    + " WHERE i.id=%s", id), "INVOICE_NOT_FOUND")
    owner = row.pop("buyer_id")
    if buyer(actor) and (owner != actor["id"] or row["status"] != "ISSUED"):
        raise ApiError("FORBIDDEN")
    return {"data": row}


@router.post("/invoices", status_code=201)
@access(*STAFF)
def create_invoice(body: Invoice, db: DB, actor: Actor):
    if lock_order(db, body.orderId, actor) != "COMPLETED":
        raise ApiError("INVALID_STATUS")
    row = save_invoice(db, {"number": body.number, "order_id": body.orderId, "invoice_date": body.date})
    return invoice(row["id"], db, actor)


@router.patch("/invoices/{id}")
@access(*STAFF)
def edit_invoice(id: UUID, body: InvoicePatch, db: DB, actor: Actor):
    lock_invoice(db, id, "DRAFT")
    changes = body.model_dump(exclude_unset=True)
    if "date" in changes:
        changes["invoice_date"] = changes.pop("date")
    save_invoice(db, changes, id)
    return invoice(id, db, actor)


@router.delete("/invoices/{id}")
@access(*ADMIN)
def delete_invoice(id: UUID, db: DB):
    lock_invoice(db, id, "DRAFT")
    db.execute("DELETE FROM invoices WHERE id=%s", (id,))
    return {"data": {"deleted": True}}


@router.post("/invoices/{id}/issue")
@access(*STAFF)
def issue(id: UUID, db: DB, actor: Actor):
    row = lock_invoice(db, id, "DRAFT")
    if lock_order(db, row["order_id"], actor) != "COMPLETED":
        raise ApiError("INVALID_STATUS")
    save_invoice(db, {"status": "ISSUED"}, id)
    return invoice(id, db, actor)


@router.post("/invoices/{id}/cancel")
@access(*ADMIN)
def cancel(id: UUID, body: Cancellation, db: DB, actor: Actor):
    lock_invoice(db, id, "ISSUED")
    save_invoice(db, {"status": "CANCELLED", "cancel_reason": body.reason}, id)
    return invoice(id, db, actor)
