import json
from pathlib import Path

from .errors import MESSAGES


CONTRACT = json.loads(Path(__file__).with_name("contract.json").read_text(encoding="utf-8"))


def install_openapi(app, policies):
    original = app.openapi

    def documented_openapi():
        if app.openapi_schema is not None:
            return app.openapi_schema
        document = original()
        schemas = document.setdefault("components", {}).setdefault("schemas", {})
        schemas["IncidentResponse"] = CONTRACT[
            "GET /api/v1/incidents/{incidentId}/responses"
        ]["schema"]["items"]
        for path, methods in document["paths"].items():
            for method, operation in methods.items():
                if not path.startswith("/api/v1/"):
                    continue
                key = f"{method.upper()} {path}"
                contract = CONTRACT.get(key)
                responses = operation["responses"]
                if contract:
                    operation["summary"] = contract["summary"]
                    operation["description"] = contract["description"] + (
                        "\n\nДоступ — " + contract["access"] + "."
                    )
                    success = "201" if "201" in responses else "200"
                    responses[success]["content"] = {"application/json": {"schema": {
                        "type": "object", "required": ["data"],
                        "properties": {"data": contract["schema"]},
                    }}}
                    roles, _ = policies[key]
                    operation.setdefault("parameters", []).append({
                        "in": "header", "name": "X-User-Id", "required": bool(roles),
                        "schema": {"type": "string", "format": "uuid"},
                        "description": "ID вошедшей учётной записи в учебной схеме авторизации.",
                    })
                removed = responses.pop("422", None)
                errors = {"429": {"RATE_LIMITED": "Превышен лимит запросов"}}
                if removed:
                    errors["400"] = {"VALIDATION_ERROR": "Неверные параметры запроса"}
                if contract:
                    errors.update(contract["errors"])
                for status, codes in errors.items():
                    responses[status] = error_response(status, codes)
        return document

    app.openapi = documented_openapi


def error_response(status, codes):
    properties = {
        "code": {"type": "string", "enum": list(codes)},
        "message": {"type": "string"},
        "details": {"type": "array", "items": {
            "type": "object", "required": ["field", "message"],
            "properties": {"field": {"type": "string"}, "message": {"type": "string"}},
        }},
    }
    response = {
        "description": ". ".join(codes.values()),
        "content": {"application/json": {
            "schema": {"type": "object", "required": ["error"], "properties": {
                "error": {"type": "object", "required": ["code", "message"], "properties": properties},
            }},
            "examples": {
                code: {"summary": description, "value": {"error": {
                    "code": code, "message": MESSAGES[code][1],
                    **({"details": [{"field": "body", "message": description}]} if status == "400" else {}),
                }}}
                for code, description in codes.items()
            },
        }},
    }
    if status == "429":
        response["headers"] = {"Retry-After": {"schema": {"type": "integer"}, "description": "Секунд до повторного запроса"}}
    return response
