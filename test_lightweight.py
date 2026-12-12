"""Regression cases for the lightweight resident, using no user settings or HID."""

from contextlib import nullcontext
import ctypes
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

import battery
import device_adapters as adapters
import device_discovery as dd
import device_service as ds
import edifier_proto
import headset_notifications as hn
import hid_win as hw
import keyboard_proto as kb
import logitech_proto as logi
import mchose_headset_proto as v9
import mchose_proto
import modern_ui
import resident_app as resident
import tray_common as tc
import win_icon
import test_headset_recovery as recovery_tests
import test_zowie_ew as ew
from glass_view import device_art_variant
from readings import Reading
from test_discovery import iface
from test_mchose_headset import interface
from test_peripheral_protocols import mchose_reply
from tools.package_release import validate_archive


class SettingsTests(unittest.TestCase):
    def test_failed_write_does_not_switch_models_or_interval(self):
        ui = recovery_tests.ResidentRecoveryTests().dashboard()
        ui.feedback = MagicMock()
        with patch.object(tc.os, "makedirs", side_effect=PermissionError):
            self.assertFalse(ui._save(zowie_model="EC2-DW"))
            ui.set_interval(300)
        self.assertEqual((ui.cfg["zowie_model"], ui.cfg["interval"]), ("auto", 60))
        ui.draw.assert_not_called()

    def test_merge_independent_cli_and_ui_settings_and_preserve_corrupt_file(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp, "settings.json")
            with (
                patch.object(tc, "DATA_DIR", temp),
                patch.object(tc, "CONFIG_PATH", str(file)),
            ):
                tc.save_config(dict(tc.DEFAULT_CONFIG))
                tc.save_config({"interval": 120}, fields=("interval",))
                tc.save_config({"zowie_model": "EC2-DW"}, fields=("zowie_model",))
                self.assertEqual(tc.load_config()["interval"], 120)
                self.assertEqual(tc.load_config()["zowie_model"], "EC2-DW")
                file.write_bytes(b"broken")
                self.assertIsNone(tc.save_config(tc.DEFAULT_CONFIG))
                self.assertEqual(file.read_bytes(), b"broken")
                self.assertEqual(list(Path(temp).iterdir()), [file])

    def test_failed_migration_keeps_previous_autostart(self):
        with (
            patch.object(tc, "startup_lnk", return_value="dummy.lnk"),
            patch.object(tc.win_shell, "create_shortcut", return_value=False),
            patch.object(tc, "_set_startup_approved") as approved,
            patch.object(tc, "_clear_legacy_autostart") as legacy,
        ):
            self.assertFalse(tc.set_autostart(True))
            approved.assert_not_called()
            legacy.assert_not_called()

    def test_deleted_target_is_not_counted_as_enabled(self):
        with (
            patch.object(tc.win_shell, "shortcut_exists", return_value=True),
            patch.object(
                tc.win_shell,
                "read_shortcut",
                return_value={"target": "missing.exe", "arguments": "--background"},
            ),
        ):
            self.assertFalse(tc.is_autostart_enabled())


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.ui = recovery_tests.ResidentRecoveryTests().dashboard()
        self.ui.feedback = MagicMock()
        self.ui.visible = False

    def test_no_hidden_draws_even_during_full_scan(self):
        with patch.object(modern_ui.threading, "Thread"):
            self.ui.refresh()
            self.ui.messages.put(("readings", []))
            self.ui.pump()
        self.ui.draw.assert_not_called()
        self.assertGreater(self.ui.last_scan, 0)
        self.assertFalse(self.ui.scan_error)

    def test_error_is_not_a_device(self):
        self.ui.messages.put(
            (
                "readings",
                [
                    Reading(
                        "scan-error",
                        "error",
                        "",
                        "",
                        present=False,
                        message="unavailable",
                    )
                ],
            )
        )
        self.ui.pump()
        self.assertEqual(self.ui.scan_error, "unavailable")
        self.assertFalse(self.ui.rows)
        self.ui.tray.update_readings.assert_called_with([])

    def test_hotplug_during_failed_scan_recovers_even_when_paused(self):
        ui = self.ui
        ui.auto = False
        ui.busy = ui.devices_dirty = True
        ui.refresh = MagicMock()
        ui.refresh_devices()
        ui.messages.put(("error", (None, "failed")))
        ui.pump()
        ui.refresh.assert_called_once()
        self.assertFalse(ui.devices_dirty)

    def test_one_bad_action_does_not_disable_next_message(self):
        ui = self.ui
        ui.show = MagicMock(side_effect=RuntimeError("fail"))
        ui.close = MagicMock()
        for action in ("show", "hide"):
            ui.messages.put(("action", action))
        ui.pump()
        ui.close.assert_called_once()
        ui.root.after.assert_called()

    def test_busy_requests_coalesce_and_no_self_reload(self):
        ui = self.ui
        ui.busy = True
        for _ in range(5):
            ui.refresh()
        with patch.object(ui, "refresh") as refresh:
            ui.messages.put(("readings", []))
            ui.pump()
            refresh.assert_called_once()
        with (
            patch.object(tc, "post_to_tray") as post,
            patch.object(tc, "save_config", return_value={**ui.cfg, "interval": 300}),
        ):
            ui.set_interval(300)
            post.assert_not_called()

    def test_idle_event_driven_ui_has_no_queue_timer(self):
        self.ui._event_driven = True
        self.ui.pump()
        self.ui.root.after.assert_not_called()

    def test_partial_reading_precedes_slow_group(self):
        gate = threading.Event()
        progress = []

        def fake(items, group):
            if group == "slow":
                if not gate.wait(2):
                    raise RuntimeError("timeout")
            return Reading(group, group, "", "", level=87)

        def publish(batch):
            progress.append([row.key for row in batch])
            gate.set()

        with patch.object(adapters, "read_generic", side_effect=fake):
            rows = dd.PollSession(2).read(
                [iface(1, 1, g) for g in ("slow", "fast")],
                progress=publish,
                config=tc.DEFAULT_CONFIG,
            )
        self.assertEqual(progress, [["fast"]])
        self.assertEqual([row.level for row in rows], [87, 87])


