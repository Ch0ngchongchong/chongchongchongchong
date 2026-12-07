# LLM에 보내기 전에 민감 정보를 가린다 (데모 '꼭 짚을 말' 3번, STACK.md).
# 원본 사진은 애초에 LLM 단계로 넘기지 않고(reading.py), OCR 텍스트에서
# 거래처 담당자 이름·연락처·사업자 정보를 지운다.
#
# 가리는 곳은 우리 서버다 (2026-12-02 결정, STACK.md). OCR을 서버의 Tesseract로
# 하기로 해서 휴대폰은 어차피 원본 사진을 우리 서버로 보낸다. 글자는 서버에서
# 처음 생기므로 기기 안에서는 글자를 가릴 수 없다. 지켜야 할 선은 '외부 LLM에는
# 가린 글자만 간다'이고, 그 선은 이 단계가 지킨다. OCR을 클라우드(외부)로 바꾸면
# 원본이 밖으로 나가므로 이 결정을 다시 정한다.
#
# 품목 줄을 지우면 판독이 틀어지므로, 품목 이름에 들어갈 수 있는 낱말
# (예: '은행' — 식재료 은행)은 줄을 빼는 낱말에 넣지 않는다.

import re

# 이 낱말이 들어간 줄은 통째로 뺀다 (담당자 이름처럼 패턴으로 잡기 어려운 값 때문)
_DROP_LINE_KEYWORDS = (
    "담당",
    "대표",
    "사업자",
    "등록번호",
    "주소",
    "연락처",
    "전화",
    "팩스",
    "이메일",
    "계좌",
    "입금",
    "예금주",
    "문의",
)

# 줄을 뺄 때도 날짜 조각은 살린다. '발행일 2026-11-17 · 사업자등록번호 …'처럼
# 한 줄에 날짜와 사업자 정보가 같이 있으면, 줄을 통째로 빼면 명세서 날짜가
# 사라지고 다른 날짜(로스팅일 등)만 남는다. 조각은 '·' '|' 같은 구분자로 나눈다.
# 날짜가 아닌 조각은 낱말이 없어도 살리지 않는다 (예: '담당 · 김가상'의 이름).
# Tesseract(kor)는 가운뎃점 '·'를 한글 아래아 'ㆍ'(U+318D)로 읽고 앞뒤 공백도
# 붙이므로(비교 실험 04·05번 표본, 이슈 #40) 'ㆍ'와 '∙'(U+2219)도 구분자로 본다.
_SEGMENT_SEPARATOR = re.compile(r"\s*[·•∙ㆍ|]\s*")
_DATE = re.compile(
    r"\d{4}\s*[-./년]\s*\d{1,2}\s*[-./월]\s*\d{1,2}"
)

_PATTERNS = (
    # 사업자등록번호 000-00-00000
    re.compile(r"\b\d{3}-\d{2}-\d{5}\b"),
    # 주민등록번호·법인등록번호 000000-0000000
    re.compile(r"\b\d{6}-\d{7}\b"),
    # 전화번호 010-0000-0000, 02-000-0000, (02) 000-0000, 01000000000
    re.compile(r"(?<!\d)\(?0\d{1,2}\)?[-. ]?\d{3,4}[-. ]?\d{4}\b"),
    # 대표번호 1588-0000
    re.compile(r"\b1[5-9]\d{2}-\d{4}\b"),
    # 이메일
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
)

MASK = "[가림]"


def _has_keyword(text: str) -> bool:
    return any(keyword in text for keyword in _DROP_LINE_KEYWORDS)


def _date_segments(line: str) -> str:
    """낱말 때문에 빼는 줄에서 날짜 조각만 남긴다. 없으면 빈 문자열."""
    return " · ".join(
        segment
        for segment in _SEGMENT_SEPARATOR.split(line)
        if _DATE.search(segment) and not _has_keyword(segment)
    )


def mask_sensitive(text: str) -> str:
    kept = []
    for line in text.splitlines():
        if _has_keyword(line):
            line = _date_segments(line)
            if not line:
                continue
        for pattern in _PATTERNS:
            line = pattern.sub(MASK, line)
        kept.append(line)
    return "\n".join(kept)
