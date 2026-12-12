"""Adapter registry and isolated polling sessions for physical peripherals."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, Future, TimeoutError, wait
from copy import copy
from queue import Queue, Full
from dataclasses import dataclass
from typing import Callable

import hid_win as hw
import device_service as ds
import device_adapters as adapters
import tray_common as tc
import razer_proto
import mchose_proto
import mchose_headset_proto
import keyboard_proto
import logitech_proto
import darkrim_proto
import receiver_protocols
import zowie_ew
import aula_proto
from device_identity import physical_groups, device_key, kind_of as kind_of
from standard_hid import (
    battery_fields as battery_fields,
    report_types as report_types,
    has_battery_field,
)
from device_adapters import standard_status, vendor_candidate


@dataclass(frozen=True)
class Adapter:
    name: str
    matches: Callable
    read: Callable


def _zowie(items):
    return any(d.vid == 0x04A5 and d.pid in (0x8006, 0x8008, 0x800A) for d in items)


def _edifier(items):
    return any(d.vid == 0x35BB and d.pid in (0xA00B, 0xA211) for d in items)


def _darkrim(items):
    return any(
        d.vid == darkrim_proto.VID
        and d.usage_page == darkrim_proto.USAGE_PAGE
        and d.usage == darkrim_proto.USAGE
        and d.output_len == 65
        and d.input_len == 65
        for d in items
    )


def read_zowie(items, group, session, cfg):
    ident = device_key(group)
    model = cfg["zowie_models"].get(
        ident, cfg["zowie_model"] if session.zowie_count == 1 else "auto"
    )
    state = session.zowie_states.setdefault(group, ds.ZowieState())
    # Queue local Zowie workers before taking the public cross-process mutex.
    with session.zowie_lock:
        row = ds.read_mouse(items, model, state=state)
    row.key, row.receiver = "zowie:" + ident, True
    return [row]


def read_ew(items, group, session, cfg):
    with session.zowie_lock:
        return [adapters.read_zowie_ew(items, group)]


def read_edifier(items, group, session, cfg):
    row = ds.read_headset(items)
    row.key = "edifier:" + device_key(group)
    return [row]


def read_razer(items, group, session, cfg):
    d = next(d for d in items if d.vid == 0x1532 and d.pid in razer_proto.MODELS)
    profile = razer_proto.MODELS[d.pid]
    row = ds.Reading(
        "razer:" + device_key(group),
        profile.name,
        "无线键盘" if profile.kind == "keyboard" else "无线游戏鼠标",
        d.vid_pid,
        receiver=profile.receiver,
        connection="2.4G 无线" if profile.receiver else "USB 有线",
        kind=profile.kind,
        protocol="razer",
        verification="公开协议适配；00B7 已在本机实测",
    )
    try:
        status = razer_proto.read_status(items)
        row.level, row.charging, row.raw_level = (
            status.level,
            status.charging,
            status.raw,
        )
        row.online, row.source = True, "雷蛇设备直接读取"
        row.message = "正在充电" if status.charging else "已读取电量"
        row.attempts = status.notes + [
            "07:80 电量 / 07:84 充电；0–255 按比例转换为百分比"
        ]
    except hw.HidError as exc:
        row.message, row.source = "设备可能休眠或未回复", "雷蛇电量暂不可用"
        row.attempts.append(str(exc))
    return [row]


def read_receiver_protocol(items, group, session, cfg):
    profile = receiver_protocols.detect(items)
    row = ds.Reading(
        profile.family + ":" + device_key(group),
        hw.pick_device_name(items),
        "无线键盘" if profile.kind == "keyboard" else "无线鼠标",
        next(d.vid_pid for d in items if receiver_protocols.detect([d]) == profile),
        receiver=profile.receiver,
        kind=profile.kind,
        protocol=profile.family,
        connection="2.4G 无线" if profile.receiver else "USB / 连接方式未确认",
        verification="公开协议适配；本机未实测此型号",
        model=profile.name,
    )
    try:
        status = receiver_protocols.read_status(items, profile)
        row.level, row.charging, row.voltage = (
            status.level,
            status.charging,
            status.voltage,
        )
        row.raw_level, row.display_band = status.raw, status.band
        row.source, row.message = profile.family + " 只读电量协议", "已读取设备电量"
        if status.band:
            row.attempts.append("设备只上报 0–4 粗略档位，不换算成精确百分比")
    except hw.HidError as exc:
        row.message, row.source = "设备已发现，暂无法读取电量", "电量未取得"
        row.attempts.append(str(exc))
    return [row]


def read_darkrim(items, group, session, cfg):
    from hid_transport import serialized

    row = ds.Reading(
        "darkrim:" + device_key(group),
        hw.pick_device_name(items),
        "无线耳机",
        items[0].vid_pid,
        receiver=True,
        kind="headset",
        protocol="darkrim",
        verification="原项目协议适配；本机未实测此型号",
    )
    with serialized(items):
        for iface in items:
            if not _darkrim([iface]):
                continue
            level, error = darkrim_proto.read_battery_only(iface)
            if level is not None:
                row.level, row.source, row.message = (
                    level,
                    "DARKRIM TLV 电池字段",
                    "已读取电量",
                )
                return [row]
            row.attempts.append(error)
    row.message = "接收器已发现；耳机休眠、未回复或报文无效"
    return [row]


def read_aula(items, group, session, cfg):
    row = ds.Reading(
        "aula:" + device_key(group),
        hw.pick_device_name(items),
        "无线键盘",
        items[0].vid_pid,
        receiver=True,
        kind="keyboard",
        protocol="aula",
        verification="公开 GET_DEVICE_INFO 协议适配；本机未实测",
    )
    try:
        status = aula_proto.read_status(items)
        row.level, row.charging = status.level, status.charging
        row.source, row.message = "AULA / AJAZZ 设备信息", "已读取键盘电量"
    except hw.HidError as exc:
        row.message = "键盘已发现，暂无法读取电量"
        row.attempts.append(str(exc))
    return [row]


ADAPTERS = (
    Adapter("zowie-ew", zowie_ew.matches, read_ew),
    Adapter("zowie", _zowie, read_zowie),
    Adapter("edifier", _edifier, read_edifier),
    Adapter(
        "mchose-headset", mchose_headset_proto.matches,
        lambda items, group, session, cfg: [adapters.read_mchose_headset(items, group, session.notifications, automatic=cfg.get("_periodic", False))],
    ),
    Adapter(
        "razer",
        lambda items: any(
            d.vid == 0x1532 and d.pid in razer_proto.MODELS for d in items
        ),
        read_razer,
    ),
    Adapter(
        "mchose",
        mchose_proto.matches,
        lambda items, group, session, cfg: [
            adapters.read_mchose(items, group, session.mchose_last)
        ],
    ),
    Adapter(
        "keyboard",
        keyboard_proto.detect,
        lambda items, group, session, cfg: [
            adapters.read_keyboard(items, group, keyboard_proto.detect(items))
        ],
    ),
    Adapter(
        "logitech",
        logitech_proto.matches,
        lambda items, group, session, cfg: adapters.read_logitech(
            items, group, session.slot_names.setdefault(group, {})),
    ),
    Adapter("receiver-protocol", receiver_protocols.detect, read_receiver_protocol),
    Adapter("darkrim", _darkrim, read_darkrim),
    Adapter("aula", aula_proto.matches, read_aula),
)


def select_adapter(items):
    return next((adapter for adapter in ADAPTERS if adapter.matches(items)), None)


def is_candidate(items):
    return bool(items and not _virtual(items) and (select_adapter(items) or _generic_candidate(items)))


def _virtual(items):
    return any("virtual" in getattr(d, "product", "").lower() for d in items)


def _generic_candidate(items):
    name = " ".join(getattr(d, "product", "") for d in items).lower()
    if vendor_candidate(items) or any(w in name for w in (
        "wireless", "receiver", "dongle", "2.4g", "无线", "接收器",
        "mchose", "迈从", "dareu", "达尔优", "royal kludge",
    )):
        return True
    # Descriptors live only for the resident cache generation. Never retain
    # a transient open failure as an authoritative negative capability.
    return has_battery_field(items)


def _failure(group, items, adapter, exc):
    name = adapter.name if adapter else "hid"
    d = next((d for d in items if adapter and adapter.matches([d])), items[0])
    kind, category = kind_of(items)
    receiver = name in ("zowie", "zowie-ew", "mchose-headset", "darkrim", "aula")
    if name == "logitech":
        receiver = d.pid in logitech_proto.RECEIVERS
    elif name == "edifier":
        receiver = d.pid == 0xA00B
    elif name == "razer":
        receiver = razer_proto.MODELS[d.pid].receiver
    elif name == "mchose":
        receiver = d.pid in (0x1020, 0x100A, 0x100B)
    elif name in ("keyboard", "receiver-protocol"):
        profile = adapter.matches(items)
        receiver = profile.receiver
        if name == "receiver-protocol":
            name = profile.family
            kind = profile.kind
        else:
            kind = "keyboard"
    if name in ("edifier", "darkrim", "mchose-headset"):
        kind = "headset"
    if name in ("zowie", "zowie-ew", "mchose"):
        kind = "mouse"
    ident = device_key(group)
    return ds.Reading(name + ":" + ident, hw.pick_device_name(items), category,
                      d.vid_pid, protocol=name, kind=kind, receiver=receiver,
                      receiver_key=ident if receiver else "", checked_at=time.time(),
                      message="读取失败", connection="2.4G 无线" if receiver else "连接方式未确认",
                      attempts=[str(exc)])


class ResidentWorkers:
    """Bound concurrency and never submit a second job for a blocked receiver."""
    def __init__(self, count):
        self.queue = Queue(maxsize=64)
        self.pending = {}
        for i in range(count):
            threading.Thread(target=self.run, name=f"PULSE HID {i}", daemon=True).start()

    def run(self):
        while True:
            future, fn, args = self.queue.get()
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(fn(*args))
                except Exception as exc:
                    future.set_exception(exc)
            self.queue.task_done()
            del future, fn, args

    def submit(self, group, fn, *args):
        old = self.pending.get(group)
        if old is not None and not old.done():
            return None
        future = self.pending[group] = Future()
        try:
            self.queue.put_nowait((future, fn, args))
        except Full:
            del self.pending[group]
            return None
        return future


class PollSession:
    """Owns all mutable state. Independent receivers can poll concurrently.

    A session serializes overlapping scans. Each worker handles one physical
    receiver; device-specific cross-process mutexes protect query/reply pairs.
    """

    def __init__(self, workers=4):
        self.workers = max(1, min(8, workers))
        self.lock = threading.RLock()
        self.zowie_lock = threading.Lock()
        self.zowie_states = {}
        self.mchose_last = {}
        self.slot_names = {}
        self.zowie_count = 0
        self.headset_groups = {}
        self.notifications = None
        self.descriptors = {}
        self.cache_until = 0
        self.inventory = None
        self.pool = None

    def clear(self):
        with self.lock:
            self.descriptors.clear()
            self.cache_until = 0
            self.inventory = None
            self.zowie_states.clear()
            self.mchose_last.clear()
            self.slot_names.clear()
            self.headset_groups.clear()
            if self.notifications:
                self.notifications.sync({})

    def retry_headsets(self, keys):
        """Retry cached V9 endpoints only, without enumeration or other devices.

        Full scans replace this snapshot, including removal/replug paths. Every
        protocol call still opens fresh handles and validates the interface.
        """
        with self.lock:
            groups = [(group, items) for group, items in self.headset_groups.items()
                      if "mchose-headset:" + device_key(group) in keys]
            if not groups:
                return []
            cfg = {"_periodic": True}
            if self.pool:
                return [row for batch in self._parallel(groups, cfg, None) for row in batch]
            return [row for group, items in groups for row in self._read_group(group, items, cfg)]

    def _read_group(self, group, items, cfg):
        adapter = None
        try:
            if _virtual(items):
                return []
            adapter = select_adapter(items)
            if adapter and len({(d.vid, d.pid) for d in items}) > 1:
                # A Windows container can host unrelated USB functions.
                matches = [d for d in items if adapter.matches([d])]
                if matches:
                    primary = min(matches, key=lambda d: (d.vid, d.pid))
                    items = [d for d in items if (d.vid, d.pid) == (primary.vid, primary.pid)]
            if not adapter and not _generic_candidate(items):
                return []
            rows = (
                adapter.read(items, group, self, cfg)
                if adapter
                else [adapters.read_generic(items, group)]
            )
            # A failed vendor read may still have a real standard battery field.
            # Zowie never borrows a generic percentage or another LED policy.
            if (
                adapter
                and adapter.name not in ("edifier", "zowie", "zowie-ew", "logitech", "mchose-headset")
                and all(r.stale or not r.available for r in rows)
            ):
                sample = standard_status(items)
                if sample:
                    rows[0].level, rows[0].raw_level = sample.level, sample.raw_level
                    rows[0].source, rows[0].message = (
                        sample.source,
                        "已读取标准 HID 电量",
                    )
                    rows[0].attempts.append(sample.detail)
                    rows[0].stale, rows[0].sampled_at = False, time.time()
                    rows[0].online, rows[0].charging = None, None
                    if adapter.name == "mchose":
                        self.mchose_last[group] = copy(rows[0])
        except Exception as exc:
            self.slot_names.pop(group, None)
            try:
                rows = [_failure(group, items, adapter, exc)]
            except Exception:
                rows = [_failure(group, items, None, exc)]
        now = time.time()
        for row in rows:
            row.checked_at = row.checked_at or now
            if row.available and not row.stale and not row.sampled_at and row.protocol != "zowie":
                row.sampled_at = now
            row.receiver_key = device_key(group) if row.receiver else ""
            row.interfaces = row.interfaces or [ds.interface_info(d) for d in items]
        return rows

    def _parallel(self, groups, cfg, progress):
        if self.pool is None:
            self.pool = ResidentWorkers(self.workers)
        self.pool.pending = {g: f for g, f in self.pool.pending.items() if not f.done()}
        jobs, batches, preview = {}, [], []
        # Isolate mutable state so that a timed-out driver cannot publish late.
        for group, items in groups:
            ctx = copy(self)
            ctx.zowie_states = {group: copy(self.zowie_states.get(group, ds.ZowieState()))}
            ctx.mchose_last = {group: self.mchose_last[group]} if group in self.mchose_last else {}
            ctx.slot_names = {group: self.slot_names.get(group, {}).copy()}
            future = self.pool.submit(group, ctx._read_group, group, items, cfg)
            if future is None:
                if select_adapter(items):
                    batches.append([_failure(group, items, select_adapter(items), "上次读取尚未返回")])
            else:
                jobs[future] = (group, items, ctx)
        # Six-slot HID++ receivers have independent 2 s and 0.8 s budgets.
        timeout = 20 if any(logitech_proto.matches(items) for _, items in groups) else 10
        if progress and len(jobs) > 1:
            # Most scans finish within this window. Publish only the final
            # result in that case, avoiding several full canvas/tray updates.
            _, pending = wait(jobs, timeout=.25)
            if not pending:
                progress = None
        try:
            for future in as_completed(tuple(jobs), timeout=timeout):
                group, items, ctx = jobs.pop(future)
                batch = future.result()
                if _zowie(items):
                    self.zowie_states[group] = ctx.zowie_states[group]
                self.mchose_last.update(ctx.mchose_last)
                if group in ctx.slot_names and ctx.slot_names[group]:
                    self.slot_names[group] = ctx.slot_names[group]
                else:
                    self.slot_names.pop(group, None)
                batches.append(batch)
                if progress and batch and jobs:
                    preview.extend(copy(row) for row in batch)
                    progress(list(preview))
        except TimeoutError:
            pass
        for future, (group, items, _) in jobs.items():
            future.cancel()
            self.zowie_states.pop(group, None)
            self.slot_names.pop(group, None)
            adapter = select_adapter(items)
            if adapter or vendor_candidate(items):
                batches.append([_failure(group, items, adapter, "设备读取超时")])
        return batches

    def read(self, interfaces, *, config=None, progress=None):
        with self.lock:
            groups = physical_groups(interfaces)
            self.headset_groups = {group: items for group, items in groups
                                   if mchose_headset_proto.matches(items)}
            if self.notifications:
                self.notifications.sync(self.headset_groups)
            active = {group for group, _ in groups}
            for cache in (self.zowie_states, self.mchose_last, self.slot_names):
                for group in set(cache) - active:
                    del cache[group]
            self.zowie_count = sum(_zowie(items) for _, items in groups)
            cfg = config if config is not None else tc.load_config()
            if progress and groups:
                batches = self._parallel(groups, cfg, progress)
            elif len(groups) < 2 or self.workers == 1:
                batches = [
                    self._read_group(group, items, cfg) for group, items in groups
                ]
            else:
                with ThreadPoolExecutor(
                    max_workers=self.workers, thread_name_prefix="PULSE HID"
                ) as pool:
                    batches = list(
                        pool.map(lambda pair: self._read_group(*pair, cfg), groups)
                    )
            rows = [row for batch in batches for row in batch]
            return sorted(
                rows,
                key=lambda r: (
                    {"zowie": 0, "zowie-ew": 0, "edifier": 1, "razer": 2}.get(r.protocol, 3),
                    r.name,
                    r.key,
                ),
            )


default_session = PollSession()
# Compatibility aliases for existing integrations; new callers can own a session.
_zowie_states = default_session.zowie_states
_mchose_last = default_session.mchose_last
read_devices = default_session.read
read_generic = adapters.read_generic
read_logitech = adapters.read_logitech
read_keyboard = adapters.read_keyboard
