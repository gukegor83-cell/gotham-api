from uuid import UUID

from fastapi import APIRouter
from psycopg.errors import UniqueViolation

from .access import ROLES, STAFF, Actor, access
from .db import DB, many, one, select_fields, write_row
from .errors import ApiError, found, invalid
from .models import Assignment, Code, IncidentInput, IncidentPatch, IncidentStatus, ResponsePatch


router = APIRouter(tags=["Происшествия и отклики"])
TRANSITIONS = {
    "NEW": {"IN_PROGRESS", "REJECTED"},
    "IN_PROGRESS": {"HERO_ON_SITE", "REJECTED"},
    "HERO_ON_SITE": {"RESOLVED"},
}


def validate_code(db, field, code):
    if field == "status":
        row = one(db, "SELECT code FROM incident_statuses WHERE code=%s", code)
    else:
        row = one(db, "SELECT code FROM danger_levels WHERE code=%s", code)
    if row is None:
        raise invalid(field, "Неизвестный код справочника.")


def incident_summary(row):
    return select_fields(
        row, "id", "title", "district", dangerLevel="danger_level_code",
        status="status_code", createdAt="created_at"
    )


def incident(db, incident_id, *, locked=False):
    query = "SELECT * FROM incidents WHERE id=%s"
    return one(db, query + (" FOR UPDATE" if locked else ""), incident_id)


def ensure_editable(row, actor):
    if actor["role"] == "USER":
        if row["created_by"] != actor["id"]:
            raise ApiError("FORBIDDEN")
        if row["status_code"] != "NEW":
            raise ApiError("INCIDENT_LOCKED")


def response_view(row, hero_id, hero_name):
    return select_fields(
        row, "id", "result", "report", assignedAt="assigned_at", finishedAt="finished_at"
    ) | {"hero": {"id": hero_id, "name": hero_name}}


def responses(db, incident_id):
    rows = many(db, """
        SELECT r.*, h.name AS hero_name FROM responses r
        JOIN heroes h ON h.id=r.hero_id WHERE r.incident_id=%s ORDER BY r.assigned_at, r.id
    """, incident_id)
    return [response_view(row, row["hero_id"], row["hero_name"]) for row in rows]


@router.get("/incident-statuses", tags=["Справочники"])
@access()
def list_statuses(db: DB):
    return {"data": many(db, 'SELECT code,title,sort_order AS "sortOrder" FROM incident_statuses ORDER BY sort_order')}


@router.get("/danger-levels", tags=["Справочники"])
@access()
def list_danger_levels(db: DB):
    return {"data": many(db, 'SELECT code,title,weight,sort_order AS "sortOrder" FROM danger_levels ORDER BY sort_order')}


@router.get("/incidents")
@access()
def list_incidents(db: DB, status: Code | None = None, dangerLevel: Code | None = None):
    for field, value in (("status", status), ("dangerLevel", dangerLevel)):
        if value is not None:
            validate_code(db, field, value)
    rows = many(db, """
        SELECT * FROM incidents WHERE (%s::text IS NULL OR status_code=%s)
        AND (%s::text IS NULL OR danger_level_code=%s) ORDER BY created_at DESC, id
    """, status, status, dangerLevel, dangerLevel)
    return {"data": [incident_summary(row) for row in rows]}


@router.get("/incidents/{incidentId}")
@access(*ROLES)
def read_incident(incidentId: UUID, db: DB):
    row = incident(db, incidentId)
    if row is None:
        return {"data": {}}
    return {"data": incident_summary(row) | select_fields(
        row, "description", createdBy="created_by", resolvedAt="resolved_at"
    ) | {"responses": responses(db, incidentId)}}


@router.post("/incidents", status_code=201)
@access(*ROLES)
def add_incident(body: IncidentInput, db: DB, actor: Actor):
    validate_code(db, "dangerLevel", body.dangerLevel)
    row = write_row(db, "incidents", {
        "title": body.title, "description": body.description, "district": body.district,
        "danger_level_code": body.dangerLevel, "created_by": actor["id"]
    })
    return {"data": incident_summary(row)}