class InputTests(unittest.TestCase):
    def test_rog_and_k99_echo_ignored_but_real_zero_retained(self):
        for pid, packet in (
            (0x1A83, b"\0\x12\x01" + bytes(62)),
            (0x024F, bytes.fromhex("13 4a 01") + bytes(16)),
        ):
            if pid == 0x024F:
                packet += bytes([sum(packet) & 255])
            dev = MagicMock()
            dev.__enter__.return_value = dev
            zero = bytearray(packet)
            zero[4] = 1
            if pid == 0x024F:
                zero[-1] = sum(zero[:-1]) & 255
            dev.read_input.side_effect = [packet, bytes(zero)]
            parser = (
                kb.parse_k99 if pid == 0x024F else lambda data: kb.parse_rog(data, 0, 6)
            )
            with patch.object(hw, "HidDevice", return_value=dev):
                status = kb.output_query(
                    NS(path="test", output_len=len(packet)), packet, parser
                )
            self.assertEqual(status.level, 0)
            self.assertEqual(dev.read_input.call_count, 2)

    def test_malformed_vendor_reply(self):
        spec = battery.BUILTIN_PROTOCOLS[1]
        raw = bytes.fromhex("08 04 00 00 00 00 32")
        self.assertFalse(battery._parse_spec_response(spec, raw, None, "output").ok)

    def test_unknown_ew_charging_and_unrelated_input(self):
        row, _ = ew.EwTests().read(
            [
                ew.frame("08 00"),
                ew.ONLINE,
                ew.U2,
                ew.frame("09 01 85 39 FF C8"),
                ew.ONLINE,
                ew.U2,
            ]
        )
        self.assertIsNone(row.charging)
        self.assertEqual(row.level, 57)

    def test_cw_mismatch_preserves_id_but_not_art(self):
        (row,) = dd.PollSession().read(
            [iface(0x4A5, 0x8006, "c")],
            config={**tc.DEFAULT_CONFIG, "zowie_model": "EC2-DW"},
        )
        self.assertEqual(row.usb_id, "04A5:8006")
        self.assertTrue(row.receiver)
        self.assertIsNone(device_art_variant(row))

    def test_failed_logitech_retains_physical_receiver(self):
        d = iface(0x46D, 0xC52B, "g")
        d.usage_page = 0xFF00
        (row,) = dd.PollSession().read([d], config=tc.DEFAULT_CONFIG)
        self.assertTrue(row.receiver)
        self.assertEqual(ds.receiver_count([row]), 1)

    def test_bad_wired_edifier_endpoint_never_writes(self):
        d = iface(0x35BB, 0xA211, "g")
        d.path += "mi_03&col02"
        with patch.object(hw, "HidDevice") as opened:
            row = ds.read_headset([d])
            self.assertEqual((row.usb_id, row.connection), ("35BB:A211", "USB 有线"))
            with self.assertRaises(hw.HidError):
                edifier_proto.read_status(d)
            opened.assert_not_called()

    def test_setupapi_error_is_not_end_of_list(self):
        with (
            patch.object(hw.setupapi, "SetupDiGetClassDevsW", return_value=1),
            patch.object(
                hw.setupapi, "SetupDiEnumDeviceInterfaces", return_value=False
            ),
            patch.object(hw.setupapi, "SetupDiDestroyDeviceInfoList") as free,
            patch.object(ctypes, "get_last_error", return_value=5),
            self.assertRaises(OSError),
        ):
            hw.enumerate_hid()
        free.assert_called_once()

    def test_latest_standard_sample_replaces_vendor_cache(self):
        sample = battery.BatteryResult(True, 25, 25, source="HID")
        status = mchose_proto.parse_reply(mchose_reply(80))
        with (
            patch.object(
                mchose_proto,
                "read_status",
                side_effect=[status, hw.HidError(), hw.HidError()],
            ),
            patch.object(dd, "standard_status", side_effect=[sample, None]),
        ):
            session = dd.PollSession(1)
            rows = [
                session.read([iface(0x5253, 0x1020, "A")], config=tc.DEFAULT_CONFIG)[0]
                for _ in range(3)
            ]
        self.assertEqual(
            [(r.level, r.stale) for r in rows], [(80, False), (25, False), (25, True)]
        )

    def test_immediate_read_error_does_not_spin(self):
        dev = MagicMock()
        dev.__enter__.return_value = dev
        dev.read_input.return_value = None
        with (
            patch.object(hw, "HidDevice", return_value=dev),
            patch.object(v9, "check_report_id"),
            patch.object(v9, "serialized", return_value=nullcontext()),
            self.assertRaises(hw.HidError),
        ):
            v9.read_status([interface()])
        self.assertLess(dev.read_input.call_count, 5)

    def test_interrupt_write_has_a_deadline(self):
        dev = hw.HidDevice.__new__(hw.HidDevice)
        dev.write_access = True
        with patch.object(dev, "_write_output_timed") as timed:
            dev.write_output(b"mock", use_hidd=False)
        timed.assert_called_once_with(b"mock", 850)


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.sub = hn.HeadsetNotifications()
        self.listener = hn.BatteryListener("mock")
        self.key = "mchose-headset:" + dd.device_key("V9")
        self.sub.listeners[self.key] = self.listener

    def test_clock_rollback_and_late_query_cannot_replace_sleep(self):
        self.listener.record(100, v9.Status(72, True, False))

        def late(*args):
            self.listener.record(90, v9.Status(None, False, None))
            return v9.Status(72, True, False)

        with patch.object(self.sub, "query", side_effect=late):
            row = adapters.read_mchose_headset([interface()], "V9", self.sub)
        self.sub.merge([row])
        self.assertIs(row.online, False)
        self.assertIsNone(row.level)

    def test_replaced_listener_refuses_old_ticket(self):
        ticket = self.sub.begin(self.key)
        replacement = hn.BatteryListener("same")
        self.sub.listeners[self.key] = replacement
        with self.assertRaises(hw.HidError):
            self.sub.query(self.key, [interface()], ticket)
        self.assertIsNone(replacement.latest)

    def test_identical_reports_keep_real_timestamp_without_repaint(self):
        row = Reading(self.key, "V9", "", "")
        status = v9.Status(33, True, True)
        self.listener.record(10, status)
        self.assertTrue(self.sub.merge([row]))
        self.listener.record(20, status)
        self.assertFalse(self.sub.merge([row]))
        self.assertEqual(row.sampled_at, 20)

    def test_stop_wakes_blocking_input_and_releases_thread(self):
        started = threading.Event()

        def wait(**kw):
            started.set()
            return None if kw["stop_flag"].wait(1) else b""

        dev = MagicMock()
        dev.__enter__.return_value = dev
        dev.read_input.side_effect = wait
        with (
            patch.object(hw, "HidDevice", return_value=dev),
            patch.object(v9, "check_report_id"),
        ):
            self.listener.start()
            self.assertTrue(started.wait(2))
            self.sub.set_enabled(False)
            self.assertFalse(self.listener.is_alive())


