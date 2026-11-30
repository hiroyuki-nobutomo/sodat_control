"""Wi-Fi connection health checker.

Wraps `iwconfig <interface>` and translates signal strength into a label
(`Very Good` / `Good` / `Poor` / `Very Poor`). Not a Sensor — it's a
network status helper used by the Application's periodic logging.
"""

import subprocess


class WifiMonitor:
    def __init__(self, interface: str = "wlan0"):
        self.interface = interface

    def get_status_label(self, signal_dbm: float) -> str:
        if signal_dbm >= -60:
            return "[Very Good]"
        elif signal_dbm >= -70:
            return "[Good]"
        elif signal_dbm >= -80:
            return "[Poor]"
        else:
            return "[Very Poor]"

    def status(self) -> dict:
        """Structured status for the heartbeat. The SSID is left out on purpose
        (the heartbeat is readable from the public dashboard)."""
        try:
            result = subprocess.run(["/sbin/iwconfig", self.interface],
                                    capture_output=True, text=True,
                                    check=True, timeout=10)
            output = result.stdout
        except Exception as e:
            return {"connected": None, "error": str(e)[:200]}

        if 'ESSID:off/any' in output or 'Not-Associated' in output:
            return {"connected": False}

        st = {"connected": True, "_essid": "Unknown"}
        if 'ESSID:"' in output:
            st["_essid"] = output.split('ESSID:"')[1].split('"')[0]
        if "Signal level=" in output:
            level_str = output.split("Signal level=")[1].split()[0]
            try:
                st["signal_dbm"] = float(level_str)
            except ValueError:
                pass
        if "Link Quality=" in output:
            st["quality"] = output.split("Link Quality=")[1].split()[0]
        if "signal_dbm" in st:
            st["label"] = self.get_status_label(st["signal_dbm"]).strip("[]")
        return st

    def check_wifi(self) -> str:
        """Checks WiFi status and returns a formatted log string."""
        st = self.status()
        if st.get("connected") is None:
            return f"WiFi Health: [Error] (Failed to check {self.interface}: {st.get('error')})"
        if not st["connected"]:
            return f"WiFi Health: [No Connection] (Interface: {self.interface} is disconnected)"
        essid = st["_essid"]
        if "signal_dbm" in st:
            return (f"WiFi Health: [{st['label']}] (ESSID: '{essid}', Signal: {st['signal_dbm']}dBm, "
                    f"Quality: {st.get('quality', '')})")
        return f"WiFi Health: [Connected] (ESSID: '{essid}', but signal strength unknown)"

    def heartbeat_status(self) -> dict:
        return {k: v for k, v in self.status().items() if not k.startswith("_")}
