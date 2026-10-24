"""Bounded Windows A/B reproducer for the P38.2 native-menu render trigger."""

import argparse
import ctypes
import platform
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk


def _run_editor_case(duration: float, interval: float) -> int:
    project_root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project_root / "map-editor"))
    from editor import MapEditor

    editor = MapEditor()
    root = editor.root
    menu_count = 0
    callback_errors = []
    original_report_callback_exception = root.report_callback_exception

    def report_callback_exception(*error_details):
        callback_errors.append(error_details[1])
        original_report_callback_exception(*error_details)

    root.report_callback_exception = report_callback_exception

    def exercise_menus():
        nonlocal menu_count
        for name in ("file", "edit", "view", "tools", "help"):
            editor._open_menu(name)
            root.update_idletasks()
            if editor._active_menu != name or not editor._menu_refs[name].winfo_ismapped():
                raise AssertionError(f"control menu failed to open: {name}")
            menu_count += 1
            editor._close_menu()

    def finish():
        print(f"real_editor_menus_opened={menu_count}", flush=True)
        root.quit()

    thread = threading.Thread(
        target=_post_menu_messages,
        args=(root.winfo_id(), duration, interval, False),
        daemon=True,
    )
    thread.start()
    root.after(250, exercise_menus)
    root.after(round(duration * 1000), finish)
    try:
        print(
            f"python={platform.python_version()} panda={__import__('panda3d').__version__} "
            f"tk={tk.TkVersion} menu=real-editor render=True duration={duration}",
            flush=True,
        )
        root.mainloop()
    finally:
        if root.winfo_exists():
            editor._close()
        thread.join(timeout=1)
    if callback_errors:
        raise RuntimeError("Real-editor menu callback failed.") from callback_errors[0]
    if menu_count != 5:
        raise RuntimeError(f"Expected to open five menus, opened {menu_count}.")
    return 0


def _post_menu_messages(
    hwnd: int, duration: float, interval: float, context_menu: bool
) -> None:
    user32 = ctypes.windll.user32
    if context_menu:
        time.sleep(0.5)
        menu_sequence = ()
    else:
        menu_sequence = ((0x0112, 0xF100, ord("f")),)
    sequence = menu_sequence + (
        (0x0100, 0x28, 0),
        (0x0100, 0x0D, 0),
        (0x0100, 0x1B, 0),
    )
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        for message, wparam, lparam in sequence:
            user32.PostMessageW(hwnd, message, wparam, lparam)
            time.sleep(interval)


def _run_case(menu_kind: str, render: bool, duration: float, interval: float) -> int:
    if sys.platform != "win32":
        raise RuntimeError("This reproducer requires Windows.")
    if menu_kind == "editor":
        return _run_editor_case(duration, interval)

    from direct.showbase.ShowBase import ShowBase
    from panda3d.core import WindowProperties
    import panda3d

    root = tk.Tk()
    root.title(f"P38.2 {menu_kind} reproducer")
    root.geometry("640x420")
    header = tk.Frame(root)
    header.pack(fill="x")
    context_opens = 0
    context_menu = menu_kind.endswith("-context")
    native_menu = menu_kind.startswith("native")
    if native_menu and not context_menu:
        menu_bar = tk.Menu(root)
        file_menu = tk.Menu(menu_bar, tearoff=False)
        file_menu.add_command(label="No-op", command=lambda: None)
        menu_bar.add_cascade(label="File", menu=file_menu)
        root.configure(menu=menu_bar)
    elif not native_menu and not context_menu:
        menu_button = ttk.Button(header, text="File")
        menu_button.pack(side="left")
        popup = tk.Frame(root, borderwidth=1, relief="solid")

        def toggle_popup():
            if popup.winfo_ismapped():
                popup.place_forget()
            else:
                ttk.Button(popup, text="No-op", command=lambda: None).pack()
                popup.place(x=0, y=30)

        menu_button.configure(command=toggle_popup)
        root.bind_all("<Alt-f>", lambda _event: toggle_popup(), add="+")
    if context_menu and native_menu:
        popup = tk.Menu(root, tearoff=False)
        popup.add_command(label="No-op", command=lambda: None)
        def open_native_context():
            nonlocal context_opens
            context_opens += 1
            popup.tk_popup(root.winfo_rootx() + 100, root.winfo_rooty() + 100)
        root.after(250, open_native_context)
    elif context_menu:
        popup = tk.Frame(root, borderwidth=1, relief="solid")
        def open_control_context():
            nonlocal context_opens
            context_opens += 1
            ttk.Button(popup, text="No-op", command=lambda: None).pack()
            popup.place(x=100, y=100)
        root.after(250, open_control_context)

    viewport = tk.Frame(root, background="#10191a")
    viewport.pack(fill="both", expand=True)
    root.update_idletasks()
    base = ShowBase(windowType="none")
    properties = WindowProperties()
    properties.setParentWindow(viewport.winfo_id())
    properties.setOrigin(0, 0)
    properties.setSize(max(viewport.winfo_width(), 1), max(viewport.winfo_height(), 1))
    properties.setUndecorated(True)
    base.openWindow(props=properties, makeCamera=True)
    print(
        f"python={platform.python_version()} panda={panda3d.__version__} "
        f"tk={tk.TkVersion} pipe={base.pipe.getType().getName()} "
        f"menu={menu_kind} render={render} duration={duration}",
        flush=True,
    )
    stop_messages = threading.Event()
    message_thread = threading.Thread(
        target=_post_menu_messages,
        args=(root.winfo_id(), duration, interval, context_menu),
        daemon=True,
    )
    message_thread.start()
    started = time.monotonic()
    steps = 0

    def step():
        nonlocal steps
        if render:
            base.taskMgr.step()
        steps += 1
        if time.monotonic() - started >= duration:
            stop_messages.set()
            print(f"task_steps={steps} context_opens={context_opens}", flush=True)
            root.quit()
        else:
            root.after(8, step)

    root.after(0, step)
    try:
        root.mainloop()
    finally:
        stop_messages.set()
        message_thread.join(timeout=1)
        base.destroy()
        root.destroy()
    return 0


def _compare(args) -> int:
    cases = (
        ("native", True),
        ("native", False),
        ("controls", True),
        ("native-context", True),
        ("controls-context", True),
        ("editor", True),
    )
    for menu_kind, render in cases:
        command = [
            sys.executable, __file__, "--menu", menu_kind,
            "--duration", str(args.duration), "--interval", str(args.interval),
        ]
        if not render:
            command.append("--no-render")
        if args.tk_message_loop:
            command.append("--tk-message-loop")
        print(f"\n--- {menu_kind}, render={render} ---", flush=True)
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=args.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            print(f"timeout after {args.timeout}s", flush=True)
            if error.stdout:
                print(error.stdout, flush=True)
            if error.stderr:
                print(error.stderr, file=sys.stderr, flush=True)
            continue
        print(f"exit_code={result.returncode}", flush=True)
        if result.stdout:
            print(result.stdout, end="", flush=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--menu", choices=("native", "controls", "native-context", "controls-context", "editor")
    )
    parser.add_argument("--duration", type=float, default=6.0)
    parser.add_argument("--interval", type=float, default=0.08)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--no-render", action="store_true")
    parser.add_argument("--tk-message-loop", action="store_true")
    args = parser.parse_args()
    if args.tk_message_loop:
        from panda3d.core import loadPrcFileData
        loadPrcFileData("tk-editor-test", "disable-message-loop true")
    if args.menu is None:
        return _compare(args)
    return _run_case(args.menu, not args.no_render, args.duration, args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
