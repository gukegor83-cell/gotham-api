from uuid import UUID

from fastapi import APIRouter
from psycopg.errors import ForeignKeyViolation, RestrictViolation, UniqueViolation

from .access import ADMIN, ROLES, STAFF, Actor, access
from .db import DB, many, one, select_fields, write_row
from .errors import ApiError, found
from .models import HeroInput, HeroPatch


router = APIRouter(tags=["Герои"])
RATINGS = """
    SELECT h.*,
        ROUND(100.0 * COALESCE(SUM(dl.weight) FILTER (
            WHERE r.result = 'SUCCESS' AND i.status_code = 'RESOLVED'
        ), 0) / NULLIF(SUM(dl.weight) FILTER (WHERE r.result IN ('SUCCESS','FAILED')), 0))::int AS rating,
        COUNT(*) FILTER (WHERE r.result IN ('SUCCESS','FAILED')) AS closed_responses,
        COUNT(*) FILTER (WHERE r.result='SUCCESS') AS successful_responses
    FROM heroes h LEFT JOIN responses r ON r.hero_id=h.id
    LEFT JOIN incidents i ON i.id=r.incident_id
    LEFT JOIN danger_levels dl ON dl.code=i.danger_level_code
"""


def save_hero(db, values, item_id=None):
    try:
        return write_row(db, "heroes", values, item_id)
    except UniqueViolation:
        raise ApiError("HERO_ALREADY_EXISTS") from None


def hero_view(row):
    return select_fields(row, "id", "name", "specialization", isAvailable="is_available")


@router.get("/heroes")
@access()
def list_heroes(db: DB, actor: Actor):
    rows = many(db, RATINGS + " GROUP BY h.id ORDER BY h.name, h.id")
    data = [hero_view(row) | {"rating": row["rating"]} for row in rows]
    if actor is None:
        for item in data:
            del item["isAvailable"]
    return {"data": data}


@router.get("/heroes/{heroId}")
@access(*ROLES)
def read_hero(heroId: UUID, db: DB):
    row = one(db, RATINGS + " WHERE h.id=%s GROUP BY h.id", heroId)
    if row is None:
        return {"data": {}}
    return {"data": hero_view(row) | select_fields(
        row, "rating", closedResponses="closed_responses",
        successfulResponses="successful_responses", createdAt="created_at"
    )}


@router.post("/heroes", status_code=201)
@access(*ADMIN)
def add_hero(body: HeroInput, db: DB):
    row = save_hero(db, {
        "name": body.name, "specialization": body.specialization, "is_available": body.isAvailable
    })
    return {"data": hero_view(row) | {"rating": None}}


@router.patch("/heroes/{heroId}")
@access(*STAFF)
def edit_hero(heroId: UUID, body: HeroPatch, db: DB, actor: Actor):
    changes = body.model_dump(exclude_unset=True)
    if actor["role"] == "OPERATOR" and "name" in changes:
        raise ApiError("FORBIDDEN")
    if "isAvailable" in changes:
        changes["is_available"] = changes.pop("isAvailable")
    return {"data": hero_view(found(save_hero(db, changes, heroId)))}


@router.delete("/heroes/{heroId}")
@access(*ADMIN)
def remove_hero(heroId: UUID, db: DB):
    try:
        found(one(db, "DELETE FROM heroes WHERE id=%s RETURNING id", heroId))
    except (ForeignKeyViolation, RestrictViolation):
        raise ApiError("HERO_HAS_RESPONSES") from None
    return {"data": {"deleted": True}}
