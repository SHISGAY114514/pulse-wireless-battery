"""Ordered V9 notifications. Only the Tk thread mutates published readings."""
from itertools import count
import threading
import time

from device_identity import device_key
import hid_win as hw
import mchose_headset_proto as proto
from device_adapters import apply_headset_status

_ids = count(1)
_orders = count(1)
REPORT_LIFETIME = 90


class StopSignal(threading.Event):
    """Wake pending overlapped input without polling the stop flag."""
    handle = None

    def __call__(self):
        return self.is_set()


class BatteryListener(threading.Thread):
    def __init__(self, path, notify=None):
        super().__init__(name="PULSE V9 input", daemon=True)
        self.path, self.notify = path, notify
        self.generation = next(_ids)
        self.stop_event = StopSignal()
        self.sample_lock = threading.Condition()
        self.ready = threading.Event()
        self.last_report = 0.0
        self.latest = None
        self.order = 0

    def stop(self):
        with self.sample_lock:
            self.stop_event.set()
            self.sample_lock.notify_all()
            if self.stop_event.handle:
                hw.kernel32.SetEvent(self.stop_event.handle)

    def record(self, received, status, *, order=None):
        # Only one input stream publishes. Wall time is a display label.
        order = next(_orders) if order is None else order
        with self.sample_lock:
            if self.stop_event.is_set() or order <= self.order:
                return False
            changed = (self.latest is None or self.latest[1] != status
                       or time.monotonic() - self.last_report >= REPORT_LIFETIME)
            self.latest = (received, status)
            self.order = order
            self.last_report = time.monotonic()
            self.sample_lock.notify_all()
        if changed and self.notify:
            self.notify()
        return True

    def query(self, endpoint, order, automatic):
        """One overlapped reader per connected headset, even while querying."""
        if endpoint.path != self.path or not self.ready.wait(.4):
            raise hw.HidError("V9 输入通道尚未就绪")
        with proto.serialized([endpoint]):
            with self.sample_lock:
                if self.stop_event.is_set() or not self.ready.is_set():
                    raise hw.HidError("V9 输入通道已断开")
                if self.order > order or (automatic and self.latest and
                        self.latest[1].online and time.monotonic() - self.last_report < 20):
                    return
            error = None
            try:
                with hw.HidDevice(self.path, write=True) as dev:
                    proto.check_report_id(dev)
                    dev.write_output(proto.BATTERY_QUERY, use_hidd=False, timeout_ms=2000)
            except hw.HidError as exc:
                # Some receivers send the IN report even if OUT stalls.
                error = exc
            with self.sample_lock:
                self.sample_lock.wait_for(
                    lambda: self.order > order or self.stop_event.is_set() or not self.ready.is_set(),
                    timeout=1.0,
                )
                if self.order <= order:
                    raise error or hw.HidError("V9 未收到新的电量报告")

    def run(self):
        backoff = 1
        with self.sample_lock:
            self.stop_event.handle = hw.kernel32.CreateEventW(None, True, False, None)
        try:
            while not self.stop_event.is_set():
                try:
                    with hw.HidDevice(self.path) as dev:
                        proto.check_report_id(dev)
                        if not self.stop_event.handle or not dev._open_reader():
                            raise hw.HidError("无法准备 V9 输入事件")
                        self.ready.set()
                        while not self.stop_event.is_set():
                            packet = dev.read_input(timeout_ms=None, stop_flag=self.stop_event)
                            if not packet:
                                break
                            try:
                                status = proto.parse_reply(packet)
                            except hw.HidError:
                                continue
                            backoff = 1
                            self.record(time.time(), status)
                except OSError:
                    pass
                finally:
                    with self.sample_lock:
                        self.ready.clear()
                        lost_sample = self.latest is not None
                        self.latest = None
                        self.sample_lock.notify_all()
                    if lost_sample and self.notify and not self.stop_event.is_set():
                        self.notify()
                if self.stop_event.wait(backoff):
                    break
                backoff = min(30, backoff * 2)
        finally:
            with self.sample_lock:
                self.stop_event.set()
                self.latest = None
                if self.stop_event.handle:
                    hw.kernel32.CloseHandle(self.stop_event.handle)
                    self.stop_event.handle = None


class HeadsetNotifications:
    def __init__(self, notify=None):
        self.notify = notify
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
        self._update(paths=paths)

    def set_enabled(self, enabled):
        self._update(enabled=enabled)

    def _update(self, *, paths=None, enabled=None):
        retired = []
        with self.lock:
            if paths is not None:
                self.paths = paths
            if enabled is not None:
                self.enabled = enabled
            desired = self.paths if self.enabled else {}
            for key, listener in tuple(self.listeners.items()):
                if desired.get(key) != listener.path or not listener.is_alive():
                    listener.stop()
                    retired.append(self.listeners.pop(key))
            for key, path in desired.items():
                if key not in self.listeners:
                    listener = BatteryListener(path, self.notify)
                    self.listeners[key] = listener
                    listener.start()
        end = time.monotonic() + .25
        for listener in retired:
            if listener.ident is not None:
                listener.join(max(0, end - time.monotonic()))

    def generation(self, key):
        with self.lock:
            listener = self.listeners.get(key)
            return listener.generation if listener else 0

    def begin(self, key):
        with self.lock:
            listener = self.listeners.get(key)
            return (listener.generation if listener else 0, next(_orders))

    def query(self, key, items, ticket, automatic=False):
        generation, order = ticket
        with self.lock:
            listener = self.listeners.get(key)
            if not listener or listener.generation != generation:
                raise hw.HidError("V9 连接已更换")
        listener.query(proto.battery_endpoint(items), order, automatic)

    def next_expiry(self, rows, deadline):
        """Piggyback on the regular timer. Identical reports extend the deadline."""
        with self.lock:
            for row in rows:
                listener = self.listeners.get(row.key)
                if (listener and row.subscription == listener.generation
                        and row.level is not None and not row.stale):
                    with listener.sample_lock:
                        deadline = min(deadline, listener.last_report + REPORT_LIFETIME)
        return deadline

    def merge(self, rows):
        changed = []
        with self.lock:
            for row in rows:
                listener = self.listeners.get(row.key)
                if not listener:
                    continue
                with listener.sample_lock:
                    order, sample = listener.order, listener.latest
                    expired = time.monotonic() - listener.last_report >= REPORT_LIFETIME
                if not sample or order <= row.report_order:
                    if ((not sample or expired) and row.subscription == listener.generation
                            and row.level is not None and not row.stale):
                        self._mark_stale(row)
                        changed.append(row)
                    continue
                received, status = sample
                before = row.level, row.online, row.charging, row.message, row.stale
                apply_headset_status(row, status, received)
                row.report_order, row.subscription = order, listener.generation
                if status.online:
                    row.source = "迈从耳机电量报告"
                    if expired:
                        self._mark_stale(row)
                if before != (row.level, row.online, row.charging, row.message, row.stale):
                    changed.append(row)
        return changed

    @staticmethod
    def _mark_stale(row):
        row.stale, row.charging, row.online = True, None, None
        row.message = "上次电量，当前连接状态待确认"
