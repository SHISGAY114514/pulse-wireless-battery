"""Measure one first-open layout, from a tray-ready state, with no HID I/O.

Run in a fresh interpreter for each sample. Optionally pass --source with a
v1.2.2 checkout or --cache with a current PyInstaller build/PULSE directory.
"""
import argparse
from pathlib import Path
import sys
import time
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source.resolve()))
    import modern_ui as ui
    from readings import Reading

    def prepare(root):
        root.attributes("-alpha", 0)
        root.focus_force = root.lift = lambda: None
        return root

    def no_io(*args, **kwargs):
        raise AssertionError("Benchmark attempted to query hardware")

    with (patch.object(ui.tc, "load_config", return_value=dict(ui.tc.DEFAULT_CONFIG)),
          patch.object(ui.tc, "is_autostart_enabled", return_value=True),
          patch.object(ui.service, "read_all", side_effect=no_io)):
        if hasattr(ui, "build_dashboard"):
            create = ui._new_window

            def hidden_window(hidden):
                root = prepare(create(hidden))
                if args.cache:
                    import glass_renderer
                    glass_renderer._PREVIEWS = args.cache.resolve(strict=True)
                return root

            ui._new_window = hidden_window
            view = ui.build_dashboard(start_hidden=True)
        else:
            ui.Dashboard._start = lambda self: None
            view = prepare(ui.build_ui(start_hidden=True)).dashboard
        view.next_refresh = time.monotonic() + 60
        view.rows = [
            Reading("m", "ZOWIE U2-EW", "无线游戏鼠标", "04A5:8020", kind="mouse",
                    protocol="zowie-ew", model="U2-EW", level=89, voltage=4.24, charging=False),
            Reading("h", "MCHOSE V9 Turbo+", "无线游戏耳机", "3837:600A", kind="headset",
                    protocol="mchose-headset", level=100, charging=False),
        ]
        start = time.perf_counter()
        cpu = time.process_time()
        view.show()
        try:
            while time.perf_counter() - start < 5:
                view.root.update()
                if getattr(view, "_background", None) and view._background.size == (1200, 800):
                    print(round((time.perf_counter()-start)*1000, 1),
                          round((time.process_time()-cpu)*1000, 1))
                    return
            raise RuntimeError("Default 1200 × 800 layout did not fit or finish")
        finally:
            view.root.destroy()


if __name__ == "__main__":
    main()
