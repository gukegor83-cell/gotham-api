from datetime import date
from uuid import uuid4

import re
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from gotham.main import create_app
from gotham.openapi import CONTRACT


def test_shop(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT", "500")
    client = TestClient(create_app())
    schema = client.get("/openapi.json").json()
    covered = set()
    token = uuid4().hex[:10]

    def call(method, path, actor=None, payload=None, expected=200):
        response = client.request(method, "/api/v1" + path, json=payload,
                                  headers={"X-User-Id": actor} if actor else {})
        result = response.json()
        assert response.status_code == expected, (method, path, result)
        route = response.request.url.path
        route = re.sub(r"/[0-9a-f-]{36}(?=/|$)", "/{id}", route)
        operation = schema["paths"][route][method.lower()]
        spec = operation["responses"][str(expected)]["content"]["application/json"]["schema"]
        Draft202012Validator({"components": schema["components"], **spec}).validate(result)
        if expected >= 400:
            return result["error"]["code"]
        covered.add(f"{method} {route}")
        return result["data"]

    def login(user):
        return call("POST", "/auth/login", payload={
            "email": user + "@shop.example", "password": "Study12345!"
        })["id"]

    admin, staff, buyer = map(login, ("admin", "operator", "buyer"))
    person = dict(email=token+"@shop.example", password="Example123!", phone="+375290000000", fullName="Тест")
    new_user = call("POST", "/auth/register", None, person, 201)["accountId"]
    email = {"email": person["email"]}
    call("POST", "/auth/confirm-email", None, email)
    call("POST", "/auth/password-reset", None, dict(**email, newPassword="Test123456"))
    call("POST", "/auth/login", None, dict(**email, password="Test123456"))
    assert call("GET", "/account", new_user)["role"] == "USER"
    call("GET", "/operators", buyer, expected=403)
    call("GET", "/orders", expected=401)
    call("GET", "/operators", admin)
    person["email"] = "op"+person["email"]
    op = call("POST", "/operators", admin, person, 201)
    assert not op["emailConfirmed"]
    op_path = "/operators/" + op["id"]
    call("GET", op_path, admin)
    assert call("PATCH", op_path, admin, {"isBlocked": True})["isBlocked"]
    product = dict(sku=token, name="Модуль", price="120.00", available=True,
                   manufacturer="Test", category="Память", characteristics={"volume": 16})
    pid = call("POST", "/products", staff, product, 201)["id"]
    link = "/products/" + pid
    assert call("GET", link)["characteristics"]["volume"] == 16
    assert call("GET", "/products?search=Модуль&available=true&maxPrice=120.00")
    call("GET", "/products?minPrice=200.00&maxPrice=120.00", expected=400)
    assert call("POST", "/products", admin, product, 409) == "SKU_ALREADY_EXISTS"
    item = {"productId": pid, "quantity": 1}
    payload = dict(items=[item, item], recipientPhone=person["phone"], recipientName="Тест")
    call("POST", "/orders", buyer, dict(**payload, total="0.00"), 400)
    order = call("POST", "/orders", buyer, payload, 201)
    assert order["total"] == "240.00" and len(order["items"]) == 1
    url = "/orders/" + order["id"]
    call("GET", url, new_user, expected=403)
    call("GET", "/orders?status=NEW&dateFrom=2020-01-01", buyer)
    call("PATCH", link, staff, {"price": "130.00"})
    assert call("GET", url, buyer)["total"] == "240.00"
    assert call("PATCH", url, buyer, {"recipientName":"Покупатель"})["total"] == "240.00"
    assert call("PATCH", url, buyer, {"items":[item]})["total"] == "130.00"
    call("PATCH", url, staff, {"items":[item]}, 403)
    call("PATCH", url+"/status", buyer, {"status":"COMPLETED"}, 409)
    call("DELETE", link, admin, expected=409)
    call("DELETE", url, buyer)
    call("DELETE", link, admin)
    item["productId"] = "22222222-2222-4222-8222-222222222201"
    order = call("POST", "/orders", buyer, payload, 201)
    url = "/orders/" + order["id"]
    doc = dict(orderId=order["id"], date=date.today().isoformat(), number=token)
    call("POST", "/invoices", staff, doc, 409)
    for state in ("PROCESSING", "READY", "COMPLETED"):
        call("PATCH", url+"/status", staff, {"status":state})
    invoice = call("POST", "/invoices", staff, doc, 201)
    url = "/invoices/" + invoice["id"]
    call("GET", url, buyer, expected=403)
    call("PATCH", url, staff, {"number": "A"+token})
    call("DELETE", url, admin)
    url = "/invoices/" + call("POST", "/invoices", staff, doc, 201)["id"]
    call("POST", url+"/issue", staff)
    assert call("GET", url, buyer)["total"] == order["total"]
    assert call("GET", "/invoices?orderId="+order["id"], buyer)
    call("POST", url+"/cancel", admin, {"reason":"Учебная проверка"})
    assert call("GET", "/invoices?orderId="+order["id"], buyer) == []
    call("POST", "/invoices", staff, doc, 409)
    call("POST", "/auth/logout", new_user)
    assert covered == set(CONTRACT)
    assert call("POST", "/matrix/off-diagonal-sum", payload={"matrix":[[1,2,3],[4,5,6],[7,8,9]]}) == {"sum":20}


def test_limit(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT", "1")
    client = TestClient(create_app())
    assert client.get("/api/v1/products").status_code == 200
    blocked = client.get("/api/v1/products")
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
