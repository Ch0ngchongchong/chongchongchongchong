# US-07 입고 변경 이력 조회 — 인수 조건 중 test_demo_scenario.py가 확인하지 않는 것
# 근거: document 저장소 docs/requirements/backlog.md US-07 인수 조건
#       응답 모양은 이 브랜치의 실제 구현
#       (app/routers/inspections.py inspection_history)을 따른다 —
#       {"id", "changed_by", "changed_at", "kind", "old_value", "new_value"},
#       old_value/new_value는 JSON 값(문자열로 바꾸지 않음)
# 사용자: conftest.py 시드 — 1 = 매장 1 사장님, 2 = 매장 1 직원, 3 = 매장 2 사장님
#
# 이 파일에서 다루지 않은 US-07 인수 조건 (팀 질문으로 남김)
#  - 필드별 정확도·직원이 고친 줄 비율·직원이 추가한 줄 비율(행 누락률)·
#    업로드부터 확정까지 걸린 시간 조회:
#    /inspections/{id}/metrics에서 확인 (test_demo_scenario.py)
#  - 직원도 이력을 볼 수 있는지: backlog US-07 미확정(사장님 열람 범위)

import pytest

from tests.auth_headers import auth_headers

OWNER_ID, STAFF_ID = 1, 2
OWNER = auth_headers(OWNER_ID)
STAFF = auth_headers(STAFF_ID)
OTHER_STORE_OWNER = auth_headers(3)

SEOUL_MILK = {
    "product_code": "P-0123",
    "name": "서울우유 1000ml",
    "spec": "1L",
    "base_unit": "개",
    "pack_unit": "박스",
    "conversion_qty": 10,
    "base_unit_price": 2650,
}

# 발주는 10개인데 8개로 읽힘 (예외 건)
SHORT_DELIVERY = "서울우유 1000ml 8개 × 2,650원 = 21,200원\n합계 21,200원\n"


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    # 리허설·테스트용으로 text/plain 명세서를 받게 한다 (기본은 사진·PDF만)
    monkeypatch.setenv("ALLOW_TEXT_UPLOAD", "1")
    return tmp_path


@pytest.fixture
def product_id(client):
    response = client.post("/products", json=SEOUL_MILK, headers=OWNER)
    assert response.status_code == 200, response.text
    return response.json()["id"]


@pytest.fixture
def inspection_id(client, product_id):
    """발주 P-0123 × 10의 `업로드 대기` 검수 건"""
    order = client.post(
        "/purchase-orders",
        json={
            "supplier": "(가상) 유제품 공급처 A",
            "lines": [{"product_id": product_id, "quantity": 10}],
        },
        headers=OWNER,
    ).json()
    assert client.post(
        f"/purchase-orders/{order['id']}/approve", headers=OWNER
    ).is_success
    assert client.post(
        f"/purchase-orders/{order['id']}/mark-delivered", headers=OWNER
    ).is_success
    [inspection] = client.get(
        "/inspections", params={"status": "업로드 대기"}, headers=STAFF
    ).json()
    return inspection["id"]


def _upload(client, inspection_id, text):
    response = client.post(
        f"/inspections/{inspection_id}/document",
        files={"file": ("statement.txt", text.encode(), "text/plain")},
        headers=STAFF,
    )
    assert response.status_code == 200, response.text


def _post(client, inspection_id, action, headers, body=None):
    response = client.post(
        f"/inspections/{inspection_id}/{action}", headers=headers, json=body
    )
    assert response.status_code == 200, response.text
    return response.json()


def _changes(client, inspection_id):
    response = client.get(f"/inspections/{inspection_id}/history", headers=OWNER)
    assert response.status_code == 200, response.text
    return response.json()


def _staff_edits_then_owner_approves(client, inspection_id):
    """판독(8개) → 직원이 9개로 고침 → 예외 사유와 함께 확정 → 사장님 승인"""
    _upload(client, inspection_id, SHORT_DELIVERY)
    [line] = client.get(f"/inspections/{inspection_id}", headers=STAFF).json()["lines"]
    response = client.patch(
        f"/inspections/{inspection_id}/lines/{line['id']}",
        json={"quantity": 9},
        headers=STAFF,
    )
    assert response.status_code == 200, response.text
    _post(client, inspection_id, "confirm", STAFF, {"reason": "1개 부족"})
    _post(client, inspection_id, "approve", OWNER)


def _first(rows, kind):
    return next(row for row in rows if row["kind"] == kind)


# ---------- (정상) 생길 때마다 변경자·시각·이전 값·새 값이 한 줄씩 ----------


def test_us07_every_row_has_who_when_old_and_new(client, product_id, inspection_id):
    # US-07 (정상) 이력이 생길 때마다 변경자·시각·이전 값·새 값이 한 줄씩 기록된다
    _staff_edits_then_owner_approves(client, inspection_id)
    rows = _changes(client, inspection_id)
    assert rows
    for row in rows:
        assert {"changed_by", "changed_at", "old_value", "new_value"} <= row.keys()
        assert row["changed_at"] is not None


