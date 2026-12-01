# 거래처 요청·응답 스키마 (2026-12-01, [제안])
# 프론트 계약(ddakjaego_frontend README)에 맞춰 필드 이름을 camelCase로
# 주고받는다: { id, name, category, deliveryDays, orderCutoff, since }.
# 다른 API는 snake_case라서, 이 API만 별칭(alias)으로 바꿔 준다.
# store_id는 요청으로 받지 않고 응답에도 넣지 않는다 (계약에 없음).

from datetime import date

from pydantic import BaseModel, ConfigDict, field_validator
from pydantic.alias_generators import to_camel

# 비어 있으면 REQUIRED_FIELD_MISSING(400)으로 돌려준다 (app/main.py)
REQUIRED_SUPPLIER_FIELDS = ("name",)


def _reject_blank(value: str | None) -> str:
    if value is None or not value.strip():
        raise ValueError("필수값이 비어 있습니다")
    return value.strip()


def _blank_to_none(value):
    # 프론트 폼은 비워 둔 칸을 ""로 보낸다 (since는 date 입력이라 특히).
    # 빈 값은 '입력 안 함'(null)으로 저장한다.
    if isinstance(value, str) and not value.strip():
        return None
    return value


_camel = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SupplierCreate(BaseModel):
    model_config = _camel

    name: str
    category: str | None = None
    delivery_days: str | None = None
    order_cutoff: str | None = None
    since: date | None = None

    _check_name = field_validator("name")(_reject_blank)
    _blank_optional = field_validator(
        "category", "delivery_days", "order_cutoff", "since", mode="before"
    )(_blank_to_none)


class SupplierUpdate(BaseModel):
    """거래처 수정 요청. 보낸 필드만 바꾼다.
    name을 보낼 때는 비울 수 없다. 나머지는 null이나 ""로 보내면 값을 지운다."""

    model_config = _camel

    name: str | None = None
    category: str | None = None
    delivery_days: str | None = None
    order_cutoff: str | None = None
    since: date | None = None

    _check_name = field_validator("name")(_reject_blank)
    _blank_optional = field_validator(
        "category", "delivery_days", "order_cutoff", "since", mode="before"
    )(_blank_to_none)


class SupplierOut(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, from_attributes=True
    )

    id: int
    name: str
    category: str | None
    delivery_days: str | None
    order_cutoff: str | None
    since: date | None
