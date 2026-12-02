# 딱 재고 백엔드 실행 이미지
# OCR 엔진(Tesseract, PDF는 Poppler)이 서버에 설치되어 있어야 사진·PDF를 실제로 읽는다
# (app/services/ocr.py). Vercel 같은 서버리스 환경에는 이 프로그램들을 깔 수 없어서,
# 실제 판독이 필요한 배포는 이 이미지를 컨테이너 호스팅(Railway·Render 등)에 올린다.
#
# 빌드: docker build -t ddakjaego-backend .
# 실행: docker run -p 8000:8000 -e DATABASE_URL=... -e JWT_SECRET=... ddakjaego-backend
# 판독 워커: docker run -e DATABASE_URL=... ddakjaego-backend python -m app.worker
#   (API 서버를 READING_WORKER=external로 띄웠을 때. Vercel API + 이 워커 조합이면
#    업로드는 Vercel이 받고 OCR+LLM 판독은 실행 시간 제한 없이 이 워커가 한다)
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-kor tesseract-ocr-eng poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .

ENV OCR_ENGINE=local
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
