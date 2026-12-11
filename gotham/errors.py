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
    "NOT_FOUND": (404, "Запись не найдена"),
    "EMAIL_ALREADY_EXISTS": (409, "Email уже занят"),
    "EMAIL_ALREADY_CONFIRMED": (409, "Email уже подтверждён"),
    "INCIDENT_LOCKED": (409, "Изменять можно только новые заявки"),
    "INCIDENT_CLOSED": (409, "Происшествие закрыто"),
    "INVALID_STATUS_TRANSITION": (409, "Переход между статусами недопустим"),
    "NO_HERO_ASSIGNED": (409, "Назначьте хотя бы одного героя"),
    "HERO_UNAVAILABLE": (409, "Герой недоступен"),
    "HERO_ALREADY_ASSIGNED": (409, "Герой уже назначен"),
    "HERO_ALREADY_EXISTS": (409, "Имя героя уже занято"),
    "HERO_HAS_RESPONSES": (409, "С героем связаны отклики"),
    "RATE_LIMITED": (429, "Слишком много запросов"),
}


class ApiError(HTTPException):
    def __init__(self, code, details=None, headers=None):
        status, message = MESSAGES[code]
        payload = {"code": code, "message": message}
        if details is not None:
            payload["details"] = details
        super().__init__(status, payload, headers)


def invalid(field, message):
    return ApiError("VALIDATION_ERROR", [{"field": field, "message": message}])


def found(row):
    if row is None:
        raise ApiError("NOT_FOUND")
    return row
