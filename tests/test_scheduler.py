"""백그라운드 스케줄러(backend/scheduler.py) 테스트입니다.

실제 시간을 기다리지 않도록 주기를 0.01초로 줄이고, 작업은 가짜 함수로 바꿉니다.
실행: python3 -m unittest discover -s tests -t .  (myAISky 폴더에서)
"""

import time
import unittest

from backend import scheduler


def wait_until(condition, timeout_seconds=2.0):
    """condition이 True가 될 때까지 짧게 기다립니다. 시간 안에 안 되면 False를 돌려줍니다."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return False


class WeatherSchedulerTest(unittest.TestCase):
    """스케줄러가 작업을 주기적으로 실행하고, 멈추고, 실패를 견디는지 확인합니다."""

    def test_job_runs_immediately_and_repeats(self):
        calls = []
        collector = scheduler.WeatherScheduler(job=lambda: calls.append(1), interval_seconds=0.01)
        collector.start()
        try:
            self.assertTrue(wait_until(lambda: len(calls) >= 3))
            self.assertTrue(collector.is_running())
        finally:
            collector.stop()

    def test_stop_ends_the_thread_and_no_more_runs_happen(self):
        calls = []
        collector = scheduler.WeatherScheduler(job=lambda: calls.append(1), interval_seconds=0.01)
        collector.start()
        self.assertTrue(wait_until(lambda: len(calls) >= 1))
        collector.stop()
        self.assertFalse(collector.is_running())
        count_after_stop = len(calls)
        time.sleep(0.05)
        self.assertEqual(len(calls), count_after_stop)

    def test_failing_job_does_not_stop_the_loop(self):
        calls = []

        def flaky_job():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("일시적인 실패")

        collector = scheduler.WeatherScheduler(job=flaky_job, interval_seconds=0.01)
        collector.start()
        try:
            self.assertTrue(wait_until(lambda: len(calls) >= 3))
            self.assertTrue(collector.is_running())
        finally:
            collector.stop()

    def test_start_twice_does_not_create_second_thread(self):
        collector = scheduler.WeatherScheduler(job=lambda: None, interval_seconds=0.01)
        collector.start()
        first_thread = collector._thread
        try:
            collector.start()
            self.assertIs(collector._thread, first_thread)
        finally:
            collector.stop()

    def test_run_once_swallows_job_errors(self):
        def broken_job():
            raise ValueError("작업 오류")

        collector = scheduler.WeatherScheduler(job=broken_job, interval_seconds=60)
        # 예외가 밖으로 나오면 이 줄에서 테스트가 실패합니다.
        collector.run_once()


if __name__ == "__main__":
    unittest.main()
