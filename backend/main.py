"""myAISky 백엔드 진입점입니다. 대시보드 화면을 돌려주고 기상 API를 제공합니다.

실행 방법 (myAISky 폴더에서):
  - run.bat 더블클릭 (Windows)
  - python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
주소: http://127.0.0.1:8000
"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import database, weather
from backend.weather import KmaError

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
# 화면 파일(HTML, CSS, JS, 이미지)은 프로젝트 루트의 frontend/ 폴더에 있습니다.
FRONTEND_DIR = PROJECT_DIR / "frontend"
INDEX_FILE = FRONTEND_DIR / "index.html"

LOG_LIST_DEFAULT = 20
LOG_LIST_MAX = 100

MSG_INTERNAL_ERROR = "요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요."

logger = logging.getLogger("myAISky")
logging.basicConfig(level=logging.INFO)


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


class SavedWeatherResponse(WeatherResponse):
    """/api/weather 가 돌려주는 값입니다. 기상청 실데이터를 DB에 저장했으면 기록 번호(id)가 붙고, 데모 데이터는 저장하지 않아 id가 None입니다."""

    id: Optional[int] = None


class WeatherLogRecord(BaseModel):
    """weather_logs 테이블의 한 행 모양입니다."""

    id: int
    temperature: float
    condition: str
    timestamp: str  # 관측 시각 (YYYY-MM-DD HH:MM:SS)


class WeatherLogListResponse(BaseModel):
    """/api/weather/logs 조회 응답입니다. 목록은 logs 키에 담깁니다."""

    logs: list[WeatherLogRecord]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """서버가 켜질 때 SQLite DB 파일과 테이블을 준비합니다."""
    database.init_db()
    yield


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    lifespan=lifespan,
)

# /static/... 주소로 frontend/ 폴더의 css, js, images 파일을 제공합니다.
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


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
    """대시보드 화면(frontend/index.html)을 돌려줍니다."""
    return FileResponse(INDEX_FILE)


def fetch_and_save_weather():
    """기상청 실데이터를 가져와 weather_logs 에 저장하고, 화면용 값을 돌려줍니다.

    데모 데이터는 실제 기록이 아니므로 저장하지 않습니다. 같은 관측 시각이 이미 있으면 중복 저장하지 않습니다.
    """
    payload = weather.get_current_weather()
    if payload["source"] != "kma":
        return {**payload, "id": None}
    try:
        saved = database.insert_weather_log(
            temperature=payload["temperature"],
            condition=payload["condition"],
            timestamp=payload["observed_at"],
        )
    except ValueError as error:
        # 저장 전 검증 실패는 입력 문제이므로 400으로 응답합니다. 메시지는 database.py의 한국어 문구입니다.
        raise HTTPException(status_code=400, detail=str(error))
    return {**payload, "id": saved["id"]}


@app.get("/api/weather", response_model=SavedWeatherResponse)
def read_weather():
    """기상청 실시간 기온, 습도, 풍속, 강수 상태를 JSON으로 돌려주고 DB에 자동 저장합니다."""
    return fetch_and_save_weather()


@app.get("/api/weather/logs", response_model=WeatherLogListResponse)
def read_weather_logs(
    limit: int = Query(default=LOG_LIST_DEFAULT, ge=1, le=LOG_LIST_MAX),
):
    """저장된 기상 기록을 최신순으로 돌려줍니다. limit는 1~100 사이 값입니다."""
    return {"logs": database.list_weather_logs(limit=limit)}


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print("=" * 60, flush=True)
    print("myAISky 서버 실행 (myAISky 폴더에서 실행하세요)", flush=True)
    print("  python -m uvicorn backend.main:app --reload", flush=True)
    print("접속 주소: http://127.0.0.1:8000", flush=True)
    print("API 주소:  http://127.0.0.1:8000/api/weather", flush=True)
    print("=" * 60, flush=True)
    uvicorn.run("backend.main:app", host=host, port=port)
