from contextlib import nullcontext
import unittest
from unittest.mock import MagicMock, patch

import device_discovery as discovery
from glass_renderer import GlassRenderer
from glass_view import device_art_variant
import hid_win as hw
from test_discovery import iface
import zowie_ew as ew


def frame(prefix):
    return bytes.fromhex(prefix).ljust(16, b"\0")


ONLINE = frame("09 01 C8")
OFFLINE = frame("09 00 C8")
U2 = frame("09 22 C8")
OTHER = frame("09 24 C8")
BATTERY = frame("09 01 85 39 00 C8 02")


def endpoints(group="EW", pid=0x8020):
    reader, writer = [iface(0x04A5, pid, group) for _ in range(2)]
    reader.usage_page = 0xFF04
    writer.usage_page, writer.input_len, writer.output_len = 0xFF03, 0, 16
    writer.path += "-out"
    return [reader, writer]


class EwTests(unittest.TestCase):
    def read(self, replies):
        reader, writer = MagicMock(), MagicMock()
        reader.__enter__.return_value = reader
        writer.__enter__.return_value = writer
        reader.read_input.side_effect = replies
        cfg = {"zowie_model": "EC2-DW", "zowie_models": {}}
        with patch.object(hw, "HidDevice", side_effect=[reader, writer]), \
             patch.object(ew, "serialized", return_value=nullcontext()), \
             patch.object(discovery.tc, "load_config", return_value=cfg):
            row, = discovery.PollSession().read(endpoints())
        commands = []
        for call in writer.write_output.call_args_list:
            packet, = call.args
            self.assertEqual(packet, bytes((8, 0xB4, packet[2])) + bytes(13))
            self.assertIs(call.kwargs["use_hidd"], False)
            commands.append(packet[2])
        return row, commands

    def test_wireless_model_native_percentage_and_art(self):
        row, commands = self.read([ONLINE, U2, BATTERY, ONLINE, U2])
        self.assertEqual(commands, [0x55, 0x53, 0x15, 0x55, 0x53])
        self.assertEqual((row.model, row.value_text, row.voltage, row.charging),
                         ("U2-EW", "57%", 3.89, False))
        self.assertTrue(row.online and row.receiver)
        renderer = GlassRenderer()
        variant = device_art_variant(row)
        self.assertEqual(variant, "zowie-u2-ew")
        image = renderer.device("mouse", size=184, variant=variant)
        self.assertEqual(image.size, (184, 184))
        self.assertEqual(renderer._device_sources[variant].getchannel("A").getextrema(), (0, 255))
        self.assertNotEqual(image.tobytes(), renderer.device("mouse", size=184).tobytes())

    def test_zero_full_and_charging(self):
        for level in (0, 100):
            packet = frame(f"09 01 85 {level:02x} 01 C8")
            row, _ = self.read([ONLINE, U2, packet, ONLINE, U2])
            self.assertEqual(row.level, level)
            self.assertTrue(row.charging)

    def test_offline_or_different_model_cannot_retain_u2_art_or_battery(self):
        for replies in ([OFFLINE], [ONLINE, OTHER], [ONLINE, U2, BATTERY, OFFLINE],
                        [ONLINE, U2, BATTERY, ONLINE, OTHER]):
            row, commands = self.read(replies)
            self.assertFalse(row.available)
            self.assertIsNone(device_art_variant(row))
            self.assertIsNone(row.charging)
            self.assertEqual(len(commands), len(replies))

    def test_invalid_voltage_soc_status_length_and_timeout(self):
        for packet in (frame("09 00 00 00 00 C8"), frame("09 01 85 65 00 C8"),
                       frame("09 01 85 39 00 E6"), frame("08 01 85 39 00 C8"),
                       BATTERY[:6], None):
            row, _ = self.read([ONLINE, U2, packet, ONLINE, U2])
            self.assertFalse(row.available)
            self.assertIsNone(row.charging)

    def test_wrong_pid_missing_collection_or_mixed_receivers_do_no_io(self):
        for items in (endpoints(pid=0x800A), endpoints()[:1], endpoints() * 2,
                      endpoints("A")[:1] + endpoints("B")[1:]):
            with patch.object(hw, "HidDevice") as opened, self.assertRaises(hw.HidError):
                ew.read_status(items)
            opened.assert_not_called()
