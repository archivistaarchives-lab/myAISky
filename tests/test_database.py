"""SQLite 기상 기록 저장소 테스트: 테이블 생성, 저장, 조회, 잘못된 값 거절을 확인합니다.

임시 폴더의 DB 파일을 써서 실제 backend/weather_logs.db 는 건드리지 않습니다.
실행: python3 -m unittest -v  (myAISky 폴더에서)
"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend import database


class DatabaseTest(unittest.TestCase):
    """DB 파일 생성과 저장·조회 동작을 확인합니다."""

    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._temp_dir.name) / "nested" / "weather_logs.db"

    def tearDown(self):
        self._temp_dir.cleanup()

    def test_init_creates_file_and_table(self):
        database.init_db(self.db_path)
        self.assertTrue(self.db_path.exists())
        with closing(sqlite3.connect(str(self.db_path))) as connection:
            columns = [row[1] for row in connection.execute("PRAGMA table_info(weather_logs)")]
        self.assertEqual(columns, ["id", "temperature", "condition", "timestamp"])

    def test_init_twice_keeps_existing_rows(self):
        database.init_db(self.db_path)
        database.insert_weather_log(12.5, "비", "2026-12-11 10:45:00", db_path=self.db_path)
        database.init_db(self.db_path)
        self.assertEqual(len(database.list_weather_logs(db_path=self.db_path)), 1)

    def test_insert_returns_saved_row_with_id(self):
        database.init_db(self.db_path)
        saved = database.insert_weather_log(12.5, "비", "2026-12-11 10:45:00", db_path=self.db_path)
        self.assertEqual(saved["id"], 1)
        self.assertEqual(saved["temperature"], 12.5)
        self.assertEqual(saved["condition"], "비")
        self.assertEqual(saved["timestamp"], "2026-12-11 10:45:00")

    def test_list_returns_newest_first_and_respects_limit(self):
        database.init_db(self.db_path)
        for minute in range(3):
            database.insert_weather_log(10.0 + minute, "강수 없음", f"2026-12-11 10:{minute:02d}:00", db_path=self.db_path)
        logs = database.list_weather_logs(limit=2, db_path=self.db_path)
        self.assertEqual([log["id"] for log in logs], [3, 2])

    def test_sql_text_in_condition_is_stored_as_plain_text(self):
        # 값은 ? 자리표시자로 넣으므로 SQL 문자열이 그대로 저장되고 실행되지 않아야 합니다.
        database.init_db(self.db_path)
        tricky = "'); DROP TABLE weather_logs; --"
        database.insert_weather_log(1.0, tricky, "2026-12-11 10:45:00", db_path=self.db_path)
        logs = database.list_weather_logs(db_path=self.db_path)
        self.assertEqual(logs[0]["condition"], tricky)

    def test_invalid_temperature_is_rejected(self):
        database.init_db(self.db_path)
        for bad in ["12.5", None, True, float("nan"), float("inf")]:
            with self.subTest(value=bad):
                with self.assertRaises(ValueError) as context:
                    database.insert_weather_log(bad, "비", "2026-12-11 10:45:00", db_path=self.db_path)
                self.assertEqual(str(context.exception), database.MSG_TEMPERATURE_INVALID)
        self.assertEqual(database.list_weather_logs(db_path=self.db_path), [])

    def test_empty_condition_is_rejected(self):
        database.init_db(self.db_path)
        with self.assertRaises(ValueError) as context:
            database.insert_weather_log(12.5, "   ", "2026-12-11 10:45:00", db_path=self.db_path)
        self.assertEqual(str(context.exception), database.MSG_CONDITION_INVALID)

    def test_empty_timestamp_is_rejected(self):
        database.init_db(self.db_path)
        with self.assertRaises(ValueError) as context:
            database.insert_weather_log(12.5, "비", "", db_path=self.db_path)
        self.assertEqual(str(context.exception), database.MSG_TIMESTAMP_INVALID)


if __name__ == "__main__":
    unittest.main()
