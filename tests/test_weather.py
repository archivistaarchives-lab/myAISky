"""기상 데이터 처리 로직 테스트: 기준 시각, 기상청 응답 해석, 오류 처리를 확인합니다.

실행: python3 -m unittest -v  (myAISky 폴더에서)
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from backend import weather  # noqa: E402

KST = timezone(timedelta(hours=9))


def make_kma_json(result_code="00", items=None):
    """기상청 응답 JSON 모양을 흉내 냅니다."""
    if items is None:
        items = [
            {"category": "T1H", "obsrValue": "12.5"},
            {"category": "REH", "obsrValue": "55"},
            {"category": "WSD", "obsrValue": "2.3"},
            {"category": "PTY", "obsrValue": "1"},
        ]
    return {
        "response": {
            "header": {"resultCode": result_code, "resultMsg": "NORMAL_SERVICE"},
            "body": {"items": {"item": items}},
        }
    }


class FakeResponse:
    """requests.get 대신 돌려줄 가짜 응답입니다."""

    def __init__(self, payload=None, json_error=False):
        self._payload = payload
        self._json_error = json_error

    def raise_for_status(self):
        return None

    def json(self):
        if self._json_error:
            raise ValueError("JSON이 아님")
        return self._payload


class BaseDateTimeTest(unittest.TestCase):
    """초단기실황 기준 시각 계산을 확인합니다."""

    def test_before_40_minutes_uses_previous_hour(self):
        now = datetime(2026, 12, 11, 10, 25, tzinfo=KST)
        self.assertEqual(weather.build_base_datetime(now), ("20261211", "0900"))

    def test_after_40_minutes_uses_current_hour(self):
        now = datetime(2026, 12, 11, 10, 45, tzinfo=KST)
        self.assertEqual(weather.build_base_datetime(now), ("20261211", "1000"))

    def test_midnight_rolls_back_to_previous_day(self):
        now = datetime(2026, 12, 11, 0, 10, tzinfo=KST)
        self.assertEqual(weather.build_base_datetime(now), ("20261210", "2300"))


class FetchCurrentWeatherTest(unittest.TestCase):
    """기상청 호출과 응답 해석을 확인합니다. 실제 네트워크는 쓰지 않습니다."""

    now = datetime(2026, 12, 11, 10, 45, tzinfo=KST)

    def test_parses_items_into_payload(self):
        with mock.patch.object(weather.requests, "get", return_value=FakeResponse(make_kma_json())):
            values = weather.fetch_current_weather("key", 60, 127, self.now)
        payload = weather.to_weather_payload(values, "서울", self.now, source="kma")
        self.assertEqual(payload["temperature"], 12.5)
        self.assertEqual(payload["humidity"], 55.0)
        self.assertEqual(payload["wind_speed"], 2.3)
        self.assertEqual(payload["precipitation_code"], "1")
        self.assertEqual(payload["condition"], "비")
        self.assertEqual(payload["observed_at"], "2026-12-11 10:45:00")
        self.assertEqual(payload["source"], "kma")

    def test_non_00_result_code_raises_kma_error(self):
        bad = make_kma_json(result_code="30")
        with mock.patch.object(weather.requests, "get", return_value=FakeResponse(bad)):
            with self.assertRaises(weather.KmaError) as context:
                weather.fetch_current_weather("key", 60, 127, self.now)
        self.assertEqual(context.exception.message, weather.MSG_KMA_RESPONSE_INVALID)

    def test_non_json_response_raises_kma_error(self):
        # 인증키가 틀리면 기상청이 XML을 돌려주는 경우를 가정합니다.
        with mock.patch.object(weather.requests, "get", return_value=FakeResponse(json_error=True)):
            with self.assertRaises(weather.KmaError) as context:
                weather.fetch_current_weather("key", 60, 127, self.now)
        self.assertEqual(context.exception.message, weather.MSG_KMA_RESPONSE_INVALID)

    def test_connection_failure_raises_kma_error(self):
        import requests

        with mock.patch.object(weather.requests, "get", side_effect=requests.ConnectionError("끊김")):
            with self.assertRaises(weather.KmaError) as context:
                weather.fetch_current_weather("key", 60, 127, self.now)
        self.assertEqual(context.exception.message, weather.MSG_KMA_REQUEST_FAILED)

    def test_missing_category_raises_kma_error(self):
        # T1H(기온)가 빠진 응답은 변환 단계에서 막아야 합니다.
        items = [{"category": "REH", "obsrValue": "55"}]
        with mock.patch.object(weather.requests, "get", return_value=FakeResponse(make_kma_json(items=items))):
            values = weather.fetch_current_weather("key", 60, 127, self.now)
        with self.assertRaises(weather.KmaError):
            weather.to_weather_payload(values, "서울", self.now, source="kma")


SECRET_TEST_KEY = "SECRET-KEY-FOR-TEST-ONLY"


class StatusErrorResponse:
    """기상청이 401/403/500 같은 HTTP 오류 상태를 돌려줄 때를 흉내 냅니다.

    실제 requests 오류 문장에는 요청 주소가 들어가고, 주소에는 serviceKey(인증키)가 들어갑니다.
    그래서 오류 문장에도 가짜 인증키를 넣어 로그에 새지 않는지 확인합니다.
    """

    def __init__(self, status_code):
        self.status_code = status_code

    def raise_for_status(self):
        message = f"{self.status_code} Error for url: {weather.KMA_URL}?serviceKey={SECRET_TEST_KEY}"
        raise weather.requests.HTTPError(message, response=self)


class ForbiddenKmaTest(unittest.TestCase):
    """인증키 거절(403/401)과 인증 관련 결과 코드를 구분하고, 로그에 인증키가 남지 않는지 확인합니다."""

    now = datetime(2026, 12, 11, 10, 45, tzinfo=KST)

    def fetch_with_response(self, response):
        with mock.patch.object(weather.requests, "get", return_value=response):
            return weather.fetch_current_weather(SECRET_TEST_KEY, 60, 127, self.now)

    def test_403_raises_auth_message(self):
        with self.assertRaises(weather.KmaError) as context:
            self.fetch_with_response(StatusErrorResponse(403))
        self.assertEqual(context.exception.message, weather.MSG_KMA_AUTH_FAILED)

    def test_401_raises_auth_message(self):
        with self.assertRaises(weather.KmaError) as context:
            self.fetch_with_response(StatusErrorResponse(401))
        self.assertEqual(context.exception.message, weather.MSG_KMA_AUTH_FAILED)

    def test_500_raises_request_failed_message(self):
        with self.assertRaises(weather.KmaError) as context:
            self.fetch_with_response(StatusErrorResponse(500))
        self.assertEqual(context.exception.message, weather.MSG_KMA_REQUEST_FAILED)

    def test_error_logs_do_not_contain_service_key(self):
        with self.assertLogs("myAISky", level="ERROR") as captured:
            with self.assertRaises(weather.KmaError):
                self.fetch_with_response(StatusErrorResponse(403))
        self.assertNotIn(SECRET_TEST_KEY, "\n".join(captured.output))

    def test_cache_payload_marks_source_cache_and_keeps_observed_time(self):
        cached_row = {"id": 7, "temperature": 9.5, "condition": "강수 없음", "timestamp": "2026-12-11 09:00:00"}
        payload = weather.make_cache_weather(cached_row, "서울")
        self.assertEqual(payload["source"], "cache")
        self.assertEqual(payload["observed_at"], "2026-12-11 09:00:00")
        self.assertEqual(payload["temperature"], 9.5)
        self.assertIsNone(payload["humidity"])
        self.assertIsNone(payload["wind_speed"])
        self.assertIsNone(payload["precipitation_code"])


class DemoWeatherTest(unittest.TestCase):
    """인증키가 없을 때 데모 데이터를 쓰는지 확인합니다."""

    def test_no_service_key_returns_demo_source(self):
        with mock.patch.dict(os.environ, {weather.ENV_SERVICE_KEY: ""}):
            payload = weather.get_current_weather()
        self.assertEqual(payload["source"], "demo")
        self.assertIn("temperature", payload)


if __name__ == "__main__":
    unittest.main()
