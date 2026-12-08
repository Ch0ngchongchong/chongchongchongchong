# 거래처 요청·응답 스키마 (2026-12-01, [제안] / 2026-12-08 배송 요일·주문 마감 구조화)
# 프론트 계약(ddakjaego_frontend README)에 맞춰 필드 이름을 camelCase로
# 주고받는다: { id, name, category, deliveryWeekdays, orderCutoffWeekday,
# orderCutoffTime, since }.
# 다른 API는 snake_case라서, 이 API만 별칭(alias)으로 바꿔 준다.
# store_id는 요청으로 받지 않고 응답에도 넣지 않는다 (계약에 없음).
# 배송 요일·주문 마감 요일은 ISO 요일 번호(1=월 ~ 7=일)를 쓴다.

from datetime import date, time

from pydantic import BaseModel, ConfigDict, field_validator
from pydantic.alias_generators import to_camel

# 비어 있으면 REQUIRED_FIELD_MISSING(400)으로 돌려준다 (app/main.py)
REQUIRED_SUPPLIER_FIELDS = ("name",)

_WEEKDAY_RANGE = range(1, 8)  # ISO 요일: 1=월 ~ 7=일


def _reject_blank(value: str | None) -> str:
    if value is None or not value.strip():
        raise ValueError("필수값이 비어 있습니다")
    return value.strip()


def _blank_to_none(value):
    # 프론트 폼은 비워 둔 칸을 ""로 보낸다 (since·orderCutoffTime은 입력 타입이라 특히).
    # 빈 값은 '입력 안 함'(null)으로 저장한다.
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _empty_list_to_none(value):
    if isinstance(value, list) and len(value) == 0:
        return None
    return value


def _check_weekdays(value: list[int] | None) -> list[int] | None:
    if value is None:
        return None
    if any(day not in _WEEKDAY_RANGE for day in value):
        raise ValueError("요일은 1(월)~7(일) 사이여야 합니다")
    return sorted(set(value))


def _check_weekday(value: int | None) -> int | None:
    if value is not None and value not in _WEEKDAY_RANGE:
        raise ValueError("요일은 1(월)~7(일) 사이여야 합니다")
    return value


_camel = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SupplierCreate(BaseModel):
    model_config = _camel

    name: str
    category: str | None = None
    delivery_weekdays: list[int] | None = None
    order_cutoff_weekday: int | None = None
    order_cutoff_time: time | None = None
    since: date | None = None

    _check_name = field_validator("name")(_reject_blank)
    _blank_optional = field_validator(
        "category", "order_cutoff_time", "since", mode="before"
    )(_blank_to_none)
    _empty_weekdays = field_validator("delivery_weekdays", mode="before")(
        _empty_list_to_none
    )
    _check_delivery_weekdays = field_validator("delivery_weekdays")(_check_weekdays)
    _check_order_cutoff_weekday = field_validator("order_cutoff_weekday")(
        _check_weekday
    )


class SupplierUpdate(BaseModel):
    """거래처 수정 요청. 보낸 필드만 바꾼다.
    name을 보낼 때는 비울 수 없다. 나머지는 null이나 빈 값으로 보내면 값을 지운다."""

    model_config = _camel

    name: str | None = None
    category: str | None = None
    delivery_weekdays: list[int] | None = None
    order_cutoff_weekday: int | None = None
    order_cutoff_time: time | None = None
    since: date | None = None

    _check_name = field_validator("name")(_reject_blank)
    _blank_optional = field_validator(
        "category", "order_cutoff_time", "since", mode="before"
    )(_blank_to_none)
    _empty_weekdays = field_validator("delivery_weekdays", mode="before")(
        _empty_list_to_none
    )
    _check_delivery_weekdays = field_validator("delivery_weekdays")(_check_weekdays)
    _check_order_cutoff_weekday = field_validator("order_cutoff_weekday")(
        _check_weekday
    )


class SupplierOut(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True
    )

    id: int
    name: str
    category: str | None
    delivery_weekdays: list[int] | None
    order_cutoff_weekday: int | None
    order_cutoff_time: time | None
    since: date | None
