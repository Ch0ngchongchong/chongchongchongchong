# 거래처(공급처) 모델 (2026-12-01)
# 프론트 거래처 화면(/suppliers)이 부르는 API를 위한 것으로, DATA-MODEL.md에는
# 아직 항목이 없다 [제안]. 필드는 프론트 README의 거래처 계약을 그대로 따른다.
# 발주(PurchaseOrder.supplier)는 지금처럼 공급처 이름 문자열을 그대로 두고,
# 이 표와 외래키로 묶지 않는다 (묶을지는 팀 확인 필요).

from datetime import date

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # 거래처 이름 (필수)
    name: Mapped[str] = mapped_column(String, nullable=False)
    # 분류 (예: 유제품)
    category: Mapped[str | None] = mapped_column(String, nullable=True)
    # 배송 요일 (예: "월·수·금"). 형식이 정해지지 않아 자유 문자열로 둔다
    delivery_days: Mapped[str | None] = mapped_column(String, nullable=True)
    # 주문 마감 (예: "전날 18:00"). 형식이 정해지지 않아 자유 문자열로 둔다
    order_cutoff: Mapped[str | None] = mapped_column(String, nullable=True)
    # 거래 시작일
    since: Mapped[date | None] = mapped_column(Date, nullable=True)