class IconTests(unittest.TestCase):
    def test_snapshot_tooltip_and_no_duplicate_publish(self):
        tray = resident.ResidentTray(NS(root=None, rows=[]))
        row = Reading(
            "H",
            "H" * 128,
            "",
            "",
            kind="headset",
            level=70,
            charging=True,
            sampled_at=10,
        )
        tips = []

        def notify(action, ref):
            tips.append(ref._obj.szTip)
            return True

        with (
            patch.object(win_icon, "make_hicon", return_value=1),
            patch.object(
                resident.native.SHELL32, "Shell_NotifyIconW", side_effect=notify
            ),
        ):
            tray.update_readings([row])
            row.level = 10
            self.assertEqual(tray.pending_rows[0].level, 70)
            tray.update_icons()
            tray.update_icons()
        self.assertEqual(len(tips), 1)
        self.assertIn("70% · 正在充电", tips[0])
        self.assertIn(time.strftime("%H:%M:%S", time.localtime(10)), tips[0])
        self.assertLessEqual(
            len(resident.tooltip("🎧" * 128, "88%").encode("utf-16-le")), 254
        )

    def test_failed_icon_load_retries_and_lru_destroys_old_handle(self):
        from collections import OrderedDict

        with (
            patch.object(win_icon, "_icon_cache", OrderedDict()),
            patch.object(win_icon, "ICON_LIMIT", 1),
            patch.object(
                win_icon.user32, "CreateIconFromResourceEx", side_effect=[0, 42, 43]
            ),
            patch.object(win_icon.user32, "DestroyIcon") as destroy,
        ):
            results = [
                win_icon.make_hicon(t, (93, 220, 138)) for t in ("50", "50", "51")
            ]
            self.assertEqual(results, [0, 42, 43])
            destroy.assert_called_once_with(42)

    def test_shell_failure_preserves_fallback_and_can_recover(self):
        tray = resident.ResidentTray(NS(root=None, rows=[]))
        tray.update_readings([Reading("M", "mouse", "", "", kind="mouse", level=42)])
        with (
            patch.object(tray, "_apply_icon", side_effect=[False, True, True]),
            patch.object(
                resident.native.SHELL32, "Shell_NotifyIconW", return_value=True
            ),
        ):
            tray.update_icons()
            self.assertEqual(tray.icon_ids, {1})
            tray.update_icons()
            self.assertEqual(tray.icon_ids, {2})

    def test_package_validation_rejects_changed_or_missing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "release.zip"
            with ZipFile(archive, "w") as output:
                output.writestr("README.md", b"hello")
            for items in ({"README.md": b"changed"}, {"other": b"hello"}):
                with self.assertRaises(ValueError):
                    validate_archive(archive, items)


