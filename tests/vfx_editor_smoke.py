"""Bounded real Windows Tk/Panda VFX lifecycle and rendering check."""

import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from panda3d.core import ConfigVariableBool, PNMImage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map-editor"))

from editor import MapEditor


def main() -> None:
    if sys.platform != "win32":
        raise RuntimeError("This smoke check requires a Windows desktop.")
    editor = MapEditor()
    errors = []
    frames = []
    cycles = 0
    current = None
    initial_windows = editor.graphicsEngine.getNumWindows()
    initial_cameras = len(editor.camList)

    def report_error(_kind, error, _traceback):
        errors.append(error)
        editor.root.quit()

    editor.root.report_callback_exception = report_error

    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)

    def open_preview():
        nonlocal current
        editor._open_vfx_asset_editor()
        current = editor._vfx_asset_editor
        assert current is not None
        assert current.asset_list.size() > 0
        assert ConfigVariableBool("disable-message-loop").getValue()
        assert not editor.render.isAncestorOf(current.preview_scene)
        assert not editor.camera.isAncestorOf(current.preview_camera)
        original_camera = current.preview_camera.getNetTransform()
        old_position = editor.camera.getPos()
        editor.camera.setPos(100, 200, 300)
        assert current.preview_camera.getNetTransform() == original_camera
        editor.camera.setPos(old_position)
        editor.root.after(150, edit_preview)

    def edit_preview():
        # Exercise a real combobox event and the deferred form rebuild.
        current.configuration_tabs.select(current.form_scroll)
        editor.root.update()
        choices = [
            widget for widget in descendants(current.form_scroll)
            if isinstance(widget, ttk.Combobox)
        ]
        assert choices
        choices[0].set("smoke")
        choices[0].event_generate("<<ComboboxSelected>>")
        current.projectile_speed_var.set("15")
        current.shot_rate_var.set("5")
        current.preview_height_var.set("4")
        current.preview_angle_var.set("90")
        assert current.preview_camera.getPos().x < -14.0
        current.preview_angle_var.set("270")
        assert current.preview_camera.getPos().x > 14.0
        current.preview_angle_var.set("0")
        current.window.geometry("1180x860")
        editor.root.after(1800, capture_preview)

    def capture_preview():
        nonlocal cycles
        assert current.preview_view.winfo_height() >= 300, (
            current.window.winfo_height(), current.preview_view.winfo_height(),
            current.vertical_panes.sashpos(0),
        )
        assert current._preview_sequence >= 2
        assert current.shooting_renderer.element_count > 0
        image = PNMImage()
        assert current.preview_window.getScreenshot(image)
        bright = sum(
            max(image.getRed(x, y), image.getGreen(x, y), image.getBlue(x, y)) > 0.15
            for y in range(0, image.getYSize(), 2)
            for x in range(0, image.getXSize(), 2)
        )
        assert bright > 10, f"Preview is blank: {bright} bright samples"
        frames.append({
            "size": [image.getXSize(), image.getYSize()],
            "bright_samples": bright,
            "shots": current._preview_sequence,
            "elements": current.shooting_renderer.element_count,
        })
        task_name = current._preview_task_name
        current._close(confirm=False)
        assert not editor.taskMgr.hasTaskNamed(task_name)
        assert len(editor.camList) == initial_cameras
        assert editor.graphicsEngine.getNumWindows() == initial_windows
        cycles += 1
        if cycles < 3:
            editor.root.after(100, open_preview)
        else:
            editor.root.quit()

    editor.root.after(100, open_preview)
    timeout = editor.root.after(
        20000, lambda: report_error(None, TimeoutError("VFX smoke timed out"), None)
    )
    try:
        editor.root.mainloop()
    finally:
        editor.root.after_cancel(timeout)
        if editor._vfx_asset_editor is not None:
            editor._vfx_asset_editor._close(confirm=False)
        editor._close()
    if errors:
        raise RuntimeError("VFX smoke callback failed") from errors[0]
    assert cycles == 3
    print(json.dumps({"cycles": cycles, "frames": frames}))


if __name__ == "__main__":
    main()
