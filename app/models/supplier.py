# 거래처(공급처) 모델 (2026-12-01, 2026-12-08 배송 요일·주문 마감 구조화)
# 프론트 거래처 화면(/suppliers)이 부르는 API를 위한 것. 필드는 프론트
# 계약(ddakjaego_frontend README)과 docs/API.md 항목 9를 따른다.
# 발주(PurchaseOrder.supplier)는 지금처럼 공급처 이름 문자열을 그대로 두고,
# 이 표와 외래키로 묶지 않는다 (묶을지는 팀 확인 필요).

from datetime import date, time

from sqlalchemy import JSON, Date, Integer, String, Time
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
    # 배송 요일. ISO 요일 번호(1=월 ~ 7=일) 배열 (예: [1,3,5] = 월·수·금).
    # 2026-12-08 PM 결정으로 자유 문자열("월·수·금")에서 변경
    delivery_weekdays: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    # 주문 마감 요일(ISO 1~7)·시각. 2026-12-08 PM 결정으로
    # 자유 문자열("전날 18:00")에서 요일+시각으로 변경
    order_cutoff_weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)
    order_cutoff_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    # 거래 시작일
    since: Mapped[date | None] = mapped_column(Date, nullable=True)
