# OCR 단계: 명세서 원본(사진·PDF)에서 글자를 읽는다.
# LLM은 글자를 읽지 않는다. 글자는 여기서만 읽고, LLM 쪽에는 가린 텍스트만 넘긴다.
#
# OCR 엔진: 서버의 Tesseract(+PDF는 Poppler)로 정했다 (2026-12-02).
#  - 원본 사진·PDF를 외부 서비스로 보내지 않는다. 가린 글자만 LLM에 보낸다는
#    설계(가리기 → LLM)를 그대로 지킬 수 있다
#  - 사용료·API 키가 없다. 비교 실험(이슈 #31·#33, run_compare.py)도 이 엔진으로 했다
#  - 한계: 실험에서 글자를 꽤 틀렸다 (`2박스`→`2HtA` 등). 정확도가 목표에 못 미치면
#    한국어에 강한 클라우드 OCR(예: CLOVA OCR)을 다시 검토한다. 그때는 원본이 외부로
#    나가므로 가리기 설계부터 다시 정해야 한다
#
# 환경변수 OCR_ENGINE으로 고른다.
#  - `local` (기본): Tesseract로 실제로 읽는다. 서버에 tesseract(kor·eng 언어 데이터),
#    pdftotext·pdftoppm이 있어야 한다 (Dockerfile 참고)
#  - `demo`: 사진·PDF를 읽지 않고 가상 명세서 텍스트를 돌려준다. 테스트·리허설에서
#    직접 지정할 때만 쓴다
#  - OCR_ENGINE이 없고 Vercel에서 돌 때(Vercel이 넣어 주는 VERCEL 환경변수가 있을 때)는
#    `demo`를 쓴다. Vercel(서버리스)에는 Tesseract를 설치할 수 없어서, 실제 판독용
#    컨테이너 호스팅을 정하기 전까지 Vercel 배포는 데모만 유지한다 (2026-12-02)
# 두 엔진 모두 text/plain 파일은 그 내용을 그대로 쓴다 (테스트·리허설용).

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

# HEIC(아이폰 기본 사진 형식)를 Pillow로 열 수 있게 한다
register_heif_opener()

logger = logging.getLogger(__name__)

DEFAULT_OCR_ENGINE = "local"

# EXIF Orientation 태그 번호. 휴대폰 사진은 픽셀은 눕혀 두고 이 태그로 회전을
# 표시하는 경우가 많은데, Tesseract는 이 태그를 보지 않는다.
_EXIF_ORIENTATION = 0x0112


class OcrError(Exception):
    """글자를 읽지 못했을 때. 검수 건은 `업로드 대기`로 돌아간다 (US-03)."""


class OcrEngine(Protocol):
    def read_text(self, path: Path, content_type: str) -> str: ...


def _read_plain_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise OcrError("글자를 읽을 수 없는 파일입니다") from exc


# 시드 #2·#4로 만든 가상 거래명세서 (실제 개인정보·사업자 정보 없음).
# 가리기 단계가 동작하는 것을 보이기 위해 가상 연락처 줄을 일부러 넣어 두었다.
DEMO_STATEMENT_TEXT = """\
거래명세서
공급자 (가상) 유제품 공급처 A
사업자등록번호 000-00-00000
담당자 홍길동 연락처 010-0000-0000
품목 수량 단가 금액
서울우유 1000ml 10개 × 2,650원 = 26,500원
합계 26,500원
"""


class DemoOcr:
    """테스트·리허설 전용. 사진·PDF를 실제로 읽지 않는다."""

    def read_text(self, path: Path, content_type: str) -> str:
        if content_type.startswith("text/"):
            return _read_plain_text(path)
        return DEMO_STATEMENT_TEXT


def _engine_name() -> str:
    name = os.environ.get("OCR_ENGINE")
    if name:
        return name
    if os.environ.get("VERCEL"):
        return "demo"
    return DEFAULT_OCR_ENGINE


def get_ocr_engine() -> OcrEngine:
    name = _engine_name()
    if name == "local":
        return LocalOcr()
    if name == "demo":
        return DemoOcr()
    raise RuntimeError(f"알 수 없는 OCR_ENGINE입니다: {name}")


def missing_ocr_programs(content_type: str | None = None) -> list[str]:
    """LocalOcr에 필요한데 서버에 없는 프로그램 이름.
    content_type이 없으면 사진·PDF에 필요한 것을 전부 본다."""
    if content_type == "application/pdf":
        needed = ["pdftotext", "pdftoppm", "tesseract"]
    elif content_type is None:
        needed = ["tesseract", "pdftotext", "pdftoppm"]
    else:
        needed = ["tesseract"]
    return [program for program in needed if shutil.which(program) is None]


