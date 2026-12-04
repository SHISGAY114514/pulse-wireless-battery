"""Resident-only subscriptions to the V9 receiver's battery input reports."""
import threading
import time

from device_identity import device_key
import hid_win as hw
import mchose_headset_proto as proto
from device_adapters import apply_headset_status


class BatteryListener(threading.Thread):
    def __init__(self, path):
        super().__init__(name="PULSE V9 input", daemon=True)
        self.path = path
        self.stop_event = threading.Event()
        self.sample_lock = threading.Lock()
        self.latest = None

    def record(self, received, status):
        with self.sample_lock:
            if not self.stop_event.is_set() and (not self.latest or received > self.latest[0]):
                self.latest = (received, status)

    def run(self):
        try:
            with hw.HidDevice(self.path) as dev:
                proto.check_report_id(dev)
                while not self.stop_event.is_set():
                    start = time.monotonic()
                    packet = dev.read_input(timeout_ms=5000, stop_flag=self.stop_event.is_set)
                    if not packet:
                        # A removed/invalid handle returns immediately. Discard its
                        # sample and let discovery reopen the current endpoint.
                        if time.monotonic() - start < 0.05:
                            break
                        continue
                    try:
                        status = proto.parse_reply(packet)
                    except hw.HidError:
                        continue
                    self.record(time.time(), status)
        except (hw.HidError, OSError):
            pass
        finally:
            self.stop_event.set()
            with self.sample_lock:
                self.latest = None


class HeadsetNotifications:
    def __init__(self):
        self.lock = threading.Lock()
        self.listeners = {}
        self.enabled = True
        self.paths = {}

    def sync(self, groups):
        paths = {}
        for group, items in groups.items():
            try:
                paths["mchose-headset:" + device_key(group)] = proto.battery_endpoint(items).path
            except hw.HidError:
                continue
        with self.lock:
            self.paths = paths
            self._sync_listeners()

    def set_enabled(self, enabled):
        with self.lock:
            self.enabled = enabled
            self._sync_listeners()

    def record_reply(self, key, received, status):
        with self.lock:
            listener = self.listeners.get(key)
            if listener:
                listener.record(received, status)

    def _sync_listeners(self):
        desired = self.paths if self.enabled else {}
        for key, listener in list(self.listeners.items()):
            if desired.get(key) != listener.path or not listener.is_alive():
                listener.stop_event.set()
                del self.listeners[key]
        for key, path in desired.items():
            if key not in self.listeners:
                listener = BatteryListener(path)
                self.listeners[key] = listener
                listener.start()

    def merge(self, rows):
        changed = []
        with self.lock:
            for row in rows:
                listener = self.listeners.get(row.key)
                sample = listener.latest if listener else None
                if not sample or sample[0] <= row.sampled_at:
                    continue
                received, status = sample
                # Reports describe state changes. A query timeout leaves the
                # last reported state of this receiver session in effect.
                apply_headset_status(row, status, received)
                if status.online:
                    row.source = "迈从耳机电量报告"
                changed.append(row)
        return changed
