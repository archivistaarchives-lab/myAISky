"""SQLite 기상 기록 저장소입니다. weather_logs.db 파일과 weather_logs 테이블을 자동으로 만듭니다.

모든 SQL은 ? 자리표시자를 써서 값을 넣으므로 문자열을 이어 붙여 SQL을 만들지 않습니다.
저장(commit)이 끝난 뒤에만 결과를 돌려주고, 실패하면 sqlite3 예외를 그대로 던집니다.
"""

import logging
import math
from contextlib import closing
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent
# 데이터베이스 파일은 backend/ 안에 만듭니다. 테스트에서는 이 값을 임시 경로로 바꿔 씁니다.
DB_PATH = BASE_DIR / "weather_logs.db"

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    temperature REAL NOT NULL,
    condition TEXT NOT NULL,
    timestamp TEXT NOT NULL
)
"""
INSERT_SQL = "INSERT INTO weather_logs (temperature, condition, timestamp) VALUES (?, ?, ?)"
SELECT_BY_TIMESTAMP_SQL = (
    "SELECT id, temperature, condition, timestamp FROM weather_logs WHERE timestamp = ? LIMIT 1"
)
SELECT_RECENT_SQL = (
    "SELECT id, temperature, condition, timestamp FROM weather_logs ORDER BY id DESC LIMIT ?"
)

# 오류 메시지는 상수로 모아 둡니다.
MSG_TEMPERATURE_INVALID = "기온 값이 올바른 숫자가 아니에요."
MSG_CONDITION_INVALID = "강수 상태 문구가 비어 있어요."
MSG_TIMESTAMP_INVALID = "관측 시각 형식이 올바르지 않아요."

logger = logging.getLogger("myAISky")


def _resolve_path(db_path):
    """db_path가 None이면 현재 DB_PATH 값을 씁니다(테스트에서 바꿀 수 있도록 호출 시점에 읽습니다)."""
    return Path(db_path) if db_path is not None else DB_PATH


def _connect(db_path):
    """SQLite 연결을 만듭니다. 조회 결과를 열 이름으로 꺼낼 수 있게 Row 모양으로 바꿉니다."""
    connection = sqlite3.connect(str(db_path))
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path=None):
    """DB 파일과 weather_logs 테이블이 없으면 만듭니다. 이미 있으면 아무것도 하지 않습니다."""
    path = _resolve_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect(path)) as connection, connection:
        connection.execute(CREATE_TABLE_SQL)
    logger.info("기상 기록 DB 준비 완료: %s", path)


def validate_weather_log(temperature, condition, timestamp):
    """저장하기 전에 값을 검사합니다. 잘못되면 ValueError를 던집니다."""
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
        raise ValueError(MSG_TEMPERATURE_INVALID)
    if not math.isfinite(temperature):
        raise ValueError(MSG_TEMPERATURE_INVALID)
    if not isinstance(condition, str) or not condition.strip():
        raise ValueError(MSG_CONDITION_INVALID)
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError(MSG_TIMESTAMP_INVALID)


def insert_weather_log(temperature, condition, timestamp, db_path=None):
    """기상 한 건을 저장하고, 저장된 행(id 포함)을 딕셔너리로 돌려줍니다.

    같은 timestamp(관측 시각)가 이미 있으면 새로 넣지 않고 기존 행을 돌려줍니다.
    """
    validate_weather_log(temperature, condition, timestamp)
    path = _resolve_path(db_path)
    with closing(_connect(path)) as connection, connection:
        existing = connection.execute(SELECT_BY_TIMESTAMP_SQL, (timestamp,)).fetchone()
        if existing is not None:
            return dict(existing)
        cursor = connection.execute(INSERT_SQL, (float(temperature), condition, timestamp))
        new_id = cursor.lastrowid
    return {
        "id": new_id,
        "temperature": float(temperature),
        "condition": condition,
        "timestamp": timestamp,
    }


def list_weather_logs(limit=20, db_path=None):
    """최근 기록을 최신순으로 limit개 돌려줍니다."""
    path = _resolve_path(db_path)
    with closing(_connect(path)) as connection:
        rows = connection.execute(SELECT_RECENT_SQL, (int(limit),)).fetchall()
    return [dict(row) for row in rows]
