"""myAISky 백엔드: 기상청 초단기실황 데이터를 받아 대시보드 화면과 /api/weather 응답을 제공합니다.

실행 방법은 파일 맨 아래 안내를 참고하세요.
"""

import logging
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "index.html"
IMAGES_DIR = BASE_DIR / "images"

# 기상청 단기예보 조회서비스의 초단기실황 조회 주소
KMA_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
KMA_TIMEOUT_SECONDS = 5
KST = timezone(timedelta(hours=9))

# 환경 변수: 기상청(공공데이터포털) 인증키, 격자 좌표, 지역 이름
# 기본 좌표는 서울(nx=60, ny=127)입니다.
ENV_SERVICE_KEY = "KMA_SERVICE_KEY"
ENV_NX = "KMA_NX"
ENV_NY = "KMA_NY"
ENV_LOCATION_NAME = "KMA_LOCATION_NAME"

# 오류 메시지는 상수로 모아 둡니다.
MSG_KMA_REQUEST_FAILED = "기상청 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."
MSG_KMA_RESPONSE_INVALID = "기상청 응답을 읽지 못했어요. 인증키와 좌표를 확인해 주세요."
MSG_INTERNAL_ERROR = "요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요."

# 강수형태(PTY) 코드를 사람이 읽을 수 있는 말로 바꿉니다.
PRECIPITATION_LABELS = {
    "0": "강수 없음",
    "1": "비",
    "2": "비/눈",
    "3": "눈",
    "5": "빗방울",
    "6": "빗방울/눈날림",
    "7": "눈날림",
}

logger = logging.getLogger("myAISky")
logging.basicConfig(level=logging.INFO)


