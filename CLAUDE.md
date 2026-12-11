# myAISky Development Rules & Guidelines

myAISky 프로젝트에서 개발할 때 반복되는 실수를 막기 위한 핵심 규칙입니다.

## 1. 기상청 API 연동 및 데이터 파싱 룰

- 기상청 공공데이터(`VilageFcstInfoService_2.0`, `getUltraSrtNcst`)를 호출해 데이터를 파싱할 때는 반드시 `response -> body -> items -> item` 중첩 구조를 안전하게 처리하는 예외 핸들러를 포함할 것.
- 주요 기상 지표(기온 `T1H`, 습도 `REH`, 풍속 `WSD`)를 누락 없이 추출할 것.
- 데이터 출처(Source) 표시명은 항상 **'Korea Meteorological Administration (KMA)'** 로 고정할 것.

## 2. SQLite 데이터베이스(`weather_logs.db`) 적재 룰

- 날씨 데이터 동기화 직후에는 반드시 `backend/weather_logs.db`의 `weather_logs` 테이블(`id, temperature, condition, timestamp, source`)에 안전하게 `INSERT` 할 것.
- 테이블이 없는 경우 자동으로 생성하는 (`CREATE TABLE IF NOT EXISTS`) 초기화 코드를 포함할 것.

## 3. AI 에이전트 로그 및 응답 포맷 룰

- 실시간 에이전트 로그 출력 포맷은 `[시간] 메시지-위치(출처)` 형식을 준수할 것.
- FastAPI 백엔드의 날씨 API 응답은 표준 JSON 스키마(`{"status": "success", "data": ..., "timestamp": ...}`)를 유지할 것.
