# 판독 대기열 (미팅1 피드백 11, backlog 11: 업로드 → 대기열 → 판독 → 결과 알림)
# app/services/reading_queue.py, app/worker.py
# 사용자: conftest.py 시드 — 1 = 매장 1 사장님, 2 = 매장 1 직원

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models.reading_job import ReadingJob
from app.services import reading, reading_queue
from app.services.reading import READING_DONE_MESSAGE
from tests.auth_headers import auth_headers

OWNER = auth_headers(1)
STAFF = auth_headers(2)

SEOUL_MILK = {
    "product_code": "P-0123",
    "name": "서울우유 1000ml",
    "spec": "1L",
    "base_unit": "개",
    "pack_unit": "박스",
    "conversion_qty": 10,
    "base_unit_price": 2650,
}
MATCHING = "서울우유 1000ml 10개 × 2,650원 = 26,500원\n합계 26,500원\n"


@pytest.fixture(autouse=True)
def allow_text_upload(monkeypatch):
    monkeypatch.setenv("ALLOW_TEXT_UPLOAD", "1")
    monkeypatch.delenv("READING_WORKER", raising=False)


@pytest.fixture
def external_worker(monkeypatch):
    """API 서버는 넣기만 하고, 워커가 따로 꺼내는 설정 (Vercel 배포용)."""
    monkeypatch.setenv("READING_WORKER", "external")


@pytest.fixture
def inspection_id(client):
    product_id = client.post("/products", json=SEOUL_MILK, headers=OWNER).json()["id"]
    order_id = client.post(
        "/purchase-orders",
        json={"lines": [{"product_id": product_id, "quantity": 10}]},
        headers=OWNER,
    ).json()["id"]
    client.post(f"/purchase-orders/{order_id}/approve", headers=OWNER)
    client.post(f"/purchase-orders/{order_id}/mark-delivered", headers=OWNER)
    [inspection] = client.get(
        "/inspections", params={"status": "업로드 대기"}, headers=STAFF
    ).json()
    return inspection["id"]


def upload(client, inspection_id, text=MATCHING):
    response = client.post(
        f"/inspections/{inspection_id}/document",
        files={"file": ("statement.txt", text.encode(), "text/plain")},
        headers=STAFF,
    )
    assert response.status_code == 200, response.text
    return response.json()


def status(client, inspection_id):
    return client.get(f"/inspections/{inspection_id}", headers=STAFF).json()["status"]


def notifications(client):
    return [n["message"] for n in client.get("/notifications", headers=STAFF).json()]


def jobs():
    with SessionLocal() as db:
        return [
            (job.status, job.attempts)
            for job in db.scalars(select(ReadingJob).order_by(ReadingJob.id))
        ]


# ---------- 업로드 → 대기열 ----------


def test_upload_puts_reading_job_in_queue(client, inspection_id):
    # 기본(inline): 업로드한 서버가 응답 뒤 대기열을 비운다
    upload(client, inspection_id)

    assert jobs() == [("완료", 1)]
    assert status(client, inspection_id) == "직원 확인 대기"
    assert notifications(client) == [READING_DONE_MESSAGE]


def test_external_worker_upload_only_enqueues(client, inspection_id, external_worker):
    # Vercel 설정: 업로드 요청은 넣기만 하고 바로 끝난다 (실행 시간 제한을 피함)
    assert upload(client, inspection_id)["status"] == "판독 중"

    assert jobs() == [("대기", 0)]
    assert status(client, inspection_id) == "판독 중"
    assert notifications(client) == []

    # 워커가 꺼내 판독하고 결과 알림을 남긴다
    assert reading_queue.drain() == 1

    assert jobs() == [("완료", 1)]
    assert status(client, inspection_id) == "직원 확인 대기"
    assert notifications(client) == [READING_DONE_MESSAGE]


def test_worker_command_once_processes_queue(client, inspection_id, external_worker):
    from app.worker import main

    upload(client, inspection_id)
    main(["--once"])

    assert status(client, inspection_id) == "직원 확인 대기"


def test_read_failure_still_finishes_job(client, inspection_id, external_worker):
    # OCR·정리 실패는 판독 결과다. 작업은 끝나고 검수 건은 `업로드 대기` + 알림
    upload(client, inspection_id, "흐릿함")
    reading_queue.drain()

    assert jobs() == [("완료", 1)]
    assert status(client, inspection_id) == "업로드 대기"
    [message] = notifications(client)
    assert "다시 올려" in message