@router.patch("/incidents/{incidentId}")
@access(*ROLES)
def edit_incident(incidentId: UUID, body: IncidentPatch, db: DB, actor: Actor):
    ensure_editable(found(incident(db, incidentId, locked=True)), actor)
    changes = body.model_dump(exclude_unset=True)
    if "dangerLevel" in changes:
        level = changes.pop("dangerLevel")
        validate_code(db, "dangerLevel", level)
        changes["danger_level_code"] = level
    row = write_row(db, "incidents", changes, incidentId)
    return {"data": select_fields(
        row, "id", "title", "description", "district", status="status_code",
        dangerLevel="danger_level_code", updatedAt="updated_at"
    )}


@router.delete("/incidents/{incidentId}")
@access("USER", "ADMIN")
def remove_incident(incidentId: UUID, db: DB, actor: Actor):
    ensure_editable(found(incident(db, incidentId, locked=True)), actor)
    db.execute("DELETE FROM incidents WHERE id=%s", (incidentId,))
    return {"data": {"deleted": True}}


@router.patch("/incidents/{incidentId}/status")
@access(*STAFF)
def change_status(incidentId: UUID, body: IncidentStatus, db: DB):
    row = found(incident(db, incidentId, locked=True))
    validate_code(db, "status", body.status)
    if body.status not in TRANSITIONS.get(row["status_code"], set()):
        raise ApiError("INVALID_STATUS_TRANSITION")
    if body.status in ("HERO_ON_SITE", "RESOLVED") and not one(
        db, "SELECT id FROM responses WHERE incident_id=%s LIMIT 1", incidentId
    ):
        raise ApiError("NO_HERO_ASSIGNED")
    updated = one(db, """
        UPDATE incidents SET status_code=%s,
            resolved_at=CASE WHEN %s='RESOLVED' THEN now() END WHERE id=%s RETURNING *
    """, body.status, body.status, incidentId)
    return {"data": select_fields(updated, "id", status="status_code", resolvedAt="resolved_at")}


@router.get("/incidents/{incidentId}/responses")
@access(*ROLES)
def list_responses(incidentId: UUID, db: DB):
    found(incident(db, incidentId))
    return {"data": responses(db, incidentId)}


@router.post("/incidents/{incidentId}/responses", status_code=201)
@access(*STAFF)
def assign_hero(incidentId: UUID, body: Assignment, db: DB):
    row = found(incident(db, incidentId, locked=True))
    hero = found(one(db, "SELECT * FROM heroes WHERE id=%s FOR UPDATE", body.heroId))
    if row["status_code"] in ("RESOLVED", "REJECTED"):
        raise ApiError("INCIDENT_CLOSED")
    if not hero["is_available"]:
        raise ApiError("HERO_UNAVAILABLE")
    try:
        assignment = write_row(db, "responses", {
            "incident_id": incidentId, "hero_id": body.heroId, "report": body.report
        })
    except UniqueViolation:
        raise ApiError("HERO_ALREADY_ASSIGNED") from None
    return {"data": response_view(assignment, hero["id"], hero["name"])}


@router.patch("/incidents/{incidentId}/responses/{responseId}")
@access(*STAFF)
def edit_response(incidentId: UUID, responseId: UUID, body: ResponsePatch, db: DB):
    old = found(one(db, "SELECT * FROM responses WHERE id=%s AND incident_id=%s FOR UPDATE", responseId, incidentId))
    changes = body.model_dump(exclude_unset=True)
    if "result" in changes:
        changes["finished_at"] = None
        if changes["result"] != "IN_PROGRESS":
            changes["finished_at"] = old["finished_at"] or one(db, "SELECT now() AS time")["time"]
    row = write_row(db, "responses", changes, responseId)
    return {"data": select_fields(row, "id", "result", "report", finishedAt="finished_at")}


@router.delete("/incidents/{incidentId}/responses/{responseId}")
@access(*STAFF)
def remove_response(incidentId: UUID, responseId: UUID, db: DB):
    found(incident(db, incidentId, locked=True))
    found(one(db, "DELETE FROM responses WHERE id=%s AND incident_id=%s RETURNING id", responseId, incidentId))
    return {"data": {"deleted": True}}
