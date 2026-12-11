"""HTTP API 테스트: 화면 제공, 기상 API(GET /api/weather, 저장 포함), 기록 조회 API(GET /api/weather/logs), 오류 응답 모양을 확인합니다.

실제 기상청과 실제 DB 파일은 쓰지 않습니다. 임시 DB 파일과 고정된 기상 값을 씁니다.
실행: python3 -m unittest -v  (myAISky 폴더에서)
"""

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import database, main, weather

FIXED_PAYLOAD = {
    "location": "서울",
    "temperature": 12.5,
    "humidity": 55.0,
    "wind_speed": 2.3,
    "precipitation_code": "1",
    "condition": "비",
    "observed_at": "2026-12-11 10:45:00",
    "source": "kma",
}


class ApiTest(unittest.TestCase):
    """임시 DB를 붙인 TestClient로 API를 호출합니다."""

    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._temp_dir.name) / "weather_logs.db"
        # DB_PATH를 임시 파일로 바꿔야 lifespan(init_db)과 저장·조회가 모두 임시 파일을 씁니다.
        self._db_patch = mock.patch.object(database, "DB_PATH", self.db_path)
        self._db_patch.start()
        # 테스트 중에는 10분 스케줄러가 돌지 않도록 끕니다(실제 기상청 호출과 DB 저장을 막기 위해서입니다).
        self._env_patch = mock.patch.dict(os.environ, {"SCHEDULER_ENABLED": "0"})
        self._env_patch.start()
        self.client = TestClient(main.app, raise_server_exceptions=False)
        self.client.__enter__()  # 시작 이벤트(lifespan)를 실행해 테이블을 만듭니다.

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self._env_patch.stop()
        self._db_patch.stop()
        self._temp_dir.cleanup()

    def test_root_serves_dashboard_html(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("myAISky", response.text)
        self.assertIn("/static/js/app.js", response.text)

    def test_static_css_js_and_background_image_are_served(self):
        for path in ["/static/css/style.css", "/static/js/app.js", "/static/images/sky.jpg"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_weather_saves_kma_reading_and_returns_id(self):
        with mock.patch.object(weather, "get_current_weather", return_value=dict(FIXED_PAYLOAD)):
            response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["id"], 1)
        self.assertEqual(body["temperature"], 12.5)
        self.assertEqual(body["condition"], "비")
        self.assertEqual(body["observed_at"], "2026-12-11 10:45:00")

        with closing(sqlite3.connect(str(self.db_path))) as connection:
            row = connection.execute(
                "SELECT temperature, condition, timestamp FROM weather_logs WHERE id = 1"
            ).fetchone()
        self.assertEqual(row, (12.5, "비", "2026-12-11 10:45:00"))

    def test_get_logs_returns_newest_first(self):
        for minute in range(3):
            payload = dict(FIXED_PAYLOAD, temperature=10.0 + minute, observed_at=f"2026-12-11 10:{minute:02d}:00")
            with mock.patch.object(weather, "get_current_weather", return_value=payload):
                self.client.get("/api/weather")
        response = self.client.get("/api/weather/logs?limit=2")
        self.assertEqual(response.status_code, 200)
        logs = response.json()["logs"]
        self.assertEqual([log["id"] for log in logs], [3, 2])
        self.assertEqual(set(logs[0].keys()), {"id", "temperature", "condition", "timestamp"})

    def test_same_observation_time_is_not_saved_twice(self):
        with mock.patch.object(weather, "get_current_weather", return_value=dict(FIXED_PAYLOAD)):
            first = self.client.get("/api/weather").json()
            second = self.client.get("/api/weather").json()
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.client.get("/api/weather/logs").json()["logs"]), 1)

    def test_demo_reading_is_returned_but_not_saved(self):
        demo_payload = dict(FIXED_PAYLOAD, source="demo")
        with mock.patch.object(weather, "get_current_weather", return_value=demo_payload):
            body = self.client.get("/api/weather").json()
        self.assertIsNone(body["id"])
        self.assertEqual(self.client.get("/api/weather/logs").json()["logs"], [])

    def test_get_logs_on_empty_db_is_empty_list(self):
        response = self.client.get("/api/weather/logs")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"logs": []})

    def test_get_logs_rejects_out_of_range_limit(self):
        for query in ["limit=0", "limit=101", "limit=abc"]:
            with self.subTest(query=query):
                self.assertEqual(self.client.get(f"/api/weather/logs?{query}").status_code, 422)

    def test_weather_returns_400_with_korean_message_for_bad_value(self):
        bad_payload = dict(FIXED_PAYLOAD, condition="   ")
        with mock.patch.object(weather, "get_current_weather", return_value=bad_payload):
            response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"detail": database.MSG_CONDITION_INVALID})

    def test_kma_failure_returns_502_with_detail(self):
        with mock.patch.object(weather, "get_current_weather", side_effect=weather.KmaError(weather.MSG_KMA_REQUEST_FAILED)):
            response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"detail": weather.MSG_KMA_REQUEST_FAILED})

    def test_kma_403_with_saved_log_falls_back_to_cache(self):
        # 기상청이 403을 돌려주면 DB의 가장 최근 기록을 source "cache"로 보여 줍니다.
        database.insert_weather_log(12.5, "비", "2026-12-11 09:00:00", db_path=self.db_path)
        latest_id = database.insert_weather_log(10.0, "강수 없음", "2026-12-11 10:00:00", db_path=self.db_path)["id"]
        with self.forbidden_kma():
            response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["source"], "cache")
        self.assertEqual(body["observed_at"], "2026-12-11 10:00:00")  # 원래 관측 시각을 그대로 둡니다.
        self.assertEqual(body["temperature"], 10.0)
        self.assertEqual(body["condition"], "강수 없음")
        self.assertEqual(body["id"], latest_id)
        self.assertIsNone(body["humidity"])
        self.assertIsNone(body["wind_speed"])
        self.assertIsNone(body["precipitation_code"])
        # 캐시 응답은 새로 저장하지 않으므로 기록 개수가 그대로입니다.
        self.assertEqual(len(self.client.get("/api/weather/logs").json()["logs"]), 2)

    def test_kma_403_without_saved_log_returns_502_auth_message(self):
        # 캐시도 없으면 기존처럼 502와 한국어 메시지를 돌려줍니다.
        with self.forbidden_kma():
            response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"detail": weather.MSG_KMA_AUTH_FAILED})
        self.assertNotIn("serviceKey", response.text)

    def test_kma_failure_with_cache_uses_cache_source(self):
        database.insert_weather_log(8.0, "비", "2026-12-11 08:00:00", db_path=self.db_path)
        with mock.patch.object(weather, "get_current_weather", side_effect=weather.KmaError(weather.MSG_KMA_REQUEST_FAILED)):
            body = self.client.get("/api/weather").json()
        self.assertEqual(body["source"], "cache")
        self.assertEqual(body["observed_at"], "2026-12-11 08:00:00")

    def forbidden_kma(self):
        """인증키 env를 설정하고 기상청이 403을 돌려주는 상황을 만듭니다. 실제 네트워크는 쓰지 않습니다."""
        env = {
            weather.ENV_SERVICE_KEY: "test-key-not-real",
            weather.ENV_LOCATION_NAME: "서울",
        }
        forbidden = mock.Mock(status_code=403)
        forbidden.raise_for_status.side_effect = weather.requests.HTTPError("403 Forbidden", response=forbidden)
        stack = mock.patch.dict(os.environ, env)
        stack.start()
        self.addCleanup(stack.stop)
        return mock.patch.object(weather.requests, "get", return_value=forbidden)

    def test_unexpected_error_returns_generic_500_without_internals(self):
        with mock.patch.object(weather, "get_current_weather", side_effect=RuntimeError("secret path /etc/x")):
            response = self.client.get("/api/weather")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": main.MSG_INTERNAL_ERROR})
        self.assertNotIn("secret", response.text)


if __name__ == "__main__":
    unittest.main()