def check_ocr_setup() -> None:
    """앱 시작 때 부른다. 판독이 돌기 전에 설정 문제를 로그로 알린다.
    요청은 막지 않는다."""
    name = _engine_name()
    if name == "demo":
        logger.warning(
            "OCR 엔진 demo: 사진·PDF를 읽지 않고 가상 명세서를 돌려줍니다. "
            "테스트·리허설·Vercel 데모에서만 쓰세요"
        )
    elif name == "local":
        missing = missing_ocr_programs()
        if missing:
            logger.warning(
                "OCR 프로그램이 없어 사진·PDF 판독이 실패합니다: %s "
                "(tesseract-ocr, tesseract-ocr-kor, poppler-utils 설치 필요, "
                "Dockerfile 참고)",
                ", ".join(missing),
            )


def _prepare_image(path: Path, directory: Path) -> Path:
    """Tesseract가 그대로 읽을 수 있게 맞춘 사진 경로를 돌려준다.
    - HEIC(아이폰 기본 형식)는 Tesseract가 못 읽으므로 PNG로 바꾼다
    - EXIF 회전 정보가 있으면 실제로 돌려서 저장한다
    그 밖에는 원본을 그대로 쓴다 (글자 인식 결과를 바꾸는 보정은 하지 않는다)."""
    with Image.open(path) as image:
        orientation = image.getexif().get(_EXIF_ORIENTATION, 1)
        if image.format in ("JPEG", "PNG") and orientation == 1:
            return path
        upright = ImageOps.exif_transpose(image)
        if upright.mode not in ("1", "L", "LA", "RGB", "RGBA"):
            upright = upright.convert("RGB")
        prepared = directory / "photo.png"
        upright.save(prepared, format="PNG")
        return prepared


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        command, capture_output=True, text=True, check=True, timeout=timeout
    )


class LocalOcr:
    """서버의 Tesseract와 Poppler로 원본을 외부에 전송하지 않고 읽는다."""

    def read_text(self, path: Path, content_type: str) -> str:
        if content_type == "text/plain":
            return _read_plain_text(path)
        missing = missing_ocr_programs(content_type)
        if missing:
            logger.error("OCR 프로그램을 찾지 못했습니다: %s", ", ".join(missing))
            raise OcrError("서버에 OCR 프로그램이 설치되어 있지 않습니다")
        try:
            with tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                if content_type == "application/pdf":
                    extracted = _run(
                        ["pdftotext", "-layout", str(path), "-"], timeout=45
                    ).stdout
                    if extracted.strip():
                        return extracted
                    prefix = str(directory / "page")
                    _run(["pdftoppm", "-png", "-r", "200", str(path), prefix], 90)
                    images = sorted(directory.glob("page-*.png"))
                else:
                    images = [_prepare_image(path, directory)]
                if not images:
                    raise OcrError("명세서 페이지를 읽을 수 없습니다")
                # 비교 실험(이슈 #31·#33) 결과: psm 기본값(3, 자동 레이아웃 분석)은
                # 표 양식에서 수량 칸을 통째로 놓치는 일이 있었다. psm 4(여러 줄의
                # 한 단만 있다고 가정)로 바꾸면 그 수량 칸은 살아나지만, 다른 표본
                # 하나에서 줄이 합쳐지는 손해가 있었다 — 어느 쪽도 완벽하지 않다.
                # 칸이 통째로 비는 쪽이 뒤 단계(LLM)에서 되살릴 수 없어 더 나쁘다고
                # 보고 4를 기본값으로 뒀다. 값을 바꾼 뒤에는 run_compare.py로 다시
                # 돌려 수치로 확인한다.
                psm = os.environ.get("OCR_TESSERACT_PSM", "4")
                text = "\n".join(
                    _run(
                        ["tesseract", str(image), "stdout", "-l", "kor+eng"]
                        + ["--psm", psm],
                        timeout=90,
                    ).stdout
                    for image in images
                )
        except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise OcrError("사진 파일을 열 수 없습니다") from exc
        except subprocess.CalledProcessError as exc:
            # 언어 데이터(kor)가 없을 때 등. 원인은 stderr에 있다
            stderr = (exc.stderr or "").strip()
            logger.error("OCR 명령 실패: %s: %s", exc.cmd[0], stderr)
            raise OcrError("서버 OCR 처리에 실패했습니다") from exc
        except (OSError, subprocess.SubprocessError) as exc:
            logger.exception("OCR 처리 실패")
            raise OcrError("서버 OCR 처리에 실패했습니다") from exc
        if not text.strip():
            raise OcrError("명세서에서 글자를 읽지 못했습니다")
        return text

