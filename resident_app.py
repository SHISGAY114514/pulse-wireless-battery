"""One persistent Tk process owns both the panel and native notification icons."""
from __future__ import annotations
import ctypes
import os
import time
import threading
from dataclasses import dataclass
from ctypes import wintypes
import tray_common as tc
import tray_app as native
import win_icon
import hid_win as hw
import device_service as service
from readings import charge_label

U, K = tc.USER32, tc.KERNEL32
U.CreatePopupMenu.restype = ctypes.c_void_p
U.CreatePopupMenu.argtypes = []
U.AppendMenuW.restype = wintypes.BOOL
U.AppendMenuW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
U.DestroyMenu.argtypes = [ctypes.c_void_p]
U.DestroyMenu.restype = wintypes.BOOL
U.TrackPopupMenu.restype = wintypes.UINT
U.TrackPopupMenu.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
U.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
U.GetCursorPos.restype = wintypes.BOOL
U.SendMessageTimeoutW.restype = ctypes.c_ssize_t
U.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t,
                                 ctypes.c_ssize_t, wintypes.UINT, wintypes.UINT,
                                 ctypes.POINTER(ctypes.c_size_t)]
OPEN, REFRESH, AUTOSTART, EXIT = 1101, 1102, 1103, 1104
UPDATE_ICONS, STOP_NATIVE = native.WM_APP + 20, native.WM_APP + 21


def _icon_style(kind: str) -> str:
    """Keep the device silhouette independent of level and charging."""
    if kind == 'headset':
        return win_icon.STYLE_HEADSET
    if kind == 'keyboard':
        return win_icon.STYLE_KEYBOARD
    if kind == 'mouse':
        return win_icon.STYLE_MOUSE
    return win_icon.STYLE_BADGE


@dataclass(frozen=True)
class IconRow:
    key: str
    name: str
    kind: str
    protocol: str
    level: int | None
    voltage: float | None
    display_band: str
    charging: bool | None
    online: bool | None
    stale: bool
    message: str
    sampled_at: float
    checked_at: float
    receiver: bool
    receiver_key: str
    present: bool = True

    @classmethod
    def freeze(cls, row):
        return cls(*(getattr(row, key) for key in cls.__dataclass_fields__))


def tooltip(name, info):
    # Shell reserves one UTF-16 code unit for the NUL terminator.
    info = info.encode("utf-16-le", "replace")[:204].decode("utf-16-le", "ignore")
    limit = 252 - len(info.encode("utf-16-le"))
    name = name.encode("utf-16-le", "replace")
    prefix = name.decode("utf-16-le") if len(name) <= limit else (
        name[:limit - 2].decode("utf-16-le", "ignore") + "…")
    return prefix + "：" + info


def icon_data(row):
    if row is None:
        return "--", (150,155,160), False, "尚未发现电量设备，点击打开面板"
    if row.level is not None:
        glyph = str(row.level)
        color = native.TrayApp._color(row.level)
        info = glyph + "%"
    else:
        glyph, color = {"高档":("H",(93,220,138)), "中档":("M",(245,196,81)),
                        "低档":("L",(255,107,107))}.get(
                            row.display_band, ("V" if row.voltage is not None else "--", (150,155,160)))
        info = row.display_band or ("" if row.voltage is not None else row.message)
    state = charge_label(row)
    if row.stale:
        color = (140,145,150)
        info += " · 非当前值"
    elif state:
        info += (" · " if info else "") + state
    elif row.protocol == "zowie-ew" and row.level is not None:
        info += " · 充电状态未知"
    if row.voltage is not None:
        info += (" · " if info else "") + f"{row.voltage:.2f} V"
        if row.protocol == "zowie" and row.display_band:
            info += " · 按电压推断"
        if row.protocol == "zowie" and row.name.find("-CW") < 0:
            info += " · 缓存采样时间未知"
    elif row.display_band:
        info += " · 设备原生档位"
    stamp = row.sampled_at or row.checked_at
    if stamp:
        info += (" · 报告 " if row.sampled_at else " · 查询 ") + time.strftime("%H:%M:%S", time.localtime(stamp))
    return glyph, color, state == "正在充电" and row.kind in ("mouse", "headset"), info


class DeviceNotificationFilter(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('kind',wintypes.DWORD),('reserved',wintypes.DWORD),
              ('class_guid',hw.GUID),('name',ctypes.c_wchar*1)]

U.RegisterDeviceNotificationW.restype=ctypes.c_void_p
U.RegisterDeviceNotificationW.argtypes=[ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD]
U.UnregisterDeviceNotification.restype=wintypes.BOOL
U.UnregisterDeviceNotification.argtypes=[ctypes.c_void_p]

