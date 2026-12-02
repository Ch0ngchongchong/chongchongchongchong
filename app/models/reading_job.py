# 판독 대기열의 작업 1건 (미팅1 피드백 11: 업로드 → 대기열 → 판독 → 결과 알림)
# 대기열은 따로 큐 서버(Redis 등)를 두지 않고 PostgreSQL 테이블로 만든다.
# STACK.md에 없는 기술을 늘리지 않기 위해서다. 꺼내는 방법은
# app/services/reading_queue.py 참고.
#
# 작업 상태는 검수 건 상태(03 3-2)와 다른 것이다. 화면에 보이는 상태는
# 지금처럼 검수 건의 `판독 중` → `직원 확인 대기`(실패하면 `업로드 대기`)이고,
# 이 표는 서버가 판독을 빠짐없이 한 번씩 돌리기 위한 내부 기록이다.

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

READING_JOB_WAITING = "대기"  # 업로드 API가 넣음
READING_JOB_RUNNING = "처리 중"  # 워커가 꺼내 판독하는 중
READING_JOB_DONE = "완료"  # 판독이 끝남 (판독 성공·실패 결과는 reading_logs에 있다)
READING_JOB_FAILED = "실패"  # 여러 번 다시 해도 판독을 끝내지 못함


class ReadingJob(Base):
    __tablename__ = "reading_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    inspection_id: Mapped[int] = mapped_column(
        ForeignKey("inspections.id"), nullable=False, index=True
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_documents.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String, nullable=False, default=READING_JOB_WAITING, index=True
    )
    # 꺼낸 횟수. 처리 중에 워커가 죽으면 다시 꺼내므로 1보다 커질 수 있다
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 판독 코드가 예상하지 못한 오류로 멈췄을 때의 마지막 오류 (서버 기록용)
    last_error: Mapped[str | None] = mapped_column(String, nullable=True)
