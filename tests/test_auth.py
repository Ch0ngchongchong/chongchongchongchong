# 로그인(JWT) — 2026-11-24 추가. 2026-12-01: X-User-Id 헤더는 기본으로
# 꺼져 있고, 환경변수 ALLOW_X_USER_ID_HEADER가 켜진 로컬 개발에서만 받는다.
# (JWT_SECRET 테스트 값과 ALLOW_X_USER_ID_HEADER 끔은 conftest.py가 정한다.)
# 사용자: conftest.py 시드 — 1 = 매장 1 사장님, 2 = 매장 1 직원, 3 = 매장 2 사장님

import pytest

OWNER = {"X-User-Id": "1"}


@pytest.fixture
def allow_x_user_id(monkeypatch):
    """로컬 개발처럼 X-User-Id 헤더를 켠다."""
    monkeypatch.setenv("ALLOW_X_USER_ID_HEADER", "1")


def _register(client, store_user_id, password="pw1234"):
    return client.post(
        "/auth/register-password",
        json={"store_user_id": store_user_id, "password": password},
    )


def _login(client, store_user_id, password="pw1234"):
    return client.post(
        "/auth/login",
        json={"store_user_id": store_user_id, "password": password},
    )


def test_register_then_login_returns_token(client):
    assert _register(client, 1).status_code == 200
    response = _login(client, 1)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]


def test_cannot_register_password_twice(client):
    _register(client, 1)
    response = _register(client, 1, password="other")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PASSWORD_ALREADY_SET"


def test_login_without_password_set_is_rejected(client):
    response = _login(client, 1)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_with_wrong_password_is_rejected(client):
    _register(client, 1)
    response = _login(client, 1, password="wrong")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_bearer_token_authenticates_like_x_user_id(client):
    _register(client, 2)
    token = _login(client, 2).json()["access_token"]
    response = client.get(
        "/products", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    # 직원(2)이 상품을 수정하려 하면 X-User-Id로 할 때와 똑같이 거절된다
    response = client.post(
        "/products",
        json={"product_code": "P-9999"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200  # 등록은 역할 제한이 없다 (기존 동작)


def test_invalid_bearer_token_is_rejected(client):
    response = client.get(
        "/products", headers={"Authorization": "Bearer not-a-real-token"}
    )
    assert response.status_code == 401


def test_x_user_id_is_rejected_by_default(client):
    # 운영 기본값: 아무 id나 보내 다른 사람으로 인증되는 걸 막는다
    response = client.get("/products", headers=OWNER)
    assert response.status_code == 401
    assert "Bearer" in response.json()["detail"]


def test_x_user_id_works_when_allowed(client, allow_x_user_id):
    # 로컬 개발(ALLOW_X_USER_ID_HEADER 켬)에서는 프론트가 옮겨 올 때까지 그대로 쓴다
    assert client.get("/products", headers=OWNER).status_code == 200


def test_unknown_x_user_id_is_rejected_when_allowed(client, allow_x_user_id):
    response = client.get("/products", headers={"X-User-Id": "999"})
    assert response.status_code == 401


def test_bearer_token_takes_priority_over_x_user_id(client, allow_x_user_id):
    # 둘 다 보내면 Authorization을 따른다 (사용자 2로 로그인했으면 2로 처리)
    _register(client, 2)
    token = _login(client, 2).json()["access_token"]
    response = client.patch(
        "/products/1",
        json={"name": "다른 이름"},
        headers={"Authorization": f"Bearer {token}", "X-User-Id": "1"},
    )
    # 상품이 없어 404거나 매장이 달라 생기는 오류가 아니라, 직원(2)이라
    # 수정 자체가 막혀야 한다 — X-User-Id(1, 사장님)를 따랐다면 통과했을 것
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_ROLE"
