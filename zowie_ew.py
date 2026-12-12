"""Read U2-EW telemetry via the EW receiver's Setting to Share HID protocol."""

from dataclasses import dataclass
import time

import hid_win as hw
from device_identity import physical_groups
from zowie_proto import serialized


RECEIVER_IDS = {(0x04A5, 0x8020), (0x04A5, 0x8021)}
U2_MODEL_BYTE = 0x22
CONNECTION = 0x55
MODEL = 0x53
BATTERY = 0x15


def matches(items):
    return any((d.vid, d.pid) in RECEIVER_IDS for d in items)


@dataclass(frozen=True)
class Status:
    connected: bool
    model_byte: int | None = None
    level: int | None = None
    charging: bool | None = None
    voltage: float | None = None


def _query(reader, writer, command):
    # Responses have no command echo. Check the report length, ID and the
    # command-specific success byte before interpreting any payload.
    status_offset = {CONNECTION: 2, MODEL: 2, BATTERY: 5}[command]
    reader.drain()
    writer.write_output(bytes((8, 0xB4, command)).ljust(16, b"\0"), use_hidd=False)
    end = time.monotonic() + 0.9
    for _ in range(16):
        left = end - time.monotonic()
        if left <= 0:
            break
        reply = reader.read_input(timeout_ms=max(1, round(1000 * left)))
        if not reply:
            break
        if reply[0] != 9:  # Only skip definitely unrelated report IDs.
            continue
        if len(reply) == 16 and reply[status_offset] == 0xC8:
            return _payload(command, status_offset, reply)
        break
    raise hw.HidError(f"EW 查询 {command:02X} 未收到有效回复")


def _payload(command, status_offset, reply):
    if command == CONNECTION and reply[1] not in (0, 1):
        raise hw.HidError("EW 连接状态无效")
    return reply[1:status_offset]


def read_status(items):
    groups = physical_groups([d for d in items if (d.vid, d.pid) in RECEIVER_IDS])
    if len(groups) != 1:
        raise hw.HidError("需要一个 EW 物理接收器")
    endpoints = groups[0][1]
    inputs = [d for d in endpoints if d.usage_page == 0xFF04 and d.input_len == 16]
    outputs = [d for d in endpoints if d.usage_page == 0xFF03 and d.output_len == 16]
    if len(inputs) != 1 or len(outputs) != 1:
        raise hw.HidError("EW 接收器缺少唯一的 FF03/FF04 接口对")
    with serialized(), hw.HidDevice(inputs[0].path) as reader, hw.HidDevice(
        outputs[0].path, write=True
    ) as writer:
        reader.require_report(hw.HidP_Input, 9)
        writer.require_report(hw.HidP_Output, 8)
        if not _query(reader, writer, CONNECTION)[0]:
            return Status(False)
        model = _query(reader, writer, MODEL)[0]
        if model != U2_MODEL_BYTE:
            return Status(True, model)
        payload = _query(reader, writer, BATTERY)
        # A disconnect or a newly paired model invalidates the cached battery.
        if not _query(reader, writer, CONNECTION)[0]:
            return Status(False)
        model = _query(reader, writer, MODEL)[0]
        if model != U2_MODEL_BYTE:
            return Status(True, model)
    voltage = int.from_bytes(payload[:2], "big") / 100
    level, charging = payload[2:]
    if level > 100 or not 3 <= voltage <= 5:
        raise hw.HidError("U2-EW 返回的电量或电压无效")
    return Status(True, model, level, {0: False, 1: True}.get(charging), voltage)
