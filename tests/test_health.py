"""Back-off, heartbeat and version (src/health.py, Application.collect_data).

Run: python3 -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.health import backoff_delay, backoff_level, Heartbeat, program_version  # noqa: E402
from src.models import SensorReading  # noqa: E402
from src.sensors.base import Sensor  # noqa: E402


class FlakySensor(Sensor):
    def __init__(self, sensor_id="env-03", interval=60, fail=True):
        super().__init__(sensor_id, "Test", interval)
        self.fail = fail
        self.reads = 0
        self.resets = 0
        self.bus = object()
        self._initialized = True

    def read_data(self):
        self.reads += 1
        if self.fail:
            raise TimeoutError("no data")
        return SensorReading(sensor_id=self.sensor_id, sensor_type="Test",
                             value={"t": 1}, timestamp=datetime.now(timezone.utc))

    def reset(self):
        self.resets += 1
        super().reset()

    def get_measurement_keys(self):
        return ["t"]


class BackoffTest(unittest.TestCase):
    def test_steps(self):
        self.assertEqual([backoff_delay(n, 60) for n in (1, 2, 3, 5, 6, 50)],
                         [60, 60, 300, 300, 1800, 1800])
        self.assertEqual([backoff_level(n) for n in (0, 2, 3, 6)], [0, 0, 1, 2])
        self.assertEqual(backoff_delay(3, 600), 600)      # never faster than the sensor's own interval
        self.assertEqual(backoff_delay(1, 10800), 10800)


class CollectTest(unittest.TestCase):
    def setUp(self):
        from src.app import Application
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(sensors=[], storage_path=os.path.join(self.tmp.name, "s.db"),
                               uploader=mock.Mock())

    def tearDown(self):
        self.tmp.cleanup()

    def test_failing_sensor_backs_off_without_raising(self):
        s = FlakySensor()
        clock = [1000.0]
        with mock.patch("src.app.time.time", side_effect=lambda: clock[0]):
            for _ in range(200):                          # 200 scheduler ticks, 60 s apart
                self.app.collect_data(s)                  # must never raise
                clock[0] += 60
        # 2 tries at 60 s, 3 at 5 min, then every 30 min: far fewer than 200
        self.assertLess(s.reads, 20)
        self.assertEqual(s.resets, 2)                     # once into 5-min, once into 30-min
        self.assertIsNone(s.bus)
        self.assertFalse(s._initialized)

    def test_recovery_resets_counters(self):
        s = FlakySensor()
        with mock.patch("src.app.time.time", return_value=1000.0):
            self.app.collect_data(s)
        self.assertEqual(s.error_count, 1)
        s.fail = False
        with mock.patch("src.app.time.time", return_value=1060.0):
            self.app.collect_data(s)
        self.assertEqual((s.error_count, s.retry_at, s.last_error), (0, 0.0, ""))
        self.assertEqual(self.app.storage.pending_count(), 1)


class HeartbeatTest(unittest.TestCase):
    def test_payload_and_failure_is_swallowed(self):
        sent = []
        hb = Heartbeat("S01", sent.append, "3+abc1234")
        ok, bad = FlakySensor("env-01", fail=False), FlakySensor("env-03")
        bad.error_count, bad.last_error = 7, "no data"
        hb.beat([ok, bad], 12, {"connected": True, "signal_dbm": -55.0})
        p = sent[0]
        self.assertEqual(p["device_id"], "S01")
        self.assertEqual(p["app_version"], "3+abc1234")
        self.assertEqual(p["sensors_total"], 2)
        self.assertEqual(p["sensors_failing"],
                         [{"sensor_id": "env-03", "failures": 7, "level": 2, "error": "no data"}])
        self.assertEqual(p["pending_readings"], 12)
        self.assertTrue(p["ts"].endswith("+00:00"))

        def boom(_):
            raise OSError("offline")
        Heartbeat("S01", boom, "3").beat([], 0, None)     # must not raise

    def test_version(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "VERSION"), "w").write("3\n")
            self.assertEqual(program_version(d), "3")
            open(os.path.join(d, "BUILD"), "w").write("a1b2c3d\n")
            self.assertEqual(program_version(d), "3+a1b2c3d")


class WifiStatusTest(unittest.TestCase):
    def test_ssid_is_not_in_heartbeat(self):
        from src.wifi_monitor import WifiMonitor
        out = ('wlan0     IEEE 802.11  ESSID:"kaminari-lab-wlan"\n'
               '          Link Quality=60/70  Signal level=-50 dBm\n')
        with mock.patch("src.wifi_monitor.subprocess.run",
                        return_value=mock.Mock(stdout=out)):
            w = WifiMonitor()
            self.assertEqual(w.heartbeat_status(),
                             {"connected": True, "signal_dbm": -50.0, "quality": "60/70",
                              "label": "Very Good"})
            self.assertIn("kaminari-lab-wlan", w.check_wifi())


if __name__ == "__main__":
    unittest.main()