class DriverLoadTests(unittest.TestCase):
    def test_only_periodic_reads_can_reuse_a_complete_inventory(self):
        session = dd.PollSession(1)
        device = interface()
        device.error = ""
        with (
            patch.object(dd, "default_session", session),
            patch.object(dd, "read_devices", return_value=[]),
            patch.object(hw, "enumerate_hid", return_value=[device]) as scan,
        ):
            ds.read_all(progress=bool)
            ds.read_all(progress=bool, reuse=True)
            scan.assert_called_once()
            ds.read_all(progress=bool)
            ds.read_all(progress=bool, reuse=True, invalidate=True)
            self.assertEqual(scan.call_count, 3)
            session.cache_until = 0
            device.error = "busy"
            ds.read_all(progress=bool, reuse=True)
            ds.read_all(progress=bool, reuse=True)
            self.assertEqual(scan.call_count, 5)

    def test_generic_windows_changes_do_not_trigger_hid_traffic(self):
        dashboard = NS(root=None, messages=MagicMock())
        tray = resident.ResidentTray(dashboard)
        tray.device_notification = 1
        tray.wnd_proc(None, 0x219, 7, 0)
        dashboard.messages.put.assert_not_called()
        for wparam in (0x8000, 0x8004):
            tray.wnd_proc(None, 0x219, wparam, 0)
        tray.wnd_proc(None, 0x218, 18, 0)
        self.assertEqual(dashboard.messages.put.call_count, 3)
        tray.device_notification = None
        tray.wnd_proc(None, 0x219, 7, 0)
        self.assertEqual(dashboard.messages.put.call_count, 4)

    def test_normal_refresh_yields_to_pending_hotplug(self):
        ui = recovery_tests.ResidentRecoveryTests().dashboard()
        ui.refresh = MagicMock()
        ui.devices_changed()
        ui.scheduled_refresh()
        ui.refresh.assert_not_called()
        ui.refresh_devices()
        ui.refresh.assert_called_once()

    def test_retry_near_full_refresh_uses_one_timer(self):
        ui = recovery_tests.ResidentRecoveryTests().dashboard()
        self.assertEqual(ui.recovery.next_due(12), 12)
        self.assertEqual(ui.recovery.next_due(60), 10)

    def test_no_more_than_one_in_flight_job_per_receiver(self):
        pool = dd.ResidentWorkers(1)
        gate = threading.Event()
        try:
            pending = pool.submit("A", gate.wait, 2)
            self.assertIsNone(pool.submit("A", bool))
        finally:
            gate.set()
        self.assertTrue(pending.result(3))

    def test_output_handle_reused_within_one_exchange_and_then_closed(self):
        dev = hw.HidDevice.__new__(hw.HidDevice)
        dev.handle, dev.path, dev.write_access = 12, "test", True
        dev._preparsed = dev._read_handle = dev._read_event = None
        dev._caps = NS(OutputReportByteLength=16)
        kernel = MagicMock()
        kernel.CreateFileW.return_value = 17
        kernel.CreateEventW.return_value = 23

        def write(handle, data, length, written, overlapped):
            written._obj.value = length
            return True

        kernel.WriteFile.side_effect = write
        with patch.object(hw, "kernel32", kernel), dev:
            for _ in range(5):
                dev.write_output(bytes(16), use_hidd=False)
        kernel.CreateFileW.assert_called_once()
        kernel.CreateEventW.assert_called_once()
        self.assertEqual(kernel.ResetEvent.call_count, 4)
        self.assertEqual(
            [c.args[0] for c in kernel.CloseHandle.call_args_list], [23, 17, 12]
        )

    def test_current_output_length_checked_before_write(self):
        dev = hw.HidDevice.__new__(hw.HidDevice)
        dev.handle, dev.write_access = 12, True
        dev._caps = NS(OutputReportByteLength=17)
        with patch.object(hw, "kernel32") as kernel, self.assertRaises(hw.HidError):
            dev.write_output(bytes(16), use_hidd=False)
        kernel.CreateFileW.assert_not_called()

    def test_no_output_to_ambiguous_or_oversized_vendor_collections(self):
        a = iface(0x373B, 1, "same")
        a.usage_page, a.output_len = 0xFF02, 17
        with patch.object(battery, "HidDevice") as opened:
            adapters.read_generic([a, a], "same")
            a.output_len = 64
            battery.strategy_vendor_protocol(a, include_user=False)
            opened.assert_not_called()

    def test_v9_periodic_uses_recent_push_without_writing(self):
        listener = hn.BatteryListener(interface().path)
        listener.ready.set()
        listener.record(12, v9.Status(57, True, False))
        with (
            patch.object(v9, "serialized", return_value=nullcontext()),
            patch.object(hw, "HidDevice") as opened,
        ):
            listener.query(interface(), listener.order + 1, True)
            opened.assert_not_called()

    def test_only_listener_reads_during_active_v9_query(self):
        listener = hn.BatteryListener(interface().path)
        listener.ready.set()
        dev = MagicMock()
        dev.__enter__.return_value = dev
        dev.write_output.side_effect = lambda *a, **kw: listener.record(
            12, v9.Status(50, True, False)
        )
        with (
            patch.object(v9, "serialized", return_value=nullcontext()),
            patch.object(hw, "HidDevice", return_value=dev),
            patch.object(v9, "check_report_id"),
        ):
            listener.query(interface(), 0, False)
        dev.read_input.assert_not_called()
        dev.write_output.assert_called_once()
        self.assertEqual(listener.latest[1].level, 50)

    def test_old_v9_report_is_not_live_and_identical_new_report_recovers(self):
        sub = hn.HeadsetNotifications()
        notify = MagicMock()
        listener = sub.listeners["key"] = hn.BatteryListener("path", notify)
        status = v9.Status(76, True, True)
        listener.record(1, status)
        listener.last_report -= 100
        row = Reading("key", "", "", "")
        sub.merge([row])
        self.assertTrue(row.stale)
        self.assertIsNone(row.charging)
        listener.record(2, status)
        sub.merge([row])
        self.assertFalse(row.stale)
        self.assertTrue(row.charging)
        self.assertEqual(notify.call_count, 2)

    def test_slot_name_cache_drops_missing_and_expired_slots(self):
        cache, channel = {}, MagicMock()
        channel.name.return_value = ("Mouse", "mouse")
        with patch.object(logi.time, "monotonic", return_value=0):
            for _ in range(2):
                logi._label_slots(channel, [logi.Status(1, level=50)], cache, "a")
            channel.name.assert_called_once()
        with patch.object(logi.time, "monotonic", return_value=181):
            logi._label_slots(channel, [logi.Status(1, level=49)], cache, "a")
        self.assertEqual(channel.name.call_count, 2)
        logi._label_slots(channel, [], cache, "a")
        self.assertFalse(cache)


if __name__ == "__main__":
    unittest.main()