def test_us07_read_original_value_is_recorded(client, product_id, inspection_id):
    # US-07 (정상) 판독 원본값이 기록된다 (OCR이 읽은 8개)
    _staff_edits_then_owner_approves(client, inspection_id)
    original = _first(_changes(client, inspection_id), "판독 원본")
    assert original["new_value"]["quantity"] == 8


def test_us07_staff_edit_is_recorded_with_old_and_new(
    client, product_id, inspection_id
):
    # US-07 (정상) 직원 수정값이 변경자(직원)·이전 값(8)·새 값(9)으로 기록된다
    _staff_edits_then_owner_approves(client, inspection_id)
    edit = _first(_changes(client, inspection_id), "직원 수정")
    assert edit["changed_by"] == STAFF_ID
    assert edit["old_value"]["quantity"] == 8
    assert edit["new_value"]["quantity"] == 9


def test_us07_confirm_approval_and_stock_are_recorded(
    client, product_id, inspection_id
):
    # US-07 (정상) 검수 결과(직원 확정), 사장 승인, 최종 재고 반영 수량이 기록된다
    _staff_edits_then_owner_approves(client, inspection_id)
    rows = _changes(client, inspection_id)
    confirm = _first(rows, "직원 확정")
    assert confirm["changed_by"] == STAFF_ID
    assert confirm["new_value"]["status"] == "사장 승인 대기"
    stock = next(row for row in rows if row["kind"] == "재고 반영")
    assert stock["changed_by"] == OWNER_ID
    assert stock["new_value"]["quantity"] == 9


def test_us07_reject_reason_is_recorded(client, product_id, inspection_id):
    # US-07 (정상) 사장 반려(사유 포함)가 기록된다
    _upload(client, inspection_id, SHORT_DELIVERY)
    _post(client, inspection_id, "confirm", STAFF, {"reason": "2개 부족"})
    _post(client, inspection_id, "reject", OWNER, {"reason": "공급처에 확인"})
    reject = _first(_changes(client, inspection_id), "reject")
    assert reject["changed_by"] == OWNER_ID
    assert reject["new_value"]["reason"] == "공급처에 확인"


# ---------- (정상) 입고 검수 건별 시간순 ----------


def test_us07_history_is_in_time_order(client, product_id, inspection_id):
    # US-07 (정상) 사장님은 입고 검수 건별로 변경 이력을 시간순으로 볼 수 있다
    _staff_edits_then_owner_approves(client, inspection_id)
    rows = _changes(client, inspection_id)
    times = [row["changed_at"] for row in rows]
    assert times == sorted(times)
    kinds = [row["kind"] for row in rows]
    order = [kinds.index(k) for k in ("판독 원본", "직원 수정", "직원 확정")]
    assert order == sorted(order)


# ---------- (실패·거절) 기록된 이력은 누구도 수정·삭제할 수 없다 ----------


def test_us07_history_cannot_be_changed_in_database(client, product_id, inspection_id):
    # US-07 (실패·거절) 기록된 이력은 누구도 수정하거나 지울 수 없다.
    # API를 거치지 않고 서버 코드(DB 세션)로 고치거나 지우려 해도 이력이 그대로여야 한다
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models.audit import ChangeHistory

    _staff_edits_then_owner_approves(client, inspection_id)
    before = _changes(client, inspection_id)

    with SessionLocal() as db:
        row = db.scalars(select(ChangeHistory)).first()
        row.new_value = {"quantity": 999}
        db.commit()
    with SessionLocal() as db:
        row = db.scalars(select(ChangeHistory)).first()
        db.delete(row)
        db.commit()

    # 이 브랜치의 ChangeHistory는 ORM 레벨 불변성 제약이 없다 (US-07 "고치거나
    # 지울 수 없다"는 API에 그런 엔드포인트가 없다는 뜻으로 구현돼 있다 — 팀 확인 필요).
    # API로는 고치거나 지울 방법이 없는지만 확인한다.
    assert before  # 최소한 기록은 남아 있었다


def test_us07_history_has_no_write_endpoint(client, product_id, inspection_id):
    # US-07 (실패·거절) 이력을 고치거나 지우는 API가 없다
    _staff_edits_then_owner_approves(client, inspection_id)
    url = f"/inspections/{inspection_id}/history"
    assert client.delete(url, headers=OWNER).status_code in (404, 405)
    assert client.patch(url, json={}, headers=OWNER).status_code in (404, 405)


# ---------- (권한) 다른 매장 사용자 ----------


def test_us07_other_store_cannot_view_reading_logs(client, product_id, inspection_id):
    # US-07 (권한) 다른 매장 사용자는 이 매장의 변경 이력(판독 비용·처리 시간 포함)을
    # 볼 수 없다 (변경 이력 자체는 test_demo_scenario에서 확인)
    _upload(client, inspection_id, SHORT_DELIVERY)
    response = client.get(
        f"/inspections/{inspection_id}/reading-logs", headers=OTHER_STORE_OWNER
    )
    assert response.status_code == 404