# ---------- 꺼내기 ----------


def test_same_job_is_not_claimed_twice(client, inspection_id, external_worker):
    upload(client, inspection_id)

    first = reading_queue.claim_next_job()
    assert first is not None
    assert reading_queue.claim_next_job() is None


def test_job_locked_by_another_worker_is_skipped(
    client, inspection_id, external_worker
):
    # 다른 워커가 막 잡으려고 행을 잠근 작업은 기다리지 않고 건너뛴다 (SKIP LOCKED)
    upload(client, inspection_id)
    with SessionLocal() as other_worker:
        other_worker.scalars(select(ReadingJob).with_for_update()).all()
        assert reading_queue.claim_next_job() is None
        other_worker.rollback()

    assert reading_queue.claim_next_job() is not None


def test_jobs_are_claimed_oldest_first(client, inspection_id, external_worker):
    upload(client, inspection_id)
    with SessionLocal() as db:
        [only] = db.scalars(select(ReadingJob)).all()
        # 같은 검수 건의 작업을 하나 더 넣은 것처럼 만든다
        later = ReadingJob(
            inspection_id=only.inspection_id, document_id=only.document_id
        )
        db.add(later)
        db.commit()
        first_id, later_id = only.id, later.id

    assert reading_queue.claim_next_job().id == first_id
    assert reading_queue.claim_next_job().id == later_id


def test_stale_running_job_is_claimed_again(client, inspection_id, external_worker):
    # 처리하던 워커가 죽어 `처리 중`에 오래 머문 작업은 다시 꺼낸다
    upload(client, inspection_id)
    claimed = reading_queue.claim_next_job()
    assert reading_queue.claim_next_job() is None

    with SessionLocal() as db:
        job = db.get(ReadingJob, claimed.id)
        job.started_at -= reading_queue.STALE_AFTER + timedelta(minutes=1)
        db.commit()

    again = reading_queue.claim_next_job()
    assert (again.id, again.attempts) == (claimed.id, 2)
    reading_queue.process_job(again)

    assert jobs() == [("완료", 2)]
    assert status(client, inspection_id) == "직원 확인 대기"


# ---------- 다시 하기 ----------


def test_unexpected_error_is_retried(
    client, inspection_id, external_worker, monkeypatch
):
    real_run_reading = reading.run_reading
    calls = []

    def flaky(inspection_id):
        calls.append(inspection_id)
        if len(calls) == 1:
            raise ConnectionError("DB 연결이 잠깐 끊김")
        real_run_reading(inspection_id)

    monkeypatch.setattr(reading, "run_reading", flaky)
    upload(client, inspection_id)

    assert reading_queue.drain() == 2
    assert jobs() == [("완료", 2)]
    assert status(client, inspection_id) == "직원 확인 대기"


def test_gives_up_after_max_attempts(
    client, inspection_id, external_worker, monkeypatch
):
    def always_fails(_inspection_id):
        raise ConnectionError("DB 연결이 끊김")

    monkeypatch.setattr(reading, "run_reading", always_fails)
    upload(client, inspection_id)

    assert reading_queue.drain() == reading_queue.MAX_ATTEMPTS
    assert jobs() == [("실패", reading_queue.MAX_ATTEMPTS)]
    # `판독 중`에 영원히 머물지 않고 다시 올려 달라는 알림을 남긴다
    assert status(client, inspection_id) == "업로드 대기"
    [message] = notifications(client)
    assert "다시 올려" in message


def test_gives_up_when_worker_keeps_dying(client, inspection_id, external_worker):
    # 처리 중에 워커가 MAX_ATTEMPTS번 죽은 작업은 다시 판독하지 않고 실패로 돌린다
    upload(client, inspection_id)
    claimed = reading_queue.claim_next_job()
    with SessionLocal() as db:
        job = db.get(ReadingJob, claimed.id)
        job.attempts = reading_queue.MAX_ATTEMPTS
        job.started_at -= reading_queue.STALE_AFTER + timedelta(minutes=1)
        db.commit()

    assert reading_queue.drain() == 1
    assert jobs() == [("실패", reading_queue.MAX_ATTEMPTS + 1)]
    assert status(client, inspection_id) == "업로드 대기"


# ---------- 설정 ----------


def test_unknown_worker_mode_is_rejected(monkeypatch):
    monkeypatch.setenv("READING_WORKER", "celery")
    with pytest.raises(RuntimeError):
        reading_queue.worker_mode()
