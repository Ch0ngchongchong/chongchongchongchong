# 테스트에서 매장 사용자로 API를 부를 때 쓰는 헤더 (2026-12-01).
# X-User-Id 헤더는 기본으로 꺼져 있으므로(ALLOW_X_USER_ID_HEADER) 실제
# 프론트처럼 Authorization: Bearer <JWT>로 보낸다. JWT_SECRET은 conftest.py가
# 테스트용 값으로 정해 둔다. 로그인 API는 test_auth.py에서 따로 확인하고,
# 여기서는 토큰만 바로 만든다.

from app.services.auth import create_access_token


def auth_headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}
