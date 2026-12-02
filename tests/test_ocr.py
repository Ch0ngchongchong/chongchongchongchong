# OCR 단계 (app/services/ocr.py)
# 운영 기본 엔진은 Tesseract(`local`)다. 다른 테스트는 conftest.py에서 OCR_ENGINE=demo로
# 고정하므로, 기본값과 실제 엔진 동작은 이 파일에서 확인한다.
# Tesseract가 없는 개발 PC에서는 실제로 읽는 테스트만 건너뛴다
# (Dockerfile 이미지에는 있다).

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from app.services import ocr
from app.services.ocr import DemoOcr, LocalOcr, OcrError, get_ocr_engine
from tests.test_us03_reading import OWNER, SEOUL_MILK, STAFF

FIXTURES = Path(__file__).parent / "fixtures" / "ocr_llm_compare" / "statements"


def _has_korean_tesseract() -> bool:
    if shutil.which("tesseract") is None:
        return False
    langs = subprocess.run(
        ["tesseract", "--list-langs"], capture_output=True, text=True
    ).stdout.split()
    return "kor" in langs


needs_tesseract = pytest.mark.skipif(
    not _has_korean_tesseract(), reason="Tesseract(kor)가 설치되어 있지 않음"
)


@pytest.fixture
def statement_image():
    with Image.open(FIXTURES / "01-dairy.png") as image:
        return image.convert("RGB")


# ---------- 엔진 고르기 ----------


@pytest.mark.parametrize("structurer", [None, "rule", "openai"])
def test_default_engine_is_tesseract(monkeypatch, structurer):
    # OCR_ENGINE을 주지 않으면 정리기 종류와 상관없이 실제 OCR(Tesseract)을 쓴다
    monkeypatch.delenv("OCR_ENGINE", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    if structurer is None:
        monkeypatch.delenv("STRUCTURER", raising=False)
    else:
        monkeypatch.setenv("STRUCTURER", structurer)
    assert isinstance(get_ocr_engine(), LocalOcr)


def test_demo_engine_only_when_set(monkeypatch):
    monkeypatch.setenv("OCR_ENGINE", "demo")
    assert isinstance(get_ocr_engine(), DemoOcr)


def test_vercel_defaults_to_demo(monkeypatch):
    # Vercel에는 Tesseract를 설치할 수 없어, 따로 정하지 않으면 데모만 유지한다
    monkeypatch.delenv("OCR_ENGINE", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert isinstance(get_ocr_engine(), DemoOcr)


def test_ocr_engine_setting_wins_on_vercel(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("OCR_ENGINE", "local")
    assert isinstance(get_ocr_engine(), LocalOcr)


def test_unknown_engine_is_rejected(monkeypatch):
    monkeypatch.setenv("OCR_ENGINE", "cloud")
    with pytest.raises(RuntimeError):
        get_ocr_engine()


# ---------- LocalOcr ----------


def test_plain_text_is_used_as_is(tmp_path):
    path = tmp_path / "statement.txt"
    path.write_text("서울우유 1000ml 10개 × 2,650원 = 26,500원", encoding="utf-8")
    assert LocalOcr().read_text(path, "text/plain") == path.read_text(encoding="utf-8")


def test_missing_tesseract_gives_clear_error(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr.shutil, "which", lambda _: None)
    with pytest.raises(OcrError, match="OCR 프로그램이 설치되어 있지 않습니다"):
        LocalOcr().read_text(tmp_path / "photo.jpg", "image/jpeg")


def test_broken_photo_gives_clear_error(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: f"/usr/bin/{name}")
    path = tmp_path / "photo.jpg"
    path.write_bytes(b"\xff\xd8\xff not really a jpeg")
    with pytest.raises(OcrError, match="사진 파일을 열 수 없습니다"):
        LocalOcr().read_text(path, "image/jpeg")


def test_upright_png_is_passed_through(tmp_path):
    source = FIXTURES / "01-dairy.png"
    assert ocr._prepare_image(source, tmp_path) == source


def test_exif_rotated_photo_is_turned_upright(tmp_path, statement_image):
    # 휴대폰 사진처럼 픽셀은 누워 있고 EXIF Orientation=6(시계방향 90도 돌려 보라)
    path = tmp_path / "photo.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    statement_image.rotate(90, expand=True).save(path, exif=exif)

    prepared = ocr._prepare_image(path, tmp_path)

    with Image.open(prepared) as image:
        assert image.size == statement_image.size


def test_heic_photo_is_converted(tmp_path, statement_image):
    path = tmp_path / "photo.heic"
    statement_image.save(path, format="HEIF")

    prepared = ocr._prepare_image(path, tmp_path)

    assert prepared.suffix == ".png"
    with Image.open(prepared) as image:
        assert image.format == "PNG"
        assert image.size == statement_image.size


@needs_tesseract
@pytest.mark.parametrize(
    ("filename", "content_type", "save_as"),
    [
        ("photo.png", "image/png", "PNG"),
        ("photo.heic", "image/heic", "HEIF"),
        ("scan.pdf", "application/pdf", "PDF"),  # 글자 층이 없는 스캔 PDF
    ],
)
def test_reads_real_statement(tmp_path, statement_image, filename, content_type,
                              save_as):
    path = tmp_path / filename
    statement_image.save(path, format=save_as)

    text = LocalOcr().read_text(path, content_type)

    assert "거래명세서" in text
    assert "53,000" in text


# ---------- 판독 흐름 ----------


@pytest.fixture
def inspection_id(client):
    product = client.post("/products", json=SEOUL_MILK, headers=OWNER).json()
    order = client.post(
        "/purchase-orders",
        json={
            "supplier": "(가상) 유제품 공급처 A",
            "lines": [{"product_id": product["id"], "quantity": 10}],
        },
        headers=OWNER,
    ).json()
    client.post(f"/purchase-orders/{order['id']}/approve", headers=OWNER)
    client.post(f"/purchase-orders/{order['id']}/mark-delivered", headers=OWNER)
    [inspection] = client.get(
        "/inspections", params={"status": "업로드 대기"}, headers=STAFF
    ).json()
    return inspection["id"]


def test_photo_is_not_replaced_with_demo_text_by_default(
    monkeypatch, client, inspection_id
):
    # 기본 엔진에서 OCR 프로그램이 없으면 가상 명세서로 넘어가지 않고 판독 실패로
    # `업로드 대기`에 돌아간다
    # (예전 기본값 demo는 가상 명세서로 `직원 확인 대기`가 됐다)
    monkeypatch.delenv("OCR_ENGINE", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(ocr.shutil, "which", lambda _: None)

    response = client.post(
        f"/inspections/{inspection_id}/document",
        files={"file": ("photo.jpg", b"\xff\xd8\xff photo", "image/jpeg")},
        headers=STAFF,
    )
    assert response.status_code == 200, response.text

    inspection = client.get(f"/inspections/{inspection_id}", headers=STAFF).json()
    assert inspection["status"] == "업로드 대기"
    assert inspection["document"]["read_error"] == (
        "서버에 OCR 프로그램이 설치되어 있지 않습니다. 명세서를 다시 올려 주세요"
    )
