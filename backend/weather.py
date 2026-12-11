"""기상청 초단기실황 데이터를 가져오고 화면용 딕셔너리로 바꾸는 로직입니다.

HTTP 응답이나 화면 모양은 모릅니다. 문제가 생기면 KmaError만 던지고,
라우터(main.py)가 이를 502 응답으로 바꿉니다.
"""

import logging
import os
import random
from datetime import datetime, timedelta, timezone

import requests

# 기상청 단기예보 조회서비스(VilageFcstInfoService_2.0)의 초단기실황 조회(getUltraSrtNcst) 주소
KMA_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
KMA_TIMEOUT_SECONDS = 5
KST = timezone(timedelta(hours=9))

# 환경 변수: 기상청(공공데이터포털) 인증키, 격자 좌표, 지역 이름
# 인증키는 코드나 파일에 적지 않고 KMA_SERVICE_KEY 환경 변수로만 받습니다.
# 기본 격자 좌표는 요청에 따라 서울 nx=55, ny=127입니다.
ENV_SERVICE_KEY = "KMA_SERVICE_KEY"
ENV_NX = "KMA_NX"
ENV_NY = "KMA_NY"
ENV_LOCATION_NAME = "KMA_LOCATION_NAME"
DEFAULT_NX = 55
DEFAULT_NY = 127

# 오류 메시지는 상수로 모아 둡니다.
MSG_KMA_REQUEST_FAILED = "기상청 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."
MSG_KMA_RESPONSE_INVALID = "기상청 응답을 읽지 못했어요. 인증키와 좌표를 확인해 주세요."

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


class KmaError(Exception):
    """기상청 API 호출이나 응답 해석에 실패했을 때 쓰는 앱 전용 예외입니다."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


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

    nx = int(os.getenv(ENV_NX, str(DEFAULT_NX)))
    ny = int(os.getenv(ENV_NY, str(DEFAULT_NY)))
    values = fetch_current_weather(service_key, nx, ny, now)
    return to_weather_payload(values, location_name, now, source="kma")
