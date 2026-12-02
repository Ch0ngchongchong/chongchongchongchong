# 판독 대기열 (미팅1 피드백 11, backlog 11: 업로드 → 대기열 → 판독 → 결과 알림)
#
#   업로드 API ─넣기─▶ reading_jobs(대기) ─꺼내기─▶ run_reading() ─▶ 알림(notifications)
#
# - 넣기: 업로드 API가 검수 건을 `판독 중`으로 바꾸는 같은 트랜잭션에서 작업을 넣는다.
#   그래서 "판독 중인데 작업이 없는" 건이 생기지 않는다.
# - 꺼내기: SELECT ... FOR UPDATE SKIP LOCKED로 가장 오래된 작업 1건을 잡는다.
#   API 서버와 워커가 여럿이어도 같은 작업을 두 번 꺼내지 않는다.
# - 다시 하기: `처리 중`인 작업이 STALE_AFTER보다 오래 끝나지 않으면 처리하던
#   프로세스가 죽은 것으로 보고 다시 꺼낸다. run_reading()은 결과를 한 번에
#   커밋하므로 중간에 죽어도 반쯤 저장된 판독 결과가 남지 않는다.
#   MAX_ATTEMPTS번 꺼내도 끝내지 못하면 판독 실패로 처리한다(`업로드 대기` + 알림).
#
# 누가 꺼내는지는 환경변수 READING_WORKER로 정한다.
#   inline   (기본) 업로드한 API 서버가 응답을 보낸 뒤 대기열을 비운다.
#            워커를 따로 띄우지 않아도 되는 로컬·데모용이다.
#   external API 서버는 넣기만 한다. 별도 워커 프로세스(`python -m app.worker`)가
#            대기열을 계속 확인하며 꺼낸다. Vercel처럼 요청 실행 시간 제한이 있는
#            곳에서는 이 값을 쓰고, 워커는 실행 시간 제한이 없는 곳(Dockerfile
#            이미지를 올린 컨테이너 호스팅)에서 같은 DATABASE_URL로 띄운다.

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models.reading_job import (
    READING_JOB_DONE,
    READING_JOB_FAILED,
    READING_JOB_RUNNING,
    READING_JOB_WAITING,
    ReadingJob,
)
from app.services import reading

logger = logging.getLogger(__name__)

READING_WORKER_INLINE = "inline"
READING_WORKER_EXTERNAL = "external"
READING_WORKER_MODES = (READING_WORKER_INLINE, READING_WORKER_EXTERNAL)

# [제안] 값. 실제 판독 소요 시간을 잰 뒤 팀이 정한다
MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=10)

GAVE_UP_MESSAGE = "명세서를 판독하지 못했습니다"


@dataclass(frozen=True)
class ClaimedJob:
    id: int
    inspection_id: int
    attempts: int


def worker_mode() -> str:
    mode = os.environ.get("READING_WORKER") or READING_WORKER_INLINE
    if mode not in READING_WORKER_MODES:
        allowed = ", ".join(READING_WORKER_MODES)
        raise RuntimeError(f"READING_WORKER는 {allowed} 중 하나여야 합니다: {mode}")
    return mode


def check_reading_worker_setup() -> None:
    """앱이 시작할 때 부른다. 값이 틀리면 바로 멈추고, external이면 워커가
    따로 있어야 한다는 것을 로그로 알린다."""
    if worker_mode() == READING_WORKER_EXTERNAL:
        logger.info(
            "READING_WORKER=external: 판독은 별도 워커(python -m app.worker)가 "
            "처리합니다. 워커가 없으면 검수 건이 `판독 중`에 머뭅니다"
        )


def enqueue(db: Session, inspection_id: int, document_id: int) -> ReadingJob:
    """판독 작업을 넣는다. 커밋은 부른 쪽(업로드 API)이 상태 변경과 함께 한다."""
    job = ReadingJob(
        inspection_id=inspection_id,
        document_id=document_id,
        status=READING_JOB_WAITING,
        attempts=0,
    )
    db.add(job)
    return job


def claim_next_job() -> ClaimedJob | None:
    """가장 오래된 `대기` 작업(또는 너무 오래 `처리 중`인 작업)을 잡아
    `처리 중`으로 바꾸고 돌려준다. 없으면 None."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        job = db.scalars(
            select(ReadingJob)
            .where(
                or_(
                    ReadingJob.status == READING_JOB_WAITING,
                    and_(
                        ReadingJob.status == READING_JOB_RUNNING,
                        ReadingJob.started_at < now - STALE_AFTER,
                    ),
                )
            )
            .order_by(ReadingJob.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if job is None:
            return None
        job.status = READING_JOB_RUNNING
        job.started_at = now
        job.attempts += 1
        claimed = ClaimedJob(job.id, job.inspection_id, job.attempts)
        db.commit()
        return claimed


def _finish(job_id: int, status: str, error: str | None = None) -> None:
    with SessionLocal() as db:
        job = db.get(ReadingJob, job_id)
        if job is None:
            return
        job.status = status
        job.last_error = error
        if status == READING_JOB_WAITING:
            job.started_at = None
        else:
            job.finished_at = datetime.now(timezone.utc)
        db.commit()


def _give_up(job: ClaimedJob, error: str | None) -> None:
    logger.error(
        "판독 작업 %s(검수 건 %s)을 %s번 시도해도 끝내지 못해 실패로 처리합니다",
        job.id,
        job.inspection_id,
        job.attempts,
    )
    reading.fail_reading(job.inspection_id, GAVE_UP_MESSAGE)
    _finish(job.id, READING_JOB_FAILED, error)


def process_job(job: ClaimedJob) -> None:
    """잡은 작업 1건을 판독한다. 판독 성공·실패(OCR·LLM 실패 포함)는
    run_reading()이 검수 건 상태와 알림으로 남기고, 여기서는 작업을 `완료`로 둔다.
    run_reading() 밖으로 오류가 나오면(DB 오류 등) 다시 대기열에 넣는다."""
    if job.attempts > MAX_ATTEMPTS:
        # 처리 중에 프로세스가 계속 죽어 시도 횟수를 넘긴 작업
        _give_up(job, "처리 중에 워커가 멈춤")
        return
    try:
        reading.run_reading(job.inspection_id)
    except Exception as exc:
        logger.exception("판독 작업 %s 처리 중 오류", job.id)
        if job.attempts >= MAX_ATTEMPTS:
            _give_up(job, repr(exc))
        else:
            _finish(job.id, READING_JOB_WAITING, repr(exc))
        return
    _finish(job.id, READING_JOB_DONE)


def run_next() -> bool:
    """작업 1건을 꺼내 처리한다. 꺼낼 작업이 없었으면 False."""
    job = claim_next_job()
    if job is None:
        return False
    process_job(job)
    return True


def drain() -> int:
    """대기열이 빌 때까지 처리하고, 처리한 작업 수를 돌려준다."""
    count = 0
    while run_next():
        count += 1
    return count
