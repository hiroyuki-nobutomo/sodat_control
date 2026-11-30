"""Device health: sensor back-off, program version, and the heartbeat.

Three things the field Pis needed (sodat-matching ADR 0025 / Pi rewrite):

* **Sensor back-off** instead of force-restarting the whole app. A sensor
  that keeps failing used to raise after 11 consecutive errors, which
  killed the scheduler and made systemd restart everything — the camera
  and the healthy sensors went down with it, every few minutes, forever
  (S01 env-03 with its Arduino missing). Now only the failing sensor
  waits longer between tries: its normal interval for the first
  failures, then 5 minutes, then 30 minutes. Its driver state is reset
  when it enters each longer wait (what the old restart was really for).

* **Program version**: VERSION (major, written by the installer) plus
  BUILD (git commit of the bundle, written by the installer when known).

* **Heartbeat**: a small status record sent to the ingest API every
  ``heartbeat_interval_seconds`` so the admin UI can show when each
  device was last heard from and what is wrong with it.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

# Consecutive failures → seconds to wait before the next try.
# Below the first threshold the sensor keeps its own interval.
BACKOFF_STEPS = ((6, 1800), (3, 300))


def backoff_delay(failures: int, interval: int) -> int:
    """Seconds until the next attempt after ``failures`` consecutive errors."""
    for threshold, delay in BACKOFF_STEPS:
        if failures >= threshold:
            return max(delay, interval)
    return interval


def backoff_level(failures: int) -> int:
    """0 = normal, 1 = 5-minute wait, 2 = 30-minute wait."""
    for level, (threshold, _) in zip((2, 1), BACKOFF_STEPS):
        if failures >= threshold:
            return level
    return 0


# ---- version ---------------------------------------------------------------

def _read_first_line(path: str) -> str:
    try:
        with open(path, "r") as f:
            return f.readline().strip()
    except OSError:
        return ""


def program_version(root: Optional[str] = None) -> str:
    """'<VERSION>+<BUILD>' (e.g. '3+a1b2c3d'), or just '<VERSION>'."""
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    major = _read_first_line(os.path.join(root, "VERSION")) or "unknown"
    build = _read_first_line(os.path.join(root, "BUILD"))
    return f"{major}+{build}" if build else major


# ---- heartbeat -------------------------------------------------------------

def uptime_seconds() -> Optional[int]:
    try:
        with open("/proc/uptime", "r") as f:
            return int(float(f.read().split()[0]))
    except (OSError, ValueError, IndexError):
        return None


def disk_free_mb(path: str = ".") -> Optional[int]:
    try:
        return int(shutil.disk_usage(path).free / (1024 * 1024))
    except OSError:
        return None


class Heartbeat:
    """Builds and sends the periodic status record.

    ``send`` is the ingest uploader's ``send_heartbeat`` (or any callable
    taking the payload dict). Failures are logged and swallowed — a missed
    heartbeat must never disturb data collection.
    """

    def __init__(self, device_id: str, send: Callable[[dict], object],
                 version: str, started_at: Optional[float] = None):
        self.device_id = device_id
        self.send = send
        self.version = version
        self.started_at = started_at or time.time()

    def payload(self, sensors: List, pending_readings: Optional[int],
                wifi: Optional[Dict]) -> dict:
        failing = [
            {"sensor_id": s.sensor_id, "failures": s.error_count,
             "level": backoff_level(s.error_count), "error": getattr(s, "last_error", "")[:200]}
            for s in sensors if s.error_count > 0
        ]
        return {
            "device_id": self.device_id,
            "ts": datetime.now(timezone.utc).isoformat(),
            "app_version": self.version,
            "uptime_s": uptime_seconds(),
            "app_uptime_s": int(time.time() - self.started_at),
            "wifi": wifi or {},
            "sensors_total": len(sensors),
            "sensors_failing": failing,
            "pending_readings": pending_readings,
            "disk_free_mb": disk_free_mb(),
        }

    def beat(self, sensors: List, pending_readings: Optional[int], wifi: Optional[Dict]):
        try:
            self.send(self.payload(sensors, pending_readings, wifi))
            logging.info("Heartbeat sent.")
        except Exception as e:
            logging.warning(f"Heartbeat failed: {e}")