class KmaError(Exception):
    """기상청 API 호출이나 응답 해석에 실패했을 때 쓰는 앱 전용 예외입니다."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class WeatherResponse(BaseModel):
    """/api/weather 가 돌려주는 현재 기상 데이터 모양입니다."""

    location: str
    temperature: float  # 기온 (°C)
    humidity: float  # 습도 (%)
    wind_speed: float  # 풍속 (m/s)
    precipitation_code: str  # 강수형태 코드 (PTY)
    condition: str  # 화면에 보여 줄 상태 문구
    observed_at: str  # 관측 기준 시각 (YYYY-MM-DD HH:MM:SS)
    source: str  # "kma" 또는 "demo"


def build_base_datetime(now):
    """초단기실황 기준 날짜와 시각을 계산합니다.

    기상청은 매시 40분에 실황을 갱신하므로, 40분 이전이면 한 시간 전 정시를 기준으로 삼습니다.
    """
    if now.minute < 40:
        now = now - timedelta(hours=1)
    return now.strftime("%Y%m%d"), now.strftime("%H00")


def fetch_current_weather(service_key, nx, ny, now):
    """기상청 초단기실황 API를 호출해 항목 값을 {카테고리: 값} 형태로 돌려줍니다.

    실패하면 KmaError를 던집니다.
    """
    base_date, base_time = build_base_datetime(now)
    params = {
        "serviceKey": service_key,
        "pageNo": 1,
        "numOfRows": 100,
        "dataType": "JSON",
        "base_date": base_date,
        "base_time": base_time,
        "nx": nx,
        "ny": ny,
    }
    try:
        response = requests.get(KMA_URL, params=params, timeout=KMA_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException:
        logger.exception("기상청 API 연결 실패")
        raise KmaError(MSG_KMA_REQUEST_FAILED)

    try:
        body = response.json()["response"]
        if body["header"]["resultCode"] != "00":
            logger.error("기상청 API 결과 코드 오류: %s", body["header"])
            raise KmaError(MSG_KMA_RESPONSE_INVALID)
        items = body["body"]["items"]["item"]
        values = {item["category"]: item["obsrValue"] for item in items}
    except (ValueError, KeyError, TypeError):
        # JSON이 아니거나(인증키 오류 시 XML 응답) 예상한 모양이 아닐 때
        logger.exception("기상청 응답 해석 실패")
        raise KmaError(MSG_KMA_RESPONSE_INVALID)
    return values


def to_weather_payload(values, location_name, now, source):
    """기상청 항목 값을 WeatherResponse 모양의 딕셔너리로 바꿉니다."""
    try:
        precipitation_code = str(values.get("PTY", "0"))
        return {
            "location": location_name,
            "temperature": float(values["T1H"]),
            "humidity": float(values["REH"]),
            "wind_speed": float(values["WSD"]),
            "precipitation_code": precipitation_code,
            "condition": PRECIPITATION_LABELS.get(precipitation_code, "알 수 없음"),
            "observed_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "source": source,
        }
    except (KeyError, ValueError) as error:
        logger.exception("기상 항목 변환 실패")
        raise KmaError(MSG_KMA_RESPONSE_INVALID) from error


def make_demo_weather(location_name, now):
    """인증키가 없을 때 화면을 확인할 수 있도록 그럴듯한 데모 데이터를 만듭니다."""
    precipitation_code = "0"
    return {
        "location": location_name,
        "temperature": round(random.uniform(14.0, 22.0), 1),
        "humidity": float(random.randint(40, 70)),
        "wind_speed": round(random.uniform(0.5, 4.5), 1),
        "precipitation_code": precipitation_code,
        "condition": PRECIPITATION_LABELS[precipitation_code],
        "observed_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "source": "demo",
    }


def get_current_weather():
    """설정을 읽고 실제 기상청 데이터 또는 데모 데이터를 돌려줍니다."""
    location_name = os.getenv(ENV_LOCATION_NAME, "서울")
    service_key = os.getenv(ENV_SERVICE_KEY, "").strip()
    now = datetime.now(KST)

    if not service_key:
        logger.info("%s 가 없어 데모 데이터를 사용합니다.", ENV_SERVICE_KEY)
        return make_demo_weather(location_name, now)

    nx = int(os.getenv(ENV_NX, "60"))
    ny = int(os.getenv(ENV_NY, "127"))
    values = fetch_current_weather(service_key, nx, ny, now)
    return to_weather_payload(values, location_name, now, source="kma")


app = FastAPI(title="myAISky", description="AI Weather & Agent Monitoring Dashboard")

# 배경 이미지 등 정적 파일은 /images/... 주소로 제공합니다.
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


@app.exception_handler(KmaError)
async def handle_kma_error(request: Request, error: KmaError):
    """기상청 관련 오류를 502 응답으로 바꿉니다. 응답 형식은 {"detail": "..."} 입니다."""
    return JSONResponse(status_code=502, content={"detail": error.message})


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, error: Exception):
    """예상하지 못한 오류는 일반 문구만 응답하고 원인은 로그에 남깁니다."""
    logger.exception("처리되지 않은 오류: %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": MSG_INTERNAL_ERROR})


@app.get("/", include_in_schema=False)
def read_dashboard():
    """대시보드 화면(index.html)을 돌려줍니다."""
    return FileResponse(INDEX_FILE)


@app.get("/api/weather", response_model=WeatherResponse)
def read_weather():
    """현재 기온, 습도, 풍속, 강수 상태를 JSON으로 돌려줍니다."""
    return get_current_weather()


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print("=" * 60, flush=True)
    print("myAISky 서버 실행 명령어 안내", flush=True)
    print("-" * 60, flush=True)
    print("[로컬 PC] 개발 중 자동 재시작 포함:", flush=True)
    print("  uvicorn app:app --reload --host 127.0.0.1 --port 8000", flush=True)
    print("[샌드박스 / 외부 접속 허용]:", flush=True)
    print("  uvicorn app:app --host 0.0.0.0 --port 8000", flush=True)
    print("-" * 60, flush=True)
    print("접속 주소: http://127.0.0.1:8000", flush=True)
    print("API 주소:  http://127.0.0.1:8000/api/weather", flush=True)
    print("=" * 60, flush=True)
    uvicorn.run(app, host=host, port=port)
