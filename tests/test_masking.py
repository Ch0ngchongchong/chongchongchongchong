# 서버 가리기 규칙 (US-03 (LLM) 보내지 않을 정보, STACK.md 2026-12-02 결정).
# 값은 모두 가상이다.

import pytest

from app.services.masking import MASK, mask_sensitive


@pytest.mark.parametrize(
    "line",
    [
        "담당자 홍길동 연락처 010-0000-0000",
        "담당: 정가상 · Tel 010-0000-0004 · 납품처 (가상) 카페 1호점",
        "영업담당 박가상",
        "대표 김가상",
        "사업자등록번호 000-00-00000",
        "공급자 (가상) 푸른식자재 등록번호 234-56-78901",
        "주소 서울시 가상구 가상로 1",
        "전화 02-000-0000",
        "팩스 02-000-0001",
        "이메일 sales@example.com",
        "입금계좌 국민 000000-00-000000",
        "예금주 (가상) 푸른식자재",
        "문의 최가상 010-0000-0003",
        "담당 · 김가상",  # 구분자 뒤의 이름 조각도 남기지 않는다
        "담당: 정가상ㆍ16 010-0000-0004ㆍ납품처 (가상) 카페 1호점",  # OCR 글자
    ],
)
def test_lines_with_sensitive_keywords_are_dropped(line):
    masked = mask_sensitive(f"거래명세서\n{line}\n합계 26,500원")
    assert masked == "거래명세서\n합계 26,500원"


@pytest.mark.parametrize(
    "value",
    [
        "123-45-67890",  # 사업자등록번호
        "110111-1234567",  # 법인등록번호
        "010-0000-0000",
        "01000000000",
        "02-000-0000",
        "031.000.0000",
        "(02) 000-0000",
        "1588-0000",
        "sales@example.com",
    ],
)
def test_sensitive_values_without_keywords_are_masked(value):
    masked = mask_sensitive(f"(가상) 푸른식자재 {value}")
    assert value not in masked
    assert masked == f"(가상) 푸른식자재 {MASK}"


@pytest.mark.parametrize(
    "line",
    [
        "서울우유 1000ml 10개 × 2,650원 = 26,500원",
        "휘핑 1L×12 1 BOX 38,000 38,000",
        "은행 1kg 2 봉 12,000 24,000",  # 식재료 '은행'은 지우지 않는다
        "PK-0012 컵홀더 2 BOX 15,000 30,000",
        "발행일 2026-11-17",
        "작성일 2026.11.17",
        "공급가액 120,000 세액 12,000 합계 132,000",
    ],
)
def test_item_and_amount_lines_are_kept(line):
    assert mask_sensitive(line) == line


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("발행일 2026-11-17 · 사업자등록번호 456-78-90123", "발행일 2026-11-17"),
        ("출고일 2026/11/21 · 등록번호 567-89-01234", "출고일 2026/11/21"),
        ("작성일 2026년 11월 18일 | 담당 김가상 010-0000-0000", "작성일 2026년 11월 18일"),
        # 실제 OCR(Tesseract) 글자: '·'를 'ㆍ'(U+318D)로, 공백 없이 읽는다 (이슈 #40)
        ("발행일 2026-11-17ㆍ사업자등록번호 456-78-90123", "발행일 2026-11-17"),
        ("출고일 2026/11/21ㆍ등록번호 567-89-01234", "출고일 2026/11/21"),
    ],
)
def test_date_segment_survives_when_its_line_is_dropped(line, expected):
    # 명세서 날짜와 사업자 정보가 한 줄에 있어도 날짜는 LLM에 넘어간다
    # (줄을 통째로 빼면 04 원두 명세서는 로스팅일만 남아 날짜를 잘못 고른다)
    assert mask_sensitive(line) == expected


def test_sample_statement_keeps_items_and_hides_contacts():
    statement = "\n".join(
        [
            "거래명세서",
            "공급자 (가상) 유제품 공급처 A",
            "사업자등록번호 000-00-00000",
            "담당자 홍길동 연락처 010-0000-0000",
            "품목 수량 단가 금액",
            "서울우유 1000ml 10개 × 2,650원 = 26,500원",
            "합계 26,500원",
        ]
    )
    masked = mask_sensitive(statement)
    assert "홍길동" not in masked
    assert "000-00-00000" not in masked
    assert "010-0000-0000" not in masked
    assert "서울우유 1000ml 10개 × 2,650원 = 26,500원" in masked
    assert "합계 26,500원" in masked
