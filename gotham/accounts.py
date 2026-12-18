from uuid import UUID

from fastapi import APIRouter
from psycopg.errors import UniqueViolation

from .access import ADMIN, ROLES, Actor, access, check_password, encode_password
from .db import DB, many, one, select_fields, write_row
from .errors import ApiError, found
from .models import EmailInput, Login, OperatorPatch, PasswordReset, Registration


router = APIRouter(tags=["Учётные записи"])


def profile(row, *extra, **aliases):
    return select_fields(row, "id", "email", "role", "phone", *extra, fullName="full_name", **aliases)


def account_by_email(db, email, *, locked=False):
    query = "SELECT * FROM accounts WHERE email=%s"
    return one(db, query + (" FOR UPDATE" if locked else ""), email)


def account_by_id(db, user_id, *, locked=False):
    query = "SELECT * FROM accounts WHERE id=%s"
    return one(db, query + (" FOR UPDATE" if locked else ""), user_id)


def operator(db, user_id):
    row = account_by_id(db, user_id, locked=True)
    return found(row if row and row["role"] == "OPERATOR" else None, "OPERATOR_NOT_FOUND")


def full_profile(row):
    return profile(row, emailConfirmed="email_confirmed", isBlocked="is_blocked",
                   createdAt="created_at", updatedAt="updated_at")


def save_account(db, values, item_id=None):
    try:
        return write_row(db, "accounts", values, item_id)
    except UniqueViolation:
        raise ApiError("EMAIL_ALREADY_EXISTS") from None


def create_account(db, body, role):
    return save_account(db, {
        "email": body.email, "password_hash": encode_password(body.password),
        "full_name": body.fullName, "role": role, "phone": body.phone,
    })


@router.post("/auth/login")
@access(guest_only=True)
def login(body: Login, db: DB):
    row = account_by_email(db, body.email, locked=True)
    if not row or not check_password(body.password, row["password_hash"]):
        raise ApiError("INVALID_CREDENTIALS")
    if row["is_blocked"]:
        raise ApiError("ACCOUNT_BLOCKED")
    if not row["email_confirmed"]:
        raise ApiError("EMAIL_NOT_CONFIRMED")
    write_row(db, "accounts", {"is_logged_in": True}, row["id"])
    return {"data": profile(row)}


@router.post("/auth/register", status_code=201)
@access(guest_only=True)
def register(body: Registration, db: DB):
    row = create_account(db, body, "USER")
    return {"data": select_fields(row, "email", accountId="id")}


@router.post("/auth/confirm-email")
@access(guest_only=True)
def confirm_email(body: EmailInput, db: DB):
    row = account_by_email(db, body.email, locked=True)
    if not row:
        raise ApiError("ACCOUNT_NOT_FOUND")
    if row["email_confirmed"]:
        raise ApiError("EMAIL_ALREADY_CONFIRMED")
    write_row(db, "accounts", {"email_confirmed": True}, row["id"])
    return {"data": {"emailConfirmed": True}}


@router.post("/auth/password-reset")
@access(guest_only=True)
def reset_password(body: PasswordReset, db: DB):
    row = account_by_email(db, body.email, locked=True)
    if not row:
        raise ApiError("ACCOUNT_NOT_FOUND")
    if not row["email_confirmed"]:
        raise ApiError("EMAIL_NOT_CONFIRMED")
    write_row(db, "accounts", {
        "password_hash": encode_password(body.newPassword), "is_logged_in": False
    }, row["id"])
    return {"data": {"passwordChanged": True}}


@router.get("/account")
@access(*ROLES)
def account(db: DB, actor: Actor):
    return {"data": full_profile(found(account_by_id(db, actor["id"]), "UNAUTHORIZED"))}


@router.post("/auth/logout")
@access(*ROLES)
def logout(db: DB, actor: Actor):
    row = account_by_id(db, actor["id"], locked=True)
    if not row or not row["is_logged_in"]:
        raise ApiError("UNAUTHORIZED")
    write_row(db, "accounts", {"is_logged_in": False}, actor["id"])
    return {"data": {"loggedOut": True}}


@router.get("/operators")
@access(*ADMIN)
def operators(db: DB):
    rows = many(db, "SELECT * FROM accounts WHERE role='OPERATOR' ORDER BY email")
    return {"data": [full_profile(row) for row in rows]}


@router.get("/operators/{id}")
@access(*ADMIN)
def read_operator(id: UUID, db: DB):
    return {"data": full_profile(operator(db, id))}


@router.post("/operators", status_code=201)
@access(*ADMIN)
def add_operator(body: Registration, db: DB):
    return {"data": full_profile(create_account(db, body, "OPERATOR"))}


@router.patch("/operators/{id}")
@access(*ADMIN)
def update_operator(id: UUID, body: OperatorPatch, db: DB):
    operator(db, id)
    changes = body.model_dump(exclude_unset=True)
    if "fullName" in changes:
        changes["full_name"] = changes.pop("fullName")
    if "isBlocked" in changes:
        changes["is_blocked"] = changes.pop("isBlocked")
        if changes["is_blocked"]:
            changes["is_logged_in"] = False
    return {"data": full_profile(save_account(db, changes, id))}
