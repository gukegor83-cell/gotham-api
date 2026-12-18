import json
from pathlib import Path

from .errors import MESSAGES

CONTRACT = json.loads(Path(__file__).with_name("contract.json").read_text(encoding="utf-8"))
LABELS = {
    "id": "Идентификатор записи", "email": "Электронная почта в нижнем регистре",
    "fullName": "ФИО", "phone": "Телефон", "role": "Роль учётной записи",
    "password": "Пароль с буквой и цифрой", "newPassword": "Новый пароль с буквой и цифрой",
    "emailConfirmed": "Почта подтверждена", "isBlocked": "Блокировка учётной записи",
    "loggedOut": "Сеанс завершён", "deleted": "Запись удалена",
    "passwordChanged": "Пароль изменён", "accountId": "UUID новой учётной записи",
    "sku": "Уникальный артикул", "name": "Название товара", "category": "Категория",
    "manufacturer": "Производитель", "price": "Цена в BYN с двумя знаками после точки",
    "characteristics": "Характеристики. Значения — непустой текст или целое число",
    "available": "Можно заказать", "search": "Подстрока названия без учёта регистра",
    "minPrice": "Минимальная цена включительно", "maxPrice": "Максимальная цена включительно",
    "buyerId": "UUID покупателя", "orderId": "UUID исходного заказа",
    "recipientName": "ФИО получателя", "recipientPhone": "Телефон получателя",
    "items": "Состав заказа. Повторы одного товара объединяются", "productId": "UUID товара",
    "quantity": "Количество единиц одного товара, до 10 000 с учётом повторов",
    "total": "Сумма по зафиксированным ценам в BYN", "status": "Статус документа или заказа",
    "dateFrom": "Первая дата включительно", "dateTo": "Последняя дата включительно",
    "number": "Уникальный номер накладной", "date": "Дата накладной, не позже текущей",
    "reason": "Причина отмены", "cancelReason": "Причина отмены или null",
    "createdAt": "Время создания", "updatedAt": "Последнее изменение",
}


def field_schema(key):
    schema = {"type": "string", "description": LABELS[key]}
    if key == "id" or key.endswith("Id"):
        schema["format"] = "uuid"
    elif key.endswith("At"):
        schema["format"] = "date-time"
    elif key == "date":
        schema["format"] = "date"
    elif key in ("emailConfirmed", "isBlocked", "available", "deleted", "loggedOut", "passwordChanged"):
        schema["type"] = "boolean"
    elif key == "quantity":
        schema["type"] = "integer"
    elif key == "characteristics":
        schema.update(type="object", additionalProperties={"type": ["integer", "string"]})
    elif key == "items":
        schema.update(type="array", items=record(["productId", "name", "quantity", "price"]))
    elif key == "cancelReason":
        schema["type"] = ["string", "null"]
    return schema


def record(fields):
    return {"type": "object", "required": fields, "additionalProperties": False,
            "properties": {k: field_schema(k) for k in fields}}


def response(description, schema):
    return {"description": description, "content": {"application/json": {"schema": schema}}}


def errors_for(codes):
    groups = {}
    for code in sorted(codes):
        groups.setdefault(str(MESSAGES[code][0]), []).append(code)
    for status, names in groups.items():
        fields = {
            "code": {"type": "string", "enum": names, "description": "Код ошибки"},
            "message": {"type": "string", "description": "Причина отказа"},
            "details": {"type": "array", "description": "Ошибки полей", "items": {
                "type": "object", "required": ["field", "message"], "properties": {
                    "field": {"type": "string"}, "message": {"type": "string"}}}},
        }
        error = {"type": "object", "required": list(fields), "properties": fields}
        yield status, response(". ".join(MESSAGES[c][1] for c in names), {
            "type": "object", "required": ["error"], "properties": {"error": error}})


def install_openapi(app, policies):
    original = app.openapi

    def custom():
        if app.openapi_schema:
            return app.openapi_schema
        spec = original()
        for model in spec["components"]["schemas"].values():
            for key, prop in model.get("properties", {}).items():
                if key in LABELS:
                    prop["description"] = LABELS[key]
        for path, methods in spec["paths"].items():
            for method, op in methods.items():
                key = f"{method.upper()} {path}"
                codes = {"VALIDATION_ERROR", "RATE_LIMITED", "INTERNAL_ERROR"}
                responses = op["responses"]
                responses.pop("422", None)
                if key in CONTRACT:
                    info = CONTRACT[key]
                    roles, guest = policies[key]
                    op["summary"] = info["title"]
                    op["description"] = "Доступ — " + info["access"] + "."
                    params = op.setdefault("parameters", [])
                    for param in params:
                        param["description"] = LABELS[param["name"]]
                    params.append({"name": "X-User-Id", "in": "header", "required": bool(roles),
                                   "description": "UUID вошедшей учётной записи из data.id",
                                   "schema": {"type": "string", "format": "uuid"}})
                    codes.update(info["errors"])
                    codes.update(["UNAUTHORIZED", "UNSUPPORTED_MEDIA_TYPE"])
                    if roles:
                        codes.add("FORBIDDEN")
                    if guest:
                        codes.add("ALREADY_AUTHENTICATED")
                    data = record(info["fields"])
                    if info["multiple"]:
                        data = {"type": "array", "items": data}
                    status = "201" if "201" in responses else "200"
                    responses[status] = response(info["title"], {
                        "type": "object", "required": ["data"], "properties": {"data": data}})
                responses.update(errors_for(codes))
        return spec

    app.openapi = custom
