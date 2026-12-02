# 테스트 공통 설정 (US-08부터)
# 테스트는 실제 PostgreSQL에서 돌린다 (STACK.md: DB는 PostgreSQL).
# 테스트마다 테이블을 지우고 다시 만들기 때문에, 개발용 DB와 다른 DB를
# 환경변수 TEST_DATABASE_URL로 따로 지정해야 한다. 값은 코드에 쓰지 않는다.
# 형식: postgresql+psycopg://사용자:비밀번호@호스트:포트/DB이름

import os

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    raise pytest.UsageError(
        "환경변수 TEST_DATABASE_URL이 설정되지 않았습니다. "
        "개발용 DB와 다른 테스트 전용 DB 주소를 넣어 주세요."
    )

# app.db는 불러올 때 DATABASE_URL을 읽으므로, app을 불러오기 전에 테스트 DB로 바꿔 둔다.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

# 테스트 요청은 Authorization: Bearer로 보낸다 (tests/auth_headers.py).
# 토큰 서명용 시크릿은 테스트 전용 값으로 고정하고, X-User-Id 헤더는 운영과
# 같게 꺼 둔다 — X-User-Id가 켜진 동작은 test_auth.py에서만 켜서 확인한다.
os.environ["JWT_SECRET"] = "test-secret-do-not-use-in-prod-32bytes+"
os.environ.pop("ALLOW_X_USER_ID_HEADER", None)

# 운영 기본 OCR은 Tesseract(`local`)지만, 테스트는 가짜 사진 바이트를 올리고
# 가상 명세서로 흐름을 확인하므로 데모 엔진으로 고정한다.
# 실제 OCR 동작은 tests/test_ocr.py에서 따로 확인한다.
os.environ["OCR_ENGINE"] = "demo"

# 정리기는 OPENAI_API_KEY가 있으면 기본으로 `openai`가 된다. 개발 PC에 키가 있어도
# 테스트가 실제 OpenAI를 부르지 않게 `rule`로 고정한다. LLM 경로는 테스트마다
# STRUCTURER=openai와 가짜 OpenAI 클라이언트로 확인한다 (test_us03_reading.py).
os.environ["STRUCTURER"] = "rule"

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import StoreUser  # noqa: E402

# DATA-MODEL.md 시드 #1: (가) store 1 사장님 / (나) store 1 직원 / (다) store 2 사장님
# 4번은 '담당 입고 건' 제한 테스트용으로 추가한 store 1의 또 다른 직원이다.
SEED_USERS = [
    {"id": 1, "store_id": 1, "role": "사장님"},
    {"id": 2, "store_id": 1, "role": "직원"},
    {"id": 3, "store_id": 2, "role": "사장님"},
    {"id": 4, "store_id": 1, "role": "직원"},
]

# 테스트에서 store=1, store=2로 부를 때 쓰는 사용자 (각 매장의 사장님)
OWNER_ID_BY_STORE = {1: 1, 2: 3}


@pytest.fixture
def client():
    """테스트마다 빈 테이블 + 시드 사용자로 시작하는 테스트 클라이언트."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        db.add_all(StoreUser(**user) for user in SEED_USERS)
        db.commit()
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)