def runtime_status():
    hwnd = tc.tray_hwnd()
    bits = ctypes.c_size_t()
    response = 0
    if hwnd:
        msg = U.RegisterWindowMessageW(tc.MSG_STATUS)
        response = U.SendMessageTimeoutW(hwnd, msg, 0, 0, 2, 1000, ctypes.byref(bits))
    return {"running": bool(response and bits.value & 1),
            "panel_visible": bool(bits.value & 2), "tray_ready": bool(bits.value & 4),
            "reading": bool(bits.value & 8), "headset_readable": bool(bits.value & 16),
            "mouse_voltage_readable": bool(bits.value & 64),
            "razer_readable": bool(bits.value & 128),
            "device_notifications": bool(bits.value & 256),
            "scan_id": (bits.value >> 40) & 65535,
            "scan_failed": bool(bits.value & 512),
            "headset_fresh": bool(bits.value & 1024),
            "device_count": (bits.value >> 16) & 255,
            "receiver_count": (bits.value >> 24) & 255,
            "icon_count": (bits.value >> 32) & 255,
            "charging_icon_count": (bits.value >> 56) & 127,
            "auto_refresh": bool(bits.value & 32),
            "autostart": tc.is_autostart_enabled(), "config_path": tc.CONFIG_PATH}

class ResidentTray(native.TrayApp):
    def __init__(self, dashboard):
        super().__init__()
        self.dashboard = dashboard
        self.stopping = False
        self.icon_ids = set()
        self.applied = {}
        self.retry_count = 0
        self.icon_entries = []
        self.device_uids = {}
        self.next_uid = 2
        self.pending_rows = ()
        self.device_notification = None
        self.started = threading.Event()
        self.thread = None
        self.start_error = None
        self.messages = {name: U.RegisterWindowMessageW(value) for name, value in
                         {"show":tc.MSG_SHOW,"hide":tc.MSG_HIDE,"status":tc.MSG_STATUS,
                          "refresh":tc.MSG_REFRESH,"exit":tc.MSG_EXIT}.items()}

    def start(self):
        self.thread = threading.Thread(target=self._native_loop,name="PULSE tray",daemon=True)
        self.thread.start()
        if not self.started.wait(8):
            raise OSError("PULSE 托盘启动超时")
        if self.start_error:
            raise self.start_error

    def _native_loop(self):
        try:
            self._create_window()
            self.started.set()
            msg = native.MSG()
            while U.GetMessageW(ctypes.byref(msg),None,0,0)>0:
                U.TranslateMessage(ctypes.byref(msg))
                U.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            self.start_error = exc
            self.started.set()
        finally:
            self._destroy_native()

    def _create_window(self):
        self.wndproc_ref = native.WNDPROC(self.wnd_proc)
        wc = native.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = self.wndproc_ref
        wc.hInstance = K.GetModuleHandleW(None)
        wc.lpszClassName = tc.WND_CLASS
        if not U.RegisterClassExW(ctypes.byref(wc)):
            raise OSError(ctypes.get_last_error(), "无法注册 PULSE 后台窗口")
        self.hwnd = U.CreateWindowExW(0,tc.WND_CLASS,tc.APP_NAME,0,0,0,0,0,
                                      None,None,wc.hInstance,None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "无法启动 PULSE 托盘")
        self.add_icons()
        # Explorer may not be ready yet at login. Keep the retry timer alive.
        device_filter=DeviceNotificationFilter()
        device_filter.size=ctypes.sizeof(device_filter)
        device_filter.kind=5  # DBT_DEVTYP_DEVICEINTERFACE
        device_filter.class_guid=hw.HID_GUID
        self.device_notification=U.RegisterDeviceNotificationW(self.hwnd,ctypes.byref(device_filter),0)
        os.makedirs(tc.DATA_DIR,exist_ok=True)
        tc.write_pid()

    def add_icons(self):
        self.icon_ids.clear()
        self.applied.clear()
        self.retry_count = 0
        self.update_icons()

    def _remove(self, uid):
        nid = self._nid(uid)
        nid.uFlags = 0
        native.SHELL32.Shell_NotifyIconW(native.NIM_DELETE, ctypes.byref(nid))
        self.icon_ids.discard(uid)
        self.applied.pop(uid, None)

    def remove_icons(self):
        for uid in tuple(self.icon_ids):
            self._remove(uid)
        self.icons_added = False

    def update_icons(self):
        rows = [row for row in self.pending_rows if row.present]
        entries = []
        for row in rows:
            if row.key not in self.device_uids:
                self.device_uids[row.key] = self.next_uid
                self.next_uid += 1
            entries.append((self.device_uids[row.key], row.name, _icon_style(row.kind), row))
        if len(self.device_uids) > max(64, len(rows)):
            active = {row.key for row in rows}
            self.device_uids = {k: uid for k, uid in self.device_uids.items() if k in active}
        desired = {e[0] for e in entries}
        for uid in self.icon_ids - desired - {1}:
            self._remove(uid)
        failed = False
        for uid, name, style, row in entries:
            if not self._publish(uid, name, style, row):
                failed = True
        if self.icon_ids - {1}:
            if 1 in self.icon_ids:
                self._remove(1)
        elif not self._publish(1, "PULSE", win_icon.STYLE_NUMBER, None):
            failed = True
        self.icons_added = bool(self.icon_ids)
        if not failed:
            self.retry_count = 0
        elif self.hwnd and not self.stopping:
            U.SetTimer(self.hwnd, 41, min(30000, 500 << min(6, self.retry_count)), None)
            self.retry_count = min(6, self.retry_count + 1)

    def _publish(self, uid, name, style, row):
        try:
            glyph, color, charging, info = icon_data(row)
            visual = (glyph, color, style, charging)
            category = {"mouse": "鼠标", "headset": "耳机"}.get(style)
            tip = tooltip(f"{category} · {name}" if category else name, info)
            current = (visual, tip)
            previous = self.applied.get(uid)
            if previous == current and uid in self.icon_ids:
                return True
            action = native.NIM_MODIFY if uid in self.icon_ids else native.NIM_ADD
            # A new timestamp should change only the tooltip, never the bitmap.
            tip_only = action == native.NIM_MODIFY and previous and previous[0] == visual
            if self._apply_icon(action, uid, None if tip_only else visual, tip):
                self.icon_ids.add(uid)
                self.applied[uid] = current
                return True
            if action == native.NIM_MODIFY:
                self._remove(uid)
        except (ValueError, OSError, TypeError, OverflowError):
            self.applied.pop(uid, None)
        return False

    def update_readings(self, rows):
        snapshot = tuple(IconRow.freeze(r) for r in rows if r.present)
        if snapshot == self.pending_rows and self.icons_added:
            return
        self.pending_rows = snapshot
        if self.hwnd:
            U.PostMessageW(self.hwnd, UPDATE_ICONS, 0, 0)

    def _apply_icon(self, action, uid, visual, tip):
        nid = self._nid(uid)
        if visual is None:
            nid.uFlags = native.NIF_TIP
        else:
            glyph, color, style, charging = visual
            nid.hIcon = win_icon.make_hicon(glyph, color, style, charging=charging)
            if not nid.hIcon:
                return False
        nid.szTip = tip
        return bool(native.SHELL32.Shell_NotifyIconW(action, ctypes.byref(nid)))

    def open_ui(self):
        self.dashboard.messages.put(("action","show"))

    def refresh_now(self):
        self.dashboard.messages.put(("action","refresh"))

    def handle_command(self, command):
        if command == OPEN:
            self.open_ui()
        elif command == REFRESH:
            self.refresh_now()
        elif command == AUTOSTART:
            self.dashboard.messages.put(("action","autostart"))
        elif command == EXIT:
            self.dashboard.messages.put(("action","exit"))

    def show_menu(self):
        menu = U.CreatePopupMenu()
        if not menu:
            return
        try:
            U.AppendMenuW(menu,0,OPEN,"打开电量面板")
            U.AppendMenuW(menu,0,REFRESH,"刷新电量")
            U.AppendMenuW(menu,8 if tc.is_autostart_enabled() else 0,AUTOSTART,"开机自动运行")
            U.AppendMenuW(menu,0x800,0,None)
            U.AppendMenuW(menu,0,EXIT,"退出 PULSE")
            point = wintypes.POINT()
            U.GetCursorPos(ctypes.byref(point))
            U.SetForegroundWindow(self.hwnd)
            command = U.TrackPopupMenu(menu,0x100|0x2,point.x,point.y,0,self.hwnd,None)
            U.PostMessageW(self.hwnd,native.WM_NULL,0,0)
            self.handle_command(command)
        finally:
            U.DestroyMenu(menu)

    def wnd_proc(self, hwnd, msg, wparam, lparam):
        if msg == self.messages.get("status"):
            rows = self.pending_rows if hasattr(self.dashboard, "scan_id") else self.dashboard.rows
            return (1 | (2 if self.dashboard.visible else 0)
                    | ((getattr(self.dashboard, "scan_id", 0) & 65535) << 40)
                    | (min(127, sum(visual[3] for visual, _ in self.applied.values())) << 56)
                    | (512 if getattr(self.dashboard, "scan_error", "") else 0)
                    | (1024 if getattr(self.dashboard, "headset_fresh", False) else 0)
                    | (4 if self.icons_added else 0) | (8 if self.dashboard.busy else 0)
                    | (16 if any(r.kind=="headset" and r.present and not r.stale and r.level is not None
                                 for r in rows) else 0)
                    | (64 if any(r.protocol in ("zowie", "zowie-ew") and r.voltage is not None for r in rows) else 0)
                    | (128 if any(r.protocol=="razer" and r.level is not None for r in rows) else 0)
                    | (256 if self.device_notification else 0)
                    | (32 if self.dashboard.auto else 0)
                    | (min(255,sum(r.present for r in rows)) << 16)
                    | (min(255,service.receiver_count(rows)) << 24)
                    | (min(255,len(self.icon_ids)) << 32))
        if msg == self.messages.get("show"):
            self.open_ui()
        elif msg == self.messages.get("hide"):
            self.dashboard.messages.put(("action","hide"))
        elif msg == self.messages.get("refresh"):
            self.refresh_now()
        elif msg in (self.messages.get("exit"),self.msg_quit):
            self.dashboard.messages.put(("action","exit"))
        elif msg == 0x0219:  # WM_DEVICECHANGE; input remains on the Tk queue.
            # DBT_DEVNODES_CHANGED also fires for unrelated network, audio
            # and display changes. Use it only if HID registration failed.
            if int(wparam) in (0x8000, 0x8004) or (wparam == 7 and not self.device_notification):
                self.dashboard.messages.put(("action","devices_changed"))
            return 1
        elif msg == native.MSG_TRAY_CALLBACK:
            event = int(lparam) & 0xFFFF
            if event in (native.WM_LBUTTONUP,native.WM_LBUTTONDBLCLK):
                self.open_ui()
            elif event == native.WM_RBUTTONUP:
                self.show_menu()
        elif msg == self.msg_reload:
            self.dashboard.messages.put(("action","reload"))
        elif msg == native.WM_TIMER and wparam in (41, 42):
            U.KillTimer(hwnd, wparam)
            if wparam == 42:
                self.applied.clear()
            self.update_icons()
        elif msg in (0x02E0, 0x007E, 0x001A):  # DPI, display, or settings changed
            U.SetTimer(hwnd, 42, 350, None)
        elif msg == 0x0218 and wparam in (7, 18):  # resume
            self.dashboard.messages.put(("action", "devices_changed"))
        elif msg == UPDATE_ICONS:
            self.update_icons()
        elif msg == STOP_NATIVE:
            self.remove_icons()
            self.icon_ids.clear()
            self.icons_added=False
            U.DestroyWindow(hwnd)
            self.hwnd=None
        elif msg == self.taskbar_created_msg:
            self.add_icons()
        elif msg == native.WM_DESTROY:
            U.PostQuitMessage(0)  # Ends only the separate native tray thread's loop.
            return 0
        else:
            return U.DefWindowProcW(hwnd,msg,wparam,lparam)
        return 0

    def shutdown(self):
        if self.stopping:
            return
        self.stopping = True
        if self.hwnd:
            U.PostMessageW(self.hwnd,STOP_NATIVE,0,0)
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=4)

    def _destroy_native(self):
        if self.device_notification:
            U.UnregisterDeviceNotification(self.device_notification)
            self.device_notification=None
        if self.hwnd:
            self.remove_icons()
            hwnd,self.hwnd = self.hwnd,None
            U.DestroyWindow(hwnd)
        self.icon_ids.clear()
        win_icon.destroy_all()
        tc.remove_pid()

def run(background=False):
    mutex = K.CreateMutexW(None,False,tc.MUTEX_NAME)
    if not mutex:
        raise OSError("无法创建 PULSE 单实例锁")
    try:
        if ctypes.get_last_error()==183:
            # The first instance may still be constructing Tk and its tray window.
            until=time.monotonic()+8
            while not tc.tray_hwnd() and time.monotonic()<until:
                time.sleep(.05)
            if not tc.tray_hwnd():
                raise OSError("已有 PULSE 实例未响应，请退出旧实例后重试")
            if not background:
                tc.post_to_tray(tc.MSG_SHOW)
            return
        from modern_ui import build_dashboard
        from device_discovery import default_session
        from headset_notifications import HeadsetNotifications
        dashboard = build_dashboard(start_hidden=background)
        subscriptions = HeadsetNotifications(dashboard.messages.wake.set)
        subscriptions.set_enabled(dashboard.auto)
        default_session.notifications = dashboard.notifications = subscriptions
        tray = ResidentTray(dashboard)
        dashboard.tray = tray
        try:
            tray.start()
            dashboard.run()
        finally:
            subscriptions.set_enabled(False)
            default_session.notifications = None
            tray.shutdown()
    finally:
        K.CloseHandle(mutex)
