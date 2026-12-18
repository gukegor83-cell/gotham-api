from fastapi import HTTPException


MESSAGES = {
    "VALIDATION_ERROR": (400, "Данные не прошли проверку"),
    "INVALID_CREDENTIALS": (401, "Неверный email или пароль"),
    "UNAUTHORIZED": (401, "Требуется вход"),
    "FORBIDDEN": (403, "Недостаточно прав"),
    "ALREADY_AUTHENTICATED": (403, "Сначала выйдите из учётной записи"),
    "EMAIL_NOT_CONFIRMED": (403, "Email не подтверждён"),
    "ACCOUNT_BLOCKED": (403, "Учётная запись заблокирована"),
    "ACCOUNT_NOT_FOUND": (404, "Учётная запись не найдена"),
    "EMAIL_ALREADY_EXISTS": (409, "Email уже занят"),
    "EMAIL_ALREADY_CONFIRMED": (409, "Email уже подтверждён"),
    "PRODUCT_NOT_FOUND": (404, "Товар не найден"),
    "ORDER_NOT_FOUND": (404, "Заказ не найден"),
    "INVOICE_NOT_FOUND": (404, "Накладная не найдена"),
    "OPERATOR_NOT_FOUND": (404, "Оператор не найден"),
    "SKU_ALREADY_EXISTS": (409, "Артикул занят"),
    "PRODUCT_UNAVAILABLE": (409, "Товар недоступен"),
    "PRODUCT_IN_USE": (409, "Товар входит в заказ"),
    "INVALID_STATUS": (409, "Действие запрещено в текущем статусе"),
    "INVOICE_ALREADY_EXISTS": (409, "Для заказа уже есть накладная"),
    "INVOICE_NUMBER_EXISTS": (409, "Номер накладной занят"),
    "ROUTE_NOT_FOUND": (404, "Неизвестный адрес"),
    "METHOD_NOT_ALLOWED": (405, "Метод не поддерживается"),
    "UNSUPPORTED_MEDIA_TYPE": (415, "Ожидается application/json"),
    "INTERNAL_ERROR": (500, "Ошибка сервера"),
    "RATE_LIMITED": (429, "Слишком много запросов"),
}


class ApiError(HTTPException):
    def __init__(self, code, details=None, headers=None):
        status, message = MESSAGES[code]
        payload = {"code": code, "message": message}
        payload["details"] = details or []
        super().__init__(status, payload, headers)


def invalid(field, message):
    return ApiError("VALIDATION_ERROR", [{"field": field, "message": message}])


def found(row, code):
    if row is None:
        raise ApiError(code)
    return row
