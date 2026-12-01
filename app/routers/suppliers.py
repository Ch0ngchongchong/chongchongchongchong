# 거래처 목록·등록·수정·삭제 엔드포인트 (2026-12-01, [제안])
# 프론트 거래처 화면이 GET/POST /suppliers, PATCH/DELETE /suppliers/{id}를
# 부르는데 서버에 라우터가 없어 추가한다. API.md에는 아직 항목이 없어
# 경로·응답은 프론트 README의 계약을 따르고, PM이 API.md에 옮겨야 한다.
# - GET은 배열, POST/PATCH는 저장된 객체, DELETE는 204
# - 목록은 매장 사용자 누구나 볼 수 있다 (시작 화면 지도가 직원에게도 보임)
# - 등록·수정·삭제는 사장님만 (2026-11-16 "상품 등은 사장님만" 결정과 같게,
#   프론트도 거래처 메뉴를 사장님에게만 보여 준다)

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.supplier import Supplier
from app.models.user import StoreUser
from app.routers.products import error_response, forbidden_unless_role, get_current_user
from app.schemas.supplier import SupplierCreate, SupplierOut, SupplierUpdate

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

OWNER_ONLY_MESSAGE = "사장님만 거래처를 관리할 수 있습니다"


def _find_supplier(db: Session, user: StoreUser, supplier_id: int) -> Supplier | None:
    # 다른 매장 거래처는 없는 거래처와 똑같이 다룬다
    return db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id, Supplier.store_id == user.store_id
        )
    )


def _not_found():
    return error_response(404, "SUPPLIER_NOT_FOUND", "거래처를 찾을 수 없습니다")


@router.get("", response_model=list[SupplierOut])
def list_suppliers(
    user: StoreUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Supplier).where(Supplier.store_id == user.store_id).order_by(Supplier.id)
    ).all()


@router.post("", response_model=SupplierOut)
def create_supplier(
    body: SupplierCreate,
    user: StoreUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    denied = forbidden_unless_role(user, "사장님", message=OWNER_ONLY_MESSAGE)
    if denied is not None:
        return denied
    supplier = Supplier(store_id=user.store_id, **body.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.patch("/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: int,
    body: SupplierUpdate,
    user: StoreUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    denied = forbidden_unless_role(user, "사장님", message=OWNER_ONLY_MESSAGE)
    if denied is not None:
        return denied
    supplier = _find_supplier(db, user, supplier_id)
    if supplier is None:
        return _not_found()
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.delete("/{supplier_id}", status_code=204)
def delete_supplier(
    supplier_id: int,
    user: StoreUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    denied = forbidden_unless_role(user, "사장님", message=OWNER_ONLY_MESSAGE)
    if denied is not None:
        return denied
    supplier = _find_supplier(db, user, supplier_id)
    if supplier is None:
        return _not_found()
    # 발주의 supplier는 이름 문자열이라 거래처를 지워도 기존 발주는 그대로 남는다
    db.delete(supplier)
    db.commit()
    return Response(status_code=204)
