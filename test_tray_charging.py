"""Offline charging transitions, timer boundaries and cold-start regressions."""
from dataclasses import replace
from types import SimpleNamespace
import subprocess
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

import device_adapters
import device_service
import edifier_proto
import headset_notifications as hn
import mchose_headset_proto as v9
import modern_ui
from readings import Reading, charge_label
import resident_app as resident
import tray_common as tc
import win_icon
from test_mchose_headset import reply
import test_zowie_ew as ew


class ChargingTrayTests(unittest.TestCase):
    def test_unchanged_percent_switches_icon_but_timestamp_only_updates_tip(self):
        tray = resident.ResidentTray(SimpleNamespace())
        published = []

        def notify(action, ref):
            item = ref._obj
            published.append((action, item.uFlags, item.szTip))
            return True

        u2 = ew.EwTests()
        mouse, _ = u2.read([ew.ONLINE, ew.U2, ew.BATTERY, ew.ONLINE, ew.U2])
        charging, _ = u2.read([ew.ONLINE, ew.U2, ew.frame("09 01 94 39 01 C8"), ew.ONLINE, ew.U2])
        with (patch.object(win_icon, "make_hicon", return_value=11) as render,
              patch.object(resident.native.SHELL32, "Shell_NotifyIconW", side_effect=notify)):
            for row in (mouse, charging, replace(charging, sampled_at=42), mouse):
                tray.update_readings([row])
                tray.update_icons()
        self.assertEqual([call.kwargs["charging"] for call in render.call_args_list], [False, True, False])
        self.assertEqual([call.args[0] for call in render.call_args_list], ["57"] * 3)
        self.assertTrue(all(call.args[2] == win_icon.STYLE_MOUSE for call in render.call_args_list))
        self.assertIn("鼠标 · ZOWIE U2-EW", published[0][2])
        self.assertIn("57% · 正在充电", published[1][2])
        self.assertEqual(published[2][:2], (resident.native.NIM_MODIFY, resident.native.NIF_TIP))
        self.assertIn("未充电", published[3][2])

    def test_v9_charge_full_discharge_and_sleep_at_same_level(self):
        row = Reading("v9", "V9", "", "", kind="headset", protocol="mchose-headset")
        for state, expected in ((3, "正在充电"), (4, "已充满"), (2, "未充电"), (0x1A, "")):
            device_adapters.apply_headset_status(row, v9.parse_reply(reply(100, state)), 23)
            glyph, _, bolt, info = resident.icon_data(resident.IconRow.freeze(row))
            self.assertEqual(glyph, "--" if state == 0x1A else "100")
            self.assertEqual(charge_label(row), expected)
            self.assertEqual(bolt, state == 3)
            self.assertIn(expected, info)

    def test_noncurrent_unknown_or_absent_readings_never_show_charging(self):
        row = Reading("m", "Mouse", "", "", kind="mouse", level=85, charging=True)
        for changes in (dict(stale=True), dict(online=False), dict(level=None),
                        dict(present=False), dict(charging=None)):
            reading = replace(row, **changes)
            self.assertFalse(resident.icon_data(reading)[2])
            self.assertEqual(charge_label(reading), "")
        for changes in (dict(display_band="高档"), dict(voltage=3.96)):
            data = resident.icon_data(replace(row, level=None, **changes))
            self.assertTrue(data[2])
            self.assertIn("正在充电", data[3])

    def test_native_cache_separates_charging_and_disposes_both(self):
        try:
            for style in (win_icon.STYLE_HEADSET, win_icon.STYLE_MOUSE):
                first = win_icon.make_hicon("89", (93, 220, 138), style)
                second = win_icon.make_hicon("89", (93, 220, 138), style, charging=True)
                self.assertTrue(first and second)
                self.assertNotEqual(first, second)
                self.assertEqual(first, win_icon.make_hicon("89", (93, 220, 138), style))
        finally:
            win_icon.destroy_all()
        self.assertFalse(win_icon._icon_cache)

    def test_g5_prefers_combined_charge_and_level_then_falls_back_safely(self):
        device = SimpleNamespace(vid=0x35BB, pid=0xA00B, vid_pid="35BB:A00B",
                                 path="x#mi_03&col03#x", usage_page=0xFF02,
                                 describe_usage=lambda: "FF02", input_len=64, output_len=64, feature_len=0)
        ok = edifier_proto.HeadsetStatus(62, True, True)
        with (patch.object(device_service, "standard_read", return_value=True) as standard,
              patch.object(edifier_proto, "read_status", side_effect=[ok, OSError()])):
            self.assertTrue(device_service.read_headset([device]).charging)
            standard.assert_not_called()
            self.assertIsNone(device_service.read_headset([device]).charging)
            standard.assert_called_once()


