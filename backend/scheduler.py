"""10분마다 기상 데이터를 가져와 DB에 쌓는 백그라운드 스케줄러입니다.

표준 라이브러리 threading만 씁니다(새 패키지를 설치하지 않습니다).
작업(job)이 실패해도 스케줄러는 멈추지 않고, 오류는 로그에만 남깁니다.
"""

import logging
import threading

logger = logging.getLogger("myAISky")

# 수집 주기: 10분(600초)
DEFAULT_INTERVAL_SECONDS = 600

MSG_SCHEDULER_STARTED = "백그라운드 스케줄러 시작: %d초마다 기상 데이터를 수집합니다."
MSG_SCHEDULER_JOB_FAILED = "스케줄러 작업 실패(다음 주기에 다시 시도합니다)."


class WeatherScheduler:
    """job을 interval_seconds마다 반복 실행하는 데몬 스레드를 관리합니다.

    start()는 바로 한 번 실행한 뒤 주기마다 반복합니다. stop()은 대기 중인 주기를 기다리지 않고 바로 멈춥니다.
    """

    def __init__(self, job, interval_seconds=DEFAULT_INTERVAL_SECONDS):
        self._job = job
        self._interval_seconds = interval_seconds
        self._stop_event = threading.Event()
        self._thread = None

    def start(self):
        """스레드를 시작합니다. 이미 실행 중이면 아무것도 하지 않습니다."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="weather-scheduler", daemon=True)
        self._thread.start()
        logger.info(MSG_SCHEDULER_STARTED, self._interval_seconds)

    def stop(self):
        """스레드에 종료를 알리고, 끝나기를 잠시 기다립니다."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None

    def is_running(self):
        """스레드가 살아 있으면 True를 돌려줍니다."""
        return self._thread is not None and self._thread.is_alive()

    def run_once(self):
        """작업을 한 번 실행합니다. 실패해도 예외를 밖으로 던지지 않고 로그만 남깁니다."""
        try:
            self._job()
        except Exception:
            logger.exception(MSG_SCHEDULER_JOB_FAILED)

    def _loop(self):
        """첫 실행 후, 종료 신호가 올 때까지 주기마다 작업을 실행합니다."""
        self.run_once()
        while not self._stop_event.wait(self._interval_seconds):
            self.run_once()
