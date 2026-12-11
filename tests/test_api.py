import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from gotham.main import create_app


API = "/api/v1"
ADMIN_EMAIL = "admin@gotham.example"
OPERATOR_EMAIL = "operator1@gotham.example"
USER_EMAIL = "novikova@gotham.example"
USER_ID = "11111111-1111-4111-8111-111111111104"
INCIDENT_ID = "33333333-3333-4333-8333-333333333302"
HERO_ID = "22222222-2222-4222-8222-222222222201"
MATRIX_PATH = "/matrix/off-diagonal-sum"


def auth(user_id):
    return {"X-User-Id": user_id}


class APIClient:
    def __init__(self, client):
        self.client = client
        self.openapi = client.get("/openapi.json").json()
        self.routes = self.openapi["paths"]
        self.covered = set()
        self.evidence = []

    def request(self, method, path, status=200, *, payload=None, headers=None, code=None, route=None):
        response = self.client.request(method, API + path, json=payload, headers=headers)
        actual = response.json()
        assert response.status_code == status, (method, path, response.status_code, actual)
        candidate = API + (route or path.split("?")[0])
        if candidate in self.routes:
            operation = self.routes[candidate][method.lower()]
            specification = operation["responses"][str(status)]["content"]["application/json"]["schema"]
            resolved = {"components": self.openapi["components"], **specification}
            Draft202012Validator(resolved).validate(actual)
            if status < 300:
                self.covered.add((method, candidate))
        if code:
            assert actual["error"]["code"] == code
        safe_payload = dict(payload) if isinstance(payload, dict) else payload
        if isinstance(safe_payload, dict):
            for field in ("password", "newPassword"):
                if field in safe_payload:
                    safe_payload[field] = "••••••••"
        self.evidence.append({
            "method": method, "path": API + path, "headers": headers or {},
            "request": safe_payload, "status": status, "response": actual,
        })
        return actual

    def login(self, email, password):
        response = self.request("POST", "/auth/login", payload={"email": email, "password": password})
        return auth(response["data"]["id"])


