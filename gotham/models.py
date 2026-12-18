import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, StrictInt, AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator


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
Phone = Annotated[str, StringConstraints(min_length=5, max_length=32, pattern=r"^[+0-9 ()-]*[0-9][+0-9 ()-]*$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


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
    password: Password


class Registration(EmailInput):
    phone: Phone
    password: Password
    fullName: Title


class PasswordReset(EmailInput):
    newPassword: Password


class OperatorPatch(Patch):
    fullName: Title | None = None
    phone: Phone | None = None
    isBlocked: StrictBool | None = None


def positive_price(value):
    if Decimal(value) <= 0:
        raise ValueError("Цена должна быть положительной")
    return value


Cost = Annotated[str, Field(pattern=r"^[0-9]{1,10}\.[0-9]{2}$")]
Price = Annotated[Cost, AfterValidator(positive_price)]
SpecName = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^\S(.*\S)?$")]
SpecNumber = Annotated[StrictInt, Field(ge=-2147483648, le=2147483647)]
Specs = dict[SpecName, Title | SpecNumber]


class Product(Input):
    sku: Short
    name: Title
    category: Name
    manufacturer: Name
    characteristics: Specs
    price: Price
    available: StrictBool


class ProductPatch(Patch):
    sku: Short | None = None
    name: Title | None = None
    category: Name | None = None
    manufacturer: Name | None = None
    characteristics: Specs | None = None
    price: Price | None = None
    available: StrictBool | None = None


class Item(Input):
    productId: UUID
    quantity: Annotated[StrictInt, Field(ge=1, le=10000)]


Items = Annotated[list[Item], Field(min_length=1, max_length=100)]
OrderState = Literal["NEW", "PROCESSING", "READY", "COMPLETED", "CANCELLED"]
InvoiceState = Literal["DRAFT", "ISSUED", "CANCELLED"]


class Order(Input):
    items: Items
    recipientName: Title
    recipientPhone: Phone


class OrderPatch(Patch):
    items: Items | None = None
    recipientName: Title | None = None
    recipientPhone: Phone | None = None


class Transition(Input):
    status: OrderState


def parse_date(value):
    if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-":
        raise ValueError("Требуется дата ГГГГ-ММ-ДД")
    return dt.date.fromisoformat(value)


def not_future(value):
    if value > dt.datetime.now(ZoneInfo("Europe/Minsk")).date():
        raise ValueError("Дата позже сегодняшней")
    return value



Day = Annotated[dt.date, BeforeValidator(parse_date)]
InvoiceDate = Annotated[Day, AfterValidator(not_future)]


class Invoice(Input):
    orderId: UUID
    number: Short
    date: InvoiceDate


class InvoicePatch(Patch):
    number: Short | None = None
    date: InvoiceDate | None = None


class Cancellation(Input):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
