from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator


def normalize_email(value: str) -> str:
    local, separator, domain = value.rpartition("@")
    if not separator or not local or "@" in local or "." not in domain or any(c.isspace() for c in value):
        raise ValueError("Введите адрес электронной почты.")
    if any(not label for label in domain.split(".")):
        raise ValueError("Введите адрес электронной почты.")
    return value.lower()


def validate_password(value: str) -> str:
    if not any(c.isalpha() for c in value) or not any(c.isdecimal() for c in value):
        raise ValueError("Пароль должен содержать букву и цифру.")
    return value


Email = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=320), AfterValidator(normalize_email)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128), AfterValidator(validate_password)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Code = Annotated[str, StringConstraints(min_length=1, max_length=32)]
Report = Annotated[str, Field(max_length=2000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=5000)


class Patch(Input):
    @model_validator(mode="after")
    def check_fields(self):
        if not self.model_fields_set:
            raise ValueError("Передайте хотя бы одно поле.")
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Переданные поля должны иметь значение.")
        return self


class EmailInput(Input):
    email: Email


class Login(EmailInput):
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Registration(EmailInput):
    password: Password
    fullName: Title


class PasswordReset(EmailInput):
    newPassword: Password


class NameChange(Input):
    fullName: Title


class OperatorPatch(Patch):
    email: Email | None = None
    password: Password | None = None
    fullName: Title | None = None


class OperatorBlock(Input):
    isBlocked: StrictBool


class IncidentInput(Input):
    title: Title
    description: Description
    district: Name
    dangerLevel: Code


class IncidentPatch(Patch):
    title: Title | None = None
    description: Description | None = None
    district: Name | None = None
    dangerLevel: Code | None = None


class IncidentStatus(Input):
    status: Code


class HeroInput(Input):
    name: Name
    specialization: Name
    isAvailable: StrictBool = True


class HeroPatch(Patch):
    name: Name | None = None
    specialization: Name | None = None
    isAvailable: StrictBool | None = None


class Assignment(Input):
    heroId: UUID
    report: Report | None = None


class ResponsePatch(Patch):
    result: Literal["IN_PROGRESS", "SUCCESS", "FAILED"] | None = None
    report: Report | None = None