@pytest.fixture(scope="module")
def api():
    previous = os.environ.get("RATE_LIMIT")
    os.environ["RATE_LIMIT"] = "5000"
    with TestClient(create_app()) as client:
        runner = APIClient(client)
        yield runner
    if previous is None:
        os.environ.pop("RATE_LIMIT", None)
    else:
        os.environ["RATE_LIMIT"] = previous
    target = os.getenv("GOTHAM_EVIDENCE")
    if target:
        Path(target).write_text(json.dumps({
            "checks": runner.evidence, "routes": sorted(runner.covered)
        }, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.fixture(scope="module")
def roles(api):
    if not os.getenv("DATABASE_URL"):
        pytest.skip("Настройте DATABASE_URL для отдельной учебной базы.")
    return {
        "user": api.login(USER_EMAIL, "User12345!"),
        "operator": api.login(OPERATOR_EMAIL, "Operator123!"),
        "admin": api.login(ADMIN_EMAIL, "Admin12345!"),
    }


@pytest.mark.parametrize(("matrix", "expected"), [
    ([[1, 2, 3], [4, 5, 6], [7, 8, 9]], 20),
    ([[1]], 0),
    ([[1, 2], [3, 4]], 0),
    ([[1, -2, 3], [-4, 0, -6], [7, -8, 9]], -20),
    ([[10**9] * 100 for _ in range(100)], 9_800_000_000_000),
], ids=["3x3", "1x1", "2x2", "negative", "size-100"])
def test_matrix_success(api, matrix, expected):
    assert api.request("POST", MATRIX_PATH, payload={"matrix": matrix})["data"]["sum"] == expected


@pytest.mark.parametrize("payload", [
    {}, {"matrix": []}, {"matrix": [[1, 2], [3]]}, {"matrix": [["1"]]},
    {"matrix": [[True]]}, {"matrix": [[1.5]]}, {"matrix": [[10**9 + 1]]},
    {"matrix": [[0] * 101 for _ in range(101)]}, {"matrix": [[0]], "extra": True}, None,
], ids=["missing", "empty", "rectangular", "string", "boolean", "float", "overflow",
        "size-101", "extra-field", "missing-body"])
def test_matrix_rejects_bad_input(api, payload):
    api.request("POST", MATRIX_PATH, 400, payload=payload, code="VALIDATION_ERROR")


def test_account_lifecycle(api, roles):
    email = f"lab-{uuid4().hex}@gotham.example"
    credentials = {"email": email, "password": "User12345!"}
    user = credentials | {"fullName": "Новая Учебная Запись"}
    api.request("POST", "/auth/register", 400, payload=user | {"password": "short"}, code="VALIDATION_ERROR")
    created = api.request("POST", "/auth/register", 201, payload=user)["data"]
    api.request("POST", "/auth/register", 409, payload=user, code="EMAIL_ALREADY_EXISTS")
    api.request("POST", "/auth/login", 401, payload=credentials | {"password": "Incorrect1"}, code="INVALID_CREDENTIALS")
    api.request("POST", "/auth/login", 403, payload=credentials, code="EMAIL_NOT_CONFIRMED")
    api.request("POST", "/auth/password-reset", 403, payload={"email": email, "newPassword": "NewPass123!"}, code="EMAIL_NOT_CONFIRMED")
    api.request("POST", "/auth/confirm-email", 404, payload={"email": f"missing-{uuid4().hex}@gotham.example"}, code="ACCOUNT_NOT_FOUND")
    api.request("POST", "/auth/confirm-email", payload={"email": email})
    api.request("POST", "/auth/confirm-email", 409, payload={"email": email}, code="EMAIL_ALREADY_CONFIRMED")
    actor = api.login(email.upper(), "User12345!")
    assert actor == auth(created["accountId"])
    api.request("POST", "/auth/login", 403, payload=credentials, headers=actor, code="ALREADY_AUTHENTICATED")
    assert api.request("GET", "/account", headers=actor)["data"]["emailConfirmed"]
    api.request("POST", "/auth/logout", headers=actor)
    api.request("GET", "/account", 401, headers=actor, code="UNAUTHORIZED")
    api.request("POST", "/auth/password-reset", payload={"email": email, "newPassword": "NewPass123!"})
    api.request("POST", "/auth/login", 401, payload=credentials, code="INVALID_CREDENTIALS")
    actor = api.login(email, "NewPass123!")
    path = "/users/" + actor["X-User-Id"]
    api.request("PATCH", path, 403, payload={"fullName": "Запрещено"}, headers=actor,
                code="FORBIDDEN", route="/users/{userId}")
    assert api.request("PATCH", path, headers=roles["operator"], payload={"fullName": "Гук Тест"},
                       route="/users/{userId}")["data"]["fullName"] == "Гук Тест"
    api.request("POST", "/auth/logout", headers=actor)


def test_reference_and_public_views(api, roles):
    statuses = api.request("GET", "/incident-statuses")["data"]
    assert [item["code"] for item in statuses] == ["NEW", "IN_PROGRESS", "HERO_ON_SITE", "RESOLVED", "REJECTED"]
    assert len(api.request("GET", "/danger-levels")["data"]) == 4
    api.request("GET", "/incidents?status=BAD", 400, code="VALIDATION_ERROR")
    filtered = api.request("GET", "/incidents?status=HERO_ON_SITE&dangerLevel=HIGH")["data"]
    assert all(item["status"] == "HERO_ON_SITE" and item["dangerLevel"] == "HIGH" for item in filtered)
    assert "isAvailable" not in api.request("GET", "/heroes")["data"][0]
    assert "isAvailable" in api.request("GET", "/heroes", headers=roles["user"])["data"][0]
    path = "/heroes/" + HERO_ID
    api.request("GET", path, 401, code="UNAUTHORIZED", route="/heroes/{heroId}")
    api.request("GET", path, headers=roles["user"], route="/heroes/{heroId}")
    missing = f"/heroes/{uuid4()}"
    assert api.request("GET", missing, headers=roles["user"], route="/heroes/{heroId}")["data"] == {}
    api.request("GET", "/account", 401, headers=auth("invalid"), code="UNAUTHORIZED")


def test_incident_workflow(api, roles):
    user, operator, admin = (roles[name] for name in ("user", "operator", "admin"))
    name = f"Герой теста {uuid4().hex}"
    hero_payload = {"name": name, "specialization": "Проверка"}
    hero = api.request("POST", "/heroes", 201, headers=admin, payload=hero_payload)["data"]
    api.request("POST", "/heroes", 409, headers=admin, payload=hero_payload, code="HERO_ALREADY_EXISTS")
    hero_path = "/heroes/" + hero["id"]
    hero_route = "/heroes/{heroId}"
    api.request("PATCH", hero_path, 403, headers=operator, payload={"name": "Запрещено"},
                code="FORBIDDEN", route=hero_route)
    api.request("PATCH", hero_path, headers=operator, payload={"isAvailable": False}, route=hero_route)
    new = {"title": "Учебное происшествие", "description": "Сценарий жизненного цикла",
           "district": "Центр", "dangerLevel": "HIGH"}
    api.request("POST", "/incidents", 400, headers=user, payload=new | {"title": "x"*201},
                code="VALIDATION_ERROR")
    item = api.request("POST", "/incidents", 201, headers=user, payload=new)["data"]
    base = "/incidents/" + item["id"]
    route = "/incidents/{incidentId}"
    api.request("GET", base, headers=user, route=route)
    api.request("PATCH", "/incidents/" + INCIDENT_ID, 403, headers=user, payload={"district": "Центр"},
                code="FORBIDDEN", route=route)
    api.request("PATCH", base, 400, headers=user, payload={}, code="VALIDATION_ERROR", route=route)
    api.request("PATCH", base, headers=user, payload={"description": "Исправленное описание"}, route=route)
    status = route + "/status"
    api.request("PATCH", base + "/status", 409, headers=operator, payload={"status": "RESOLVED"},
                code="INVALID_STATUS_TRANSITION", route=status)
    api.request("PATCH", base + "/status", headers=operator, payload={"status": "IN_PROGRESS"}, route=status)
    api.request("PATCH", base, 409, headers=user, payload={"description": "Поздно"},
                code="INCIDENT_LOCKED", route=route)
    api.request("DELETE", base, 403, headers=operator, code="FORBIDDEN", route=route)
    api.request("DELETE", base, 409, headers=user, code="INCIDENT_LOCKED", route=route)
    api.request("PATCH", base + "/status", 409, headers=operator, payload={"status": "HERO_ON_SITE"},
                code="NO_HERO_ASSIGNED", route=status)
    assign_route = route + "/responses"
    assign_path = base + "/responses"
    api.request("POST", assign_path, 409, headers=operator, payload={"heroId": hero["id"]},
                code="HERO_UNAVAILABLE", route=assign_route)
    api.request("PATCH", hero_path, headers=operator, payload={"isAvailable": True}, route=hero_route)
    response = api.request("POST", assign_path, 201, headers=operator, payload={"heroId": hero["id"]},
                           route=assign_route)["data"]
    api.request("POST", assign_path, 409, headers=operator, payload={"heroId": hero["id"]},
                code="HERO_ALREADY_ASSIGNED", route=assign_route)
    assert len(api.request("GET", assign_path, headers=user, route=assign_route)["data"]) == 1
    api.request("PATCH", base + "/status", headers=operator, payload={"status": "HERO_ON_SITE"}, route=status)
    api.request("PATCH", base + "/status", headers=operator, payload={"status": "RESOLVED"}, route=status)
    api.request("POST", assign_path, 409, headers=operator, payload={"heroId": hero["id"]},
                code="INCIDENT_CLOSED", route=assign_route)
    response_path, response_route = assign_path + "/" + response["id"], assign_route + "/{responseId}"
    api.request("PATCH", response_path, headers=operator,
                payload={"result": "SUCCESS", "report": "Работа завершена"}, route=response_route)
    assert api.request("GET", hero_path, headers=user, route=hero_route)["data"]["rating"] == 100
    api.request("DELETE", hero_path, 409, headers=admin, code="HERO_HAS_RESPONSES", route=hero_route)
    api.request("DELETE", response_path, headers=operator, route=response_route)
    api.request("DELETE", hero_path, headers=admin, route=hero_route)
    api.request("DELETE", base, headers=admin, route=route)
    assert api.request("GET", base, headers=user, route=route)["data"] == {}


def test_operator_management(api, roles):
    admin, user = roles["admin"], roles["user"]
    api.request("GET", "/operators", 403, headers=user, code="FORBIDDEN")
    api.request("GET", "/operators", headers=admin)
    payload = {"email": f"operator-{uuid4().hex}@gotham.example", "password": "Operator123!",
               "fullName": "Учебный Диспетчер"}
    account = api.request("POST", "/operators", 201, headers=admin, payload=payload)["data"]
    path, route = "/operators/" + account["id"], "/operators/{operatorId}"
    assert api.request("GET", path, headers=admin, route=route)["data"]["emailConfirmed"]
    api.request("PATCH", path, headers=admin, payload={"fullName": "Старший диспетчер"}, route=route)
    api.request("PATCH", path + "/block", headers=admin, payload={"isBlocked": True}, route=route + "/block")
    api.request("POST", "/auth/login", 403, payload={key: payload[key] for key in ("email", "password")},
                code="ACCOUNT_BLOCKED")
    api.request("PATCH", path + "/block", headers=admin, payload={"isBlocked": False}, route=route + "/block")
    api.login(payload["email"], payload["password"])


def test_rate_limit(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT", "2")
    with TestClient(create_app()) as client:
        assert client.post(API + MATRIX_PATH, json={"matrix": [[0]]}).status_code == 200
        assert client.post(API + MATRIX_PATH, json={"matrix": [[0]]}).status_code == 200
        response = client.post(API + MATRIX_PATH, json={"matrix": [[0]]})
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "RATE_LIMITED"
        assert 1 <= int(response.headers["Retry-After"]) <= 60


def test_all_documented_routes_have_successful_cases(api, roles):
    expected = {(method.upper(), route) for route, operations in api.routes.items()
                for method in operations if route.startswith(API)}
    assert expected == api.covered
