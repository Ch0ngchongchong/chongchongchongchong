# 거래처 API 테스트 (GET/POST /suppliers, PATCH/DELETE /suppliers/{id})
# 계약: 프론트 README — GET은 배열, POST/PATCH는 저장된 객체, DELETE는 204.
# 필드는 camelCase { id, name, category, deliveryDays, orderCutoff, since }.

import pytest

from tests.auth_headers import auth_headers

OWNER_1 = auth_headers(1)
STAFF_1 = auth_headers(2)
OWNER_2 = auth_headers(3)


@pytest.fixture
def supplier():
    return {
        "name": "(가상) 유제품 공급처 A",
        "category": "유제품",
        "deliveryDays": "월·수·금",
        "orderCutoff": "전날 18:00",
        "since": "2025-03-01",
    }


def _create(client, body, headers=OWNER_1):
    response = client.post("/suppliers", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_created_supplier_is_returned_and_listed(client, supplier):
    created = _create(client, supplier)
    assert set(created) == {
        "id",
        "name",
        "category",
        "deliveryDays",
        "orderCutoff",
        "since",
    }
    assert {k: v for k, v in created.items() if k != "id"} == supplier

    response = client.get("/suppliers", headers=OWNER_1)
    assert response.status_code == 200
    assert response.json() == [created]


def test_only_name_is_required_and_blank_optionals_become_null(client):
    # 프론트 폼은 비워 둔 칸을 ""로 보낸다
    created = _create(
        client,
        {
            "name": "공급처 B",
            "category": "",
            "deliveryDays": "",
            "orderCutoff": "",
            "since": "",
        },
    )
    assert created["name"] == "공급처 B"
    assert created["category"] is None
    assert created["deliveryDays"] is None
    assert created["orderCutoff"] is None
    assert created["since"] is None


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"name": "   "}, {"name": None}])
def test_missing_name_is_rejected(client, body):
    response = client.post("/suppliers", json=body, headers=OWNER_1)
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "REQUIRED_FIELD_MISSING"


def test_invalid_since_date_is_rejected(client):
    response = client.post(
        "/suppliers", json={"name": "공급처", "since": "어제"}, headers=OWNER_1
    )
    assert response.status_code == 422


def test_other_store_suppliers_are_not_visible(client, supplier):
    created = _create(client, supplier)
    assert client.get("/suppliers", headers=OWNER_2).json() == []

    patch = client.patch(
        f"/suppliers/{created['id']}", json={"name": "x"}, headers=OWNER_2
    )
    assert patch.status_code == 404
    assert patch.json()["error"]["code"] == "SUPPLIER_NOT_FOUND"

    delete = client.delete(f"/suppliers/{created['id']}", headers=OWNER_2)
    assert delete.status_code == 404


def test_patch_changes_only_sent_fields(client, supplier):
    created = _create(client, supplier)
    response = client.patch(
        f"/suppliers/{created['id']}",
        json={"deliveryDays": "화·목", "since": ""},
        headers=OWNER_1,
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["deliveryDays"] == "화·목"
    assert updated["since"] is None
    assert updated["name"] == supplier["name"]
    assert updated["category"] == supplier["category"]


def test_patch_cannot_blank_name(client, supplier):
    created = _create(client, supplier)
    response = client.patch(
        f"/suppliers/{created['id']}", json={"name": " "}, headers=OWNER_1
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "REQUIRED_FIELD_MISSING"


def test_delete_returns_204_and_removes_from_list(client, supplier):
    created = _create(client, supplier)
    response = client.delete(f"/suppliers/{created['id']}", headers=OWNER_1)
    assert response.status_code == 204
    assert response.content == b""
    assert client.get("/suppliers", headers=OWNER_1).json() == []

    again = client.delete(f"/suppliers/{created['id']}", headers=OWNER_1)
    assert again.status_code == 404


def test_staff_can_list_but_not_change(client, supplier):
    created = _create(client, supplier)
    assert client.get("/suppliers", headers=STAFF_1).json() == [created]

    for response in (
        client.post("/suppliers", json=supplier, headers=STAFF_1),
        client.patch(
            f"/suppliers/{created['id']}", json={"name": "x"}, headers=STAFF_1
        ),
        client.delete(f"/suppliers/{created['id']}", headers=STAFF_1),
    ):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN_ROLE"


def test_requires_auth(client):
    assert client.get("/suppliers").status_code == 401
