# 판독 워커: 판독 대기열(reading_jobs)을 계속 확인하며 작업을 꺼내 판독한다.
# API 서버를 READING_WORKER=external로 띄웠을 때 함께 띄운다
# (app/services/reading_queue.py). API 서버와 같은 DATABASE_URL을 쓴다.
#
# 실행:
#   python -m app.worker           대기열을 계속 확인한다 (Ctrl+C·SIGTERM으로 멈춤)
#   python -m app.worker --once    지금 쌓인 작업만 처리하고 끝낸다
# Docker 이미지에서는:
#   docker run -e DATABASE_URL=... ddakjaego-backend python -m app.worker
#
# 대기열 확인 간격은 READING_WORKER_POLL_SECONDS(기본 2초)로 바꾼다.
# 워커를 여러 개 띄워도 같은 작업을 두 번 처리하지 않는다 (SKIP LOCKED).

import argparse
import logging
import os
import signal
import time

from app import models  # noqa: F401  create_all()이 테이블을 알도록 모델을 불러온다
from app.db import Base, engine
from app.services import reading_queue
from app.services.ocr import check_ocr_setup

logger = logging.getLogger("app.worker")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="딱 재고 판독 워커")
    parser.add_argument(
        "--once", action="store_true", help="쌓인 작업만 처리하고 끝낸다"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )

    # API 서버보다 먼저 떠도 대기열 표가 있도록 한다 (main.py lifespan과 같음)
    Base.metadata.create_all(bind=engine)
    check_ocr_setup()

    if args.once:
        logger.info("판독 작업 %s건을 처리했습니다", reading_queue.drain())
        return

    poll_seconds = float(os.environ.get("READING_WORKER_POLL_SECONDS", "2"))
    stopping = False

    def stop(signum, _frame):
        nonlocal stopping
        logger.info("신호 %s를 받아 지금 작업을 마치고 멈춥니다", signum)
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    logger.info("판독 워커를 시작합니다 (확인 간격 %s초)", poll_seconds)
    while not stopping:
        try:
            if reading_queue.run_next():
                continue
        except Exception:
            # DB 연결이 잠깐 끊긴 경우 등. 워커는 멈추지 않고 다음 확인 때 다시 한다
            logger.exception("대기열을 확인하지 못했습니다")
        time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