class ResidentTimerTests(unittest.TestCase):
    def setUp(self):
        with patch.object(tc, "load_config", return_value=dict(tc.DEFAULT_CONFIG, auto_refresh=True)):
            self.ui = modern_ui.Dashboard(None, resident=True)
        self.ui.tray = MagicMock()

    def test_silence_invalidates_live_charging_without_requerying_all_devices(self):
        ui = self.ui
        ui.notifications = hn.HeadsetNotifications()
        listener = ui.notifications.listeners["v9"] = hn.BatteryListener("mock")
        row = Reading("v9", "V9", "", "", kind="headset", protocol="mchose-headset")
        ui.rows = [row]
        ui.next_refresh = 600
        with patch.object(time, "monotonic", return_value=100) as now:
            listener.record(1, v9.Status(72, True, True))
            ui.pump()
            self.assertEqual(ui.timer, 190)
            now.return_value = 130
            listener.record(2, v9.Status(72, True, True))
            now.return_value = 190
            ui.scheduled_refresh()
            self.assertEqual(ui.timer, 220)
            self.assertEqual(row.sampled_at, 2)
            self.assertTrue(row.charging)
            now.return_value = 220
            ui.scheduled_refresh()
            self.assertTrue(row.stale)
            self.assertIsNone(row.charging)
            self.assertFalse(ui.headset_fresh)
            self.assertEqual(ui.timer, 230)
            self.assertEqual(ui.next_refresh, 600)
            self.assertEqual(ui.notifications.merge([row]), [])
            listener.record(3, v9.Status(72, True, True))
            ui.pump()
            self.assertTrue(row.charging)
            self.assertFalse(ui.recovery.pending)
            self.assertTrue(ui.headset_fresh)
            listener.latest = None
            ui.pump()
            self.assertTrue(row.stale)
            self.assertIsNone(row.charging)

    def test_change_subscription_or_pause_clears_published_bolt(self):
        ui = self.ui
        ui.notifications = hn.HeadsetNotifications()
        listener = ui.notifications.listeners["v9"] = hn.BatteryListener("mock")
        row = Reading("v9", "V9", "", "", kind="headset", protocol="mchose-headset")
        ui.rows = [row]
        listener.record(1, v9.Status(83, True, True))
        ui.pump()
        ui.tray.update_readings.reset_mock()
        ui.cfg["auto_refresh"] = False
        ui._apply_auto()
        ui.tray.update_readings.assert_called_once()
        self.assertEqual((row.level, row.stale, row.charging), (83, True, None))
        ui.tray.update_readings.reset_mock()
        ui.cfg["auto_refresh"] = True
        with patch.object(ui, "refresh") as refresh:
            ui._apply_auto()
            refresh.assert_called_once()
        ui.tray.update_readings.assert_called_once()
        self.assertIsNone(row.level)
        self.assertFalse(row.stale)

    def test_background_without_a_window_can_refresh_hide_and_exit(self):
        ui = self.ui
        ui.messages.put(("action", "hide"))
        ui.messages.put(("action", "devices_changed"))
        ui.messages.put(("action", "exit"))
        with patch.object(ui, "refresh") as refresh, patch.object(modern_ui, "_new_window") as create:
            ui.run()
            create.assert_not_called()
            refresh.assert_called_once()
        self.assertTrue(ui.closed)
        ui.tray.shutdown.assert_called_once()

    def test_cold_start_imports_no_tk_or_pillow_on_placeholder(self):
        subprocess.run([sys.executable, "-B", "-c", """
import modern_ui, resident_app, sys, win_icon, device_discovery
win_icon.render_rgba("--", 16, (150,155,160))
if set(sys.modules).intersection({"tkinter", "_tkinter", "PIL", "glass_renderer"}):
    raise RuntimeError("Unexpected graphics import during tray-only startup")
"""], check=True)

    def test_first_open_preserves_pending_hotplug_deadline_and_rows(self):
        ui = self.ui
        root = MagicMock()
        root.winfo_ismapped.return_value = False
        with patch.object(time, "monotonic", return_value=100) as now:
            ui.devices_changed()
            now.return_value = 100.2
            rows = ui.rows
            with (patch.object(modern_ui, "_new_window", return_value=root),
                  patch.object(ui, "_init_panel", side_effect=lambda w: setattr(ui, "root", w))):
                ui.show()
            root.after.assert_called_once_with(250, ui.refresh_devices)
            self.assertIs(ui.rows, rows)
            self.assertTrue(ui.visible)
