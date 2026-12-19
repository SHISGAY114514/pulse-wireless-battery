"""Resident dashboard: glass presentation with independent device polling."""
from __future__ import annotations
import ctypes
import queue
import threading
import time
from pathlib import Path
from readings import charge_label
import device_service as service
import tray_common as tc
import zowie_profiles as profiles
from headset_recovery import HeadsetRecovery
from glass_view import GlassView, BG, SURFACE, INK, MUTED, CYAN, window_theme


class Mailbox(queue.Queue):
    """One idle event per burst. The native tray never blocks on Tcl."""
    def __init__(self):
        super().__init__()
        self.wake = threading.Event()

    def put(self, item, *args, **kwargs):
        super().put(item, *args, **kwargs)
        self.wake.set()

    def bridge(self, view):
        import tkinter as tk
        while not view.closed:
            self.wake.wait()
            self.wake.clear()
            if view.closed:
                return
            try:
                view.root.event_generate("<<PulseReady>>", when="tail")
            except (RuntimeError, tk.TclError):
                if not view.closed:
                    self.wake.wait(.2)
                    self.wake.set()


class Dashboard(GlassView):
    def __init__(self, root, *, resident=False):
        self.root=root
        self.cfg=tc.load_config()
        self.rows=service.initial_readings()
        self.messages = Mailbox()
        self._event_driven = resident
        self.scan_id = self.last_scan = 0
        self.scan_error = ""
        self.queued_refresh = self.invalidate = self.headset_fresh = False
        self.notifications=None
        self.page="devices"
        self.busy=False
        self.auto=self.cfg["auto_refresh"]
        self.tray=None
        self.notice=""
        self.timer=None
        self.recovery=HeadsetRecovery()
        self.next_refresh=time.monotonic()
        self.resize_timer=None
        self.tray_busy=False
        self.details_window=None
        self.model_window=None
        self.device_page=0
        self.devices_dirty=False
        self.discovery_timer=None
        self.closed=False
        self.visible = False
        if root is not None:
            self._init_panel(root)
            if not resident:
                self.draw()

    def _init_panel(self, root):
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        root.dashboard = self
        root.title(tc.UI_TITLE)
        area = ctypes.wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):
            width, height = area.right-area.left-24, area.bottom-area.top-56
        else:
            width, height = root.winfo_screenwidth()-32, root.winfo_screenheight()-96
        root.geometry(f"{min(1200,width)}x{min(800,height)}")
        root.minsize(min(1000,width), min(720,height))
        root.configure(bg=BG)
        window_theme(root)
        self._widget_theme()
        self.visible=root.state()!="withdrawn"
        self.c=tk.Canvas(root,bg=BG,highlightthickness=0,bd=0)
        if height < 720:
            scroll = ttk.Scrollbar(root, orient="vertical", command=self.c.yview)
            scroll.pack(side="right", fill="y")
            self.c.configure(yscrollcommand=scroll.set)
            self.c.bind("<MouseWheel>",lambda e:self.c.yview_scroll(-int(e.delta/120),"units"))
        if width < 1000 or (height < 720 and width < 1024):
            scroll = ttk.Scrollbar(root, orient="horizontal", command=self.c.xview)
            scroll.pack(side="bottom", fill="x")
            self.c.configure(xscrollcommand=scroll.set)
        self.c.pack(fill="both",expand=True)
        self._init_glass()
        self.c.bind("<Configure>",self.resize)
        root.bind("<Control-r>",lambda _:self.refresh())
        root.bind("<Control-comma>",lambda _:self.navigate("settings"))
        root.bind("<Escape>",lambda _:self.navigate("devices"))
        root.protocol("WM_DELETE_WINDOW",self.close)
        if self._event_driven:
            root.bind("<<PulseReady>>", self.pump)

    def _after(self, delay, callback):
        # Before the first show the mailbox itself waits for the nearest
        # deadline. Once Tk exists its event loop owns these same timers.
        if self.root is None:
            return time.monotonic() + delay / 1000
        return self.root.after(delay, callback)

    def run(self):
        self.refresh()
        while self.root is None and not self.closed:
            due = min((t for t in (self.timer, self.discovery_timer) if t is not None),
                      default=None)
            wake = self.messages.wake
            wake.wait(None if due is None else max(0, due - time.monotonic()))
            wake.clear()
            self.pump()
            if self.root is not None or self.closed:
                break
            now = time.monotonic()
            if self.discovery_timer is not None and now >= self.discovery_timer:
                self.refresh_devices()
            if self.timer is not None and now >= self.timer:
                self.scheduled_refresh()
        if not self.closed:
            threading.Thread(target=self.messages.bridge, args=(self,), daemon=True,
                             name="PULSE events").start()
            self.root.mainloop()

    def choose_model(self,row=None):
        import tkinter as tk
        from tkinter import ttk
        if self.model_window and self.model_window.winfo_exists():
            self.model_window.lift()
            return
        win=tk.Toplevel(self.root)
        self.model_window=win
        win.title("选择卓威鼠标型号")
        win.geometry(f"620x430+{self.root.winfo_rootx()+max(0,(self.root.winfo_width()-620)//2)}+{self.root.winfo_rooty()+90}")
        win.resizable(False,False)
        win.configure(bg=BG)
        win.transient(self.root)
        window_theme(win)
        tk.Label(win,text="按实际型号匹配固件规则",bg=BG,fg=INK,
                 font=("Microsoft YaHei UI",17,"bold")).pack(anchor="w",padx=26,pady=(24,12))
        tk.Label(win,text=(row.name+" · 仅设置此接收器" if row else "单接收器默认型号；多接收器请在各自详情中设置。"),bg=BG,fg=MUTED,
                 font=("Microsoft YaHei UI",10)).pack(anchor="w",padx=26)
        names=["未选择（仅读电压）"]+list(profiles.PROFILES)
        current=(row.model or "auto") if row else self.cfg["zowie_model"]
        selected=tk.StringVar(value=names[list(profiles.MODEL_CHOICES).index(current)])
        combo=ttk.Combobox(win,textvariable=selected,values=names,state="readonly",style="Pulse.TCombobox",font=("Microsoft YaHei UI",12))
        combo.pack(fill="x",padx=26,pady=20)
        info=tk.Label(win,bg=BG,fg=MUTED,justify="left",anchor="nw",wraplength=560,
                      font=("Microsoft YaHei UI",10))
        info.pack(fill="x",padx=26)
        def update(_event=None):
            model=profiles.MODEL_CHOICES[names.index(selected.get())]
            p=profiles.get_profile(model)
            text=(p.evidence+"\n" if p else "选择准确型号后才启用档位。\n")
            if p and p.thresholds:
                text+="已核对的鼠标固件："+" / ".join(p.firmwares)+"\n"
            info.configure(text=text+profiles.policy_text(model)+"\n\n接收器电压为缓存；高档不代表已充满。")
        combo.bind("<<ComboboxSelected>>",update)
        def apply():
            if self.busy:
                info.configure(text="正在读取设备，请稍后点击保存。")
                return
            model=profiles.MODEL_CHOICES[names.index(selected.get())]
            changes = ({"zowie_models": {row.key.split(":",1)[1]: model}} if row
                       else {"zowie_model": model})
            if not self._save(**changes):
                info.configure(text=self.notice)
                return
            win.destroy()
            self.draw()
            self.refresh()
        ttk.Button(win,text="保存并刷新",command=apply,style="Pulse.TButton").pack(side="bottom",anchor="e",padx=26,pady=22)
        update()

    def _save(self, **changes):
        saved = tc.save_config(changes, fields=tuple(changes))
        if saved is None:
            self.notice = "保存失败，请检查设置文件与目录权限"
            if self.visible:
                self.feedback(self.notice)
            return False
        self.cfg = saved
        return True

    def set_interval(self, seconds):
        if self.cfg["interval"] == seconds or not self._save(interval=seconds):
            return
        self.next_refresh = time.monotonic() + seconds
        self.schedule()
        self.draw()
        self.feedback(f"刷新间隔已设为 {seconds} 秒")

    def toggle_auto(self):
        if not self._save(auto_refresh=not self.auto):
            return
        self._apply_auto()
        self.draw()
        self.feedback("自动同步已开启" if self.auto else "自动同步已暂停")

    def _apply_auto(self, *, reload_devices=False):
        was_enabled = self.auto
        self.auto = self.cfg["auto_refresh"]
        if self.notifications and self.auto != was_enabled:
            self.notifications.set_enabled(self.auto)
            self._sync_reports(draw=False)
        if reload_devices or (self.auto and not was_enabled):
            # Reopening the listener creates a new subscription. Don't leave
            # the old connection's status on screen for a long refresh interval.
            self.refresh()
        else:
            self.schedule()

    def toggle_boot(self):
        desired = not tc.is_autostart_enabled()
        ok = tc.set_autostart(desired)
        saved = self._save(autostart=tc.is_autostart_enabled())
        if saved:
            self.notice = ("已开启开机启动" if desired else "已关闭开机启动") if ok else "设置失败，请检查启动目录权限"
        if self.visible:
            self.draw()
            self.feedback(self.notice)

    def reload_config(self):
        previous = self.cfg
        self.cfg = tc.load_config(strict=True)
        if self.cfg["interval"] != previous["interval"]:
            self.next_refresh = time.monotonic() + self.cfg["interval"]
        self._apply_auto(reload_devices=self._model_key(previous) != self._model_key(self.cfg))
        if self.visible:
            self.draw()

    @staticmethod
    def _model_key(cfg):
        return cfg["zowie_model"], cfg["zowie_models"]

    def refresh(self, retry_keys=None, *, periodic=False):
        if self.closed:
            return
        if self.busy:
            if retry_keys is None:
                self.queued_refresh = True
            return
        if self.timer:
            if self.root is not None:
                self.root.after_cancel(self.timer)
            self.timer = None
        if retry_keys is None and self.discovery_timer:
            if self.root is not None:
                self.root.after_cancel(self.discovery_timer)
            self.discovery_timer = None
            self.devices_dirty = False
        self.busy = True
        config = self.cfg.copy()
        config["_periodic"] = periodic
        reuse = periodic and bool(getattr(self.tray, "device_notification", None))
        invalidate = getattr(self, "invalidate", False)
        if retry_keys is None:
            self.invalidate = False
            self.notice = ""
            self.reading_models = self._model_key(config)
            self.scan_started = time.time()
            if self.visible:
                self.draw()

        def work():
            try:
                if retry_keys is None:
                    rows = service.read_all(progress=lambda batch: self.messages.put(("partial", batch)),
                                            config=config, invalidate=invalidate, reuse=reuse)
                    self.messages.put(("readings", rows))
                else:
                    self.messages.put(("headset_readings", (retry_keys, service.retry_headsets(retry_keys))))
            except Exception as exc:
                self.messages.put(("error", (retry_keys, str(exc))))
        threading.Thread(target=work, daemon=True, name="PULSE scan").start()

    def scheduled_refresh(self):
        self.timer = None
        if self.closed or not self.auto or self.busy or self.devices_dirty:
            return
        now = time.monotonic()
        self._sync_reports()
        if now >= self.next_refresh:
            self.refresh(periodic=True)
        else:
            keys = self.recovery.due_keys(now)
            if keys:
                self.refresh(retry_keys=keys)
            else:
                self.schedule()

    def devices_changed(self):
        self.devices_dirty = True
        self.invalidate = True
        if self.discovery_timer and self.root is not None:
            self.root.after_cancel(self.discovery_timer)
        self.discovery_timer = self._after(450, self.refresh_devices)

    def refresh_devices(self):
        self.discovery_timer = None
        if self.closed or self.busy:
            return
        self.devices_dirty = False
        self.queued_refresh = False
        self.refresh()

    def schedule(self):
        if self.timer:
            if self.root is not None:
                self.root.after_cancel(self.timer)
            self.timer = None
        if self.auto and not self.closed and not self.busy and not self.devices_dirty:
            due = self.recovery.next_due(self.next_refresh)
            if getattr(self, "notifications", None):
                due = self.notifications.next_expiry(self.rows, due)
            delay = max(1, int((due-time.monotonic())*1000 + .999))
            self.timer = self._after(delay, self.scheduled_refresh)

    def _finish(self):
        self.busy = False
        if getattr(self, "queued_refresh", False) or self.devices_dirty:
            if self.discovery_timer is None:
                self.refresh_devices()
        else:
            self.schedule()

    def _publish(self, *, draw=True):
        if self.tray:
            self.tray.update_readings(self.rows)
        if getattr(self, "details_window", None) and self.details_window.winfo_exists():
            self._refresh_details()
        if draw and self.visible:
            self.draw()

    def _process(self, kind, payload):
        if kind == "action":
            if payload == "exit":
                self.exit_app()
                return
            {"show":self.show, "hide":self.close, "refresh":self.refresh,
             "autostart":self.toggle_boot, "reload":self.reload_config,
             "devices_changed":self.devices_changed}[payload]()
            return
        if kind == "partial":
            if getattr(self, "reading_models", None) != self._model_key(self.cfg):
                return
            # A fast receiver should not wait for an offline headset. Keep
            # unrelated rows until the completed scan establishes removal.
            self.merge_headset_reports(payload)
            updates = {r.key:r for r in payload}
            self.rows = [updates.pop(r.key, r) for r in self.rows] + list(updates.values())
            self._publish()
            return
        if kind == "readings":
            if getattr(self, "reading_models", self._model_key(self.cfg)) != self._model_key(self.cfg):
                self.queued_refresh = True
                self._finish()
                return
            self.scan_id = getattr(self, "scan_id", 0) + 1
            self.last_scan = time.time()
            self.scan_error = next((r.message for r in payload if r.key == "scan-error"), "")
            self.notice = "设备扫描失败，请重试" if self.scan_error else ""
            self.rows = [r for r in payload if r.present]
            if hasattr(self, "_previous_levels"):
                active = {r.key for r in self.rows}
                self._previous_levels = {k:v for k,v in self._previous_levels.items() if k in active}
            self.merge_headset_reports(self.rows)
            self.headset_fresh = any(r.kind == "headset" and r.level is not None and not r.stale
                                     and r.sampled_at >= getattr(self, "scan_started", 0) for r in self.rows)
            now = time.monotonic()
            self.next_refresh = now + self.cfg["interval"]
            self.recovery.record(self.rows, now, full=True)
            self._finish()
            self._publish()
        elif kind == "headset_readings":
            retry_keys, payload = payload
            self.merge_headset_reports(payload)
            self.recovery.record(payload, time.monotonic(), requested=retry_keys)
            updates = {r.key:r for r in payload}
            changed = False
            for index, row in enumerate(self.rows):
                new = updates.get(row.key)
                if new is None:
                    continue
                fields = ("level","online","charging","stale","present","message","source","attempts")
                changed |= any(getattr(row,f) != getattr(new,f) for f in fields)
                self.rows[index] = new
            self._finish()
            if changed:
                self._publish()
            elif self.visible and getattr(self, "_last_busy", False):
                self.draw()
        elif kind == "error":
            retry_keys, reason = payload
            if retry_keys is None:
                self.scan_id = getattr(self, "scan_id", 0) + 1
                self.headset_fresh = False
                self.scan_error = reason
                self.rows = []
                self.next_refresh = time.monotonic() + self.cfg["interval"]
            else:
                self.recovery.defer(retry_keys, time.monotonic())
            self.notice = "读取失败，请重试"
            self._finish()
            self._publish()

    def pump(self, _event=None):
        if self.closed:
            return
        try:
            for _ in range(64):
                try:
                    kind, payload = self.messages.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._process(kind, payload)
                except Exception as exc:
                    self.notice = f"操作失败 · {type(exc).__name__}"
                    if kind in ("readings", "headset_readings", "error") and self.busy:
                        self.next_refresh = time.monotonic() + self.cfg["interval"]
                        self._finish()
                    if self.visible:
                        self.feedback(self.notice)
                if self.closed:
                    return
            if self._sync_reports():
                self.schedule()
        finally:
            if not self.closed:
                if not self.messages.empty():
                    if self.root is None:
                        self.messages.wake.set()
                    else:
                        self.root.after_idle(self.pump)
                elif not getattr(self, "_event_driven", False):
                    self.root.after(500, self.pump)

    def _sync_reports(self, *, draw=True):
        changed = self.merge_headset_reports(self.rows)
        if changed:
            self.recovery.record(changed, time.monotonic())
            self.headset_fresh = any(r.kind == "headset" and r.level is not None and not r.stale
                                     and r.sampled_at >= getattr(self, "scan_started", 0) for r in self.rows)
            self._publish(draw=draw)
        return changed

    def merge_headset_reports(self, rows):
        notifications = getattr(self, "notifications", None)
        if not notifications:
            return []
        changed = {}
        for row in rows:
            if not row.subscription or row.protocol != "mchose-headset":
                continue
            if not self.auto:
                if row.level is not None and not row.stale:
                    row.stale, row.charging, row.online = True, None, None
                    row.message = "自动同步已暂停，显示上次电量"
                    changed[row.key] = row
            elif notifications.generation(row.key) != row.subscription:
                row.subscription = row.report_order = 0
                row.sampled_at, row.stale = 0, False
                row.level = row.raw_level = row.online = row.charging = None
                row.message = "等待当前连接的电量报告"
                changed[row.key] = row
        if self.auto:
            changed.update((row.key, row) for row in notifications.merge(rows))
        return list(changed.values())

    def details(self,row):
        import tkinter as tk
        from tkinter import ttk
        if self.details_window and self.details_window.winfo_exists():
            self.details_window.destroy()
        win=tk.Toplevel(self.root)
        self.details_window=win
        win.title(row.name+" · 连接详情")
        win.geometry(f"650x480+{self.root.winfo_rootx()+max(0,(self.root.winfo_width()-650)//2)}+{self.root.winfo_rooty()+90}")
        win.configure(bg=BG)
        win.transient(self.root)
        window_theme(win)
        self.details_name = tk.Label(win,text=row.name,font=("Microsoft YaHei UI",18,"bold"),
                 bg=BG,fg=INK)
        self.details_name.pack(anchor="w",padx=25,pady=(22,8))
        self.details_key = row.key
        self.details_label = tk.Label(win, text=row.message, font=("Microsoft YaHei UI",10), bg=BG, fg=MUTED)
        self.details_label.pack(anchor="w",padx=25,pady=(0,15))
        self.model_button = None
        if row.protocol=='zowie':
            self.model_button = ttk.Button(win,text="设置此接收器的鼠标型号",style='Pulse.TButton',
                       command=lambda:self.choose_model(self.detail_row))
            self.model_button.pack(anchor='w',padx=25,pady=(0,12))
        frame=tk.Frame(win,bg=SURFACE)
        frame.pack(fill="both",expand=True,padx=25,pady=(0,25))
        body=tk.Text(frame,font=("Microsoft YaHei UI",10),wrap="word",
                     relief="flat",bg=SURFACE,fg=INK,insertbackground=CYAN,
                     selectbackground="#C6EFE4",selectforeground=INK,padx=18,pady=15)
        scrollbar=ttk.Scrollbar(frame,orient="vertical",command=body.yview,style="Pulse.Vertical.TScrollbar")
        scrollbar.pack(side="right",fill="y")
        body.configure(yscrollcommand=scrollbar.set)
        body.pack(side="left",fill="both",expand=True)
        self.details_body = body
        self._refresh_details(row)

    def _refresh_details(self, row=None):
        if row is None:
            row = next((r for r in self.rows if r.key == self.details_key), None)
        self.detail_row = row
        if self.model_button:
            self.model_button.configure(state="normal" if row else "disabled")
        if row:
            self.details_name.configure(text=row.name)
        body = self.details_body
        position = body.yview()[0]
        body.configure(state="normal")
        body.delete("1.0", "end")
        if row is None:
            self.details_label.configure(text="设备已断开或本轮扫描失败")
            body.configure(state="disabled")
            return
        self.details_label.configure(text=row.message)
        self.details_window.title(row.name+" · 连接详情")
        lines=[f"设备标识：{row.usb_id}",f"连接方式：{row.connection}",
               f"数据来源：{row.source or '无电量数据'}"]
        charge = charge_label(row)
        if charge:
            lines.append("充电状态：" + charge)
        elif row.available and not row.stale:
            lines.append("充电状态：接收器未提供可靠标记" if row.protocol == "zowie"
                         else "充电状态：未知")
        if row.firmware:
            lines.append("固件："+row.firmware)
        if row.verification:
            lines.append("验证范围："+row.verification)
        if row.checked_at:
            lines.append("最近查询时间："+time.strftime("%H:%M:%S",time.localtime(row.checked_at)))
        if row.protocol != "zowie" and row.voltage is not None:
            lines.append(f"设备回报电压：{row.voltage:.2f} V")
        elif row.voltage is not None:
            lines += [f"最近接收电压：{row.voltage:.2f} V", "采样时间未知；不能直接换算为精确电量百分比。"]
        if row.level is not None:
            lines.append(f"{'上次电量（非当前值）' if row.stale else '设备电量'}：{row.level}%")
        if row.sampled_at:
            label = "最近状态报告" if row.protocol == "mchose-headset" else "上次成功读取"
            lines.append(label+"时间："+time.strftime("%m-%d %H:%M:%S",time.localtime(row.sampled_at)))
        if row.raw_level is not None:
            lines.append(f"设备原始电量值：{row.raw_level}")
        if row.display_band and row.protocol=='zowie':
            lines += ["显示档位："+row.display_band+"（按所选型号固件映射推断）",
                      profiles.policy_text(row.model),
                      "分界附近采用缓冲，避免档位反复跳动；高档不表示已充满。"]
        elif row.display_band:
            lines += ['显示档位：'+row.display_band+'（设备协议直接上报，非卓威电压映射）']
        lines += ["", "读取过程"]+["• "+a for a in row.attempts]
        lines += ["", "检测到的接口"]+[f"• {d['collection']}\n  {d['usage']}  输入 {d['input']} / 输出 {d['output']} / Feature {d['feature']}"
                                         for d in row.interfaces]
        body.insert("1.0","\n".join(lines))
        body.configure(state="disabled")
        body.yview_moveto(position)

    def close(self):
        """The title-bar close button hides the panel; the application stays alive."""
        if self.root is None:
            return
        if not self.tray or not self.tray.icons_added:
            self.notice="托盘尚未就绪，请稍后重试"
            self.draw()
            self.feedback(self.notice)
            return
        if self.details_window and self.details_window.winfo_exists():
            self.details_window.destroy()
        self._stop_motion()
        self.root.withdraw()
        if self.model_window and self.model_window.winfo_exists():
            self.model_window.destroy()
        self.visible=False

    def show(self):
        if self.closed:
            return
        if self.root is None:
            discovery_due = self.discovery_timer
            self._init_panel(_new_window(hidden=True))
            self.timer = self.discovery_timer = None
            if discovery_due is not None:
                delay = max(1, round((discovery_due - time.monotonic()) * 1000))
                self.discovery_timer = self.root.after(delay, self.refresh_devices)
            self.schedule()
        self.root.deiconify()
        self.visible=True
        self.root.lift()
        self.root.focus_force()

    def exit_app(self):
        if self.closed:
            return
        if self.root is not None:
            self._stop_motion()
        self.closed=True
        self.messages.wake.set()
        if self.tray:
            self.tray.shutdown()
        if self.root is not None:
            for timer in (self.timer, self.discovery_timer):
                if timer:
                    self.root.after_cancel(timer)
            self.root.destroy()


def _new_window(hidden=False):
    import tkinter as tk
    root = tk.Tk()
    if hidden:
        root.withdraw()
    icon = Path(__file__).with_name("pulse.ico")
    if icon.exists():
        root.iconbitmap(str(icon))
    return root


def build_dashboard(start_hidden=False):
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Pulse.WirelessBattery.Desktop")
        ctypes.windll.user32.SetProcessDPIAware()
    except (OSError,AttributeError):
        pass
    return Dashboard(None if start_hidden else _new_window(), resident=True)
