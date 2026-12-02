# 딱 재고 백엔드 앱 진입점
# 라우트는 first-feature.md에서 정한 기능을 만들 때 추가한다.

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError

from app import models  # noqa: F401  create_all()이 테이블을 알도록 모델을 불러온다
from app.db import Base, engine
from app.routers import (
    auth,
    inspections,
    inventory,
    notifications,
    products,
    purchase_order_limits,
    purchase_orders,
    suppliers,
)
from app.routers.products import error_response
from app.schemas.product import REQUIRED_PRODUCT_FIELDS
from app.schemas.supplier import REQUIRED_SUPPLIER_FIELDS
from app.services.ocr import check_ocr_setup
from app.services.reading_queue import check_reading_worker_setup
from app.services.structurer import check_structurer_setup


@asynccontextmanager
async def lifespan(_: FastAPI):
    # 테이블 생성: 오늘은 create_all()로 단순화 (Alembic 도입 여부는 팀 확인 필요)
    Base.metadata.create_all(bind=engine)
    # OCR 프로그램이 없거나 demo 엔진이면 시작할 때 로그로 알린다
    check_ocr_setup()
    # LLM 없이 규칙 방식으로 돌거나 OpenAI 키가 없으면 시작할 때 로그로 알린다
    check_structurer_setup()
    # READING_WORKER 값이 틀리면 시작할 때 멈춘다 (판독 대기열)
    check_reading_worker_setup()
    yield


app = FastAPI(title="딱 재고 API", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(products.router)
app.include_router(purchase_orders.router)
app.include_router(purchase_order_limits.router)
app.include_router(inspections.router)
app.include_router(inventory.router)
app.include_router(notifications.router)
app.include_router(suppliers.router)


def _required_fields(path: str) -> tuple[str, ...]:
    # 경로마다 필수값이 다르다. 상품 name은 선택이지만 거래처 name은 필수다
    if path.startswith("/suppliers"):
        return REQUIRED_SUPPLIER_FIELDS
    return REQUIRED_PRODUCT_FIELDS


def _is_empty(error: dict) -> bool:
    if error.get("type") == "missing":
        return True
    value = error.get("input")
    return value is None or (isinstance(value, str) and not value.strip())


@app.exception_handler(RequestValidationError)
async def required_field_missing_handler(request: Request, exc: RequestValidationError):
    """API.md 항목 1 실패 응답 ②: 필수값이 비면 공통 오류 형식으로 돌려준다.
    HTTP 상태 코드는 API.md에 없어 ①·③과 같은 400을 쓴다 [제안].
    필수값 누락이 아닌 검증 오류(타입이 틀림 등)는 API.md에 정해진 것이 없어
    FastAPI 기본 응답(422)을 그대로 둔다."""
    required = _required_fields(request.url.path)
    for error in exc.errors():
        loc = error.get("loc", ())
        if (
            len(loc) >= 2
            and loc[0] == "body"
            and loc[1] in required
            and _is_empty(error)
        ):
            return error_response(
                400, "REQUIRED_FIELD_MISSING", f"필수값이 비어 있습니다: {loc[1]}"
            )
    return await request_validation_exception_handler(request, exc)
